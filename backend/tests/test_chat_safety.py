import logging
import re
from unittest.mock import Mock

import numpy as np
import pytest

from app.config import settings
from app.schemas.chat import ChatMode
from app.services import verifier_service
from app.services.chatbot_service import ChatbotService
from app.services.claim_rules import Listing
from app.services.generator_service import GenerationError, Statement
from app.services.retriever_service import SearchResult
from app.services.sentence_service import split_sentences
from app.services.verifier_service import VerificationResult, VerifierService


def statement(text, *numbers):
    return Statement(text=text, sources=list(numbers))


def supported(verifier, sources, *statements, language="de"):
    """Whether every (text, row, ...) statement is supported by the rows it names."""
    return verifier.verify_statements([statement(*each) for each in statements], sources, language=language).is_verified


def checked(*supported_by, similarity=0.8, texts=None):
    """What the verifier reports: per statement its text and the rows that support it, [] for none."""
    details = [{"sentence": text, "is_verified": bool(rows), "similarity": similarity if rows else 0.1, "sources": rows}
               for text, rows in zip(texts or ["Luca nutzt React."] * len(supported_by), supported_by, strict=True)]
    return VerificationResult(all(supported_by), min(d["similarity"] for d in details), details)


@pytest.fixture
def sources():
    return [SearchResult(1, "projects", "Python Projekt", "Luca nutzt Python seit 2020.",
                         "python", "projects", "python", 0.85, {"technologies": ["Python"]}),
            SearchResult(2, "work_experiences", "React Arbeit", "Luca nutzt React.",
                         "react", "experience", "react", 0.8, {})]


@pytest.fixture
def verifier():
    service = VerifierService.__new__(VerifierService)
    service.verification_threshold = 0.6
    service.embedding_service = Mock()
    service.embedding_service.generate_embedding.return_value = np.array([1.0, 0.0])
    service.embedding_service.calculate_similarity.return_value = 1.0
    # Claims are encoded per request, evidence comes from the cached path.
    service.embedding_service.generate_embeddings.side_effect = lambda texts: [np.array([1.0, 0.0]) for _ in texts]
    service.embedding_service.embed_documents.side_effect = lambda texts: [np.array([1.0, 0.0]) for _ in texts]
    return service


def test_verifier_batches_each_text_once(verifier, sources):
    assert supported(verifier, sources, ("Luca nutzt Python.", 1), ("Luca nutzt React.", 2))
    verifier.embedding_service.generate_embedding.assert_not_called()
    claims = verifier.embedding_service.generate_embeddings.call_args.args[0]
    evidence = verifier.embedding_service.embed_documents.call_args.args[0]
    assert len(claims) == len(set(claims))
    assert len(evidence) == len(set(evidence))
    assert verifier.embedding_service.generate_embeddings.call_count == 1
    assert verifier.embedding_service.embed_documents.call_count == 1


def test_evidence_is_never_re_encoded_per_request(verifier, sources):
    """Row text does not change, so only the answer's own sentences are encoded."""
    assert supported(verifier, sources, ("Luca nutzt Python.", 1), ("Luca nutzt React.", 2))
    encoded = verifier.embedding_service.generate_embeddings.call_args.args[0]
    assert not any(source.evidence_text() in encoded for source in sources)
    assert all("Luca nutzt" in claim for claim in encoded)


@pytest.mark.parametrize("claim", [
    "Luca nutzt Python seit 2035.", "Luca nutzt Python nicht.", "Luca arbeitet bei Google.", "Luca ist Arzt.",
])
def test_unsupported_claims_fail_even_with_high_similarity(verifier, sources, claim):
    assert supported(verifier, sources, ("Luca nutzt Python.", 1))
    assert not supported(verifier, sources, (claim, 1))


def test_a_statement_without_a_row_is_not_supported(verifier, sources):
    assert not supported(verifier, sources, ("Luca nutzt Python.",))
    assert not supported(verifier, [], ("Luca nutzt Python.",))
    assert not supported(verifier, sources)


@pytest.mark.parametrize("text,expected", [
    # A German ordinal is not a sentence end. Splitting here left "…den 9."
    # uncited and threw away a correct answer.
    ("Luca erreichte den 9. Platz [1].", 1),
    ("Am 9. September 2024 begann das Studium [1].", 1),
    ("Er nutzt z.B. Python [1].", 1),
    # A year and a decimal grade do end a sentence.
    ("Luca studiert seit 2024. Er hat einen Abschluss [1].", 2),
    ("Abschluss mit Note 5.5. Zudem Top 5 Prozent [1].", 2),
    ("Luca nutzt Python [1]. Luca nutzt React [2].", 2),
])
def test_german_punctuation_does_not_split_a_sentence(text, expected):
    assert len(split_sentences(text)) == expected


def test_an_ordinal_does_not_cut_a_statement_in_two(verifier, sources):
    """Production rejected this: each half was checked on its own."""
    source = sources[0]
    source.document = "name: Ranking\ndescription: Rang 9 von 97 im Leistungsranking."
    assert supported(verifier, [source], ("Im Leistungsranking erreichte er den 9. Rang.", 1))


def test_german_declension_no_longer_rejects_a_supported_claim(verifier, sources):
    """Evidence says "Projekt"; a claim saying "Projekten" means the same."""
    assert supported(verifier, sources, ("Luca nutzt Python in Projekten.", 1))


def test_unrelated_negation_inside_a_long_row_no_longer_blocks_claims(verifier, sources):
    source = sources[0]
    source.document = "name: Assistent\ndescription: Das Sprachmodell rechnet nie. Ein Dienst liefert die Zahlen."
    assert supported(verifier, [source], ("Ein Dienst liefert die Zahlen.", 1))
    # The rule that lets this pass also let the opposite of the row pass.
    assert not supported(verifier, [source], ("Das Sprachmodell rechnet.", 1))


def test_a_negated_claim_still_needs_negated_evidence(verifier, sources):
    assert not supported(verifier, sources, ("Luca nutzt Python nicht.", 1))


def test_invented_entity_is_rejected_even_with_a_loaded_corpus(verifier, sources, monkeypatch):
    """The corpus vocabulary must not become a hole in the entity check."""
    monkeypatch.setattr(verifier_service, "cached_corpus_vocabulary", lambda: frozenset({"python", "projekt"}))
    assert not supported(verifier, sources, ("Luca arbeitet bei Google.", 1))


@pytest.fixture
def loaded_corpus(monkeypatch):
    """A corpus that names Microsoft somewhere other than the cited row."""
    monkeypatch.setattr(verifier_service, "cached_corpus_vocabulary", lambda: frozenset({"python", "microsoft"}))
    monkeypatch.setattr(verifier_service, "cached_corpus_entities",
                        lambda: frozenset({"python", "microsoft"}))


def test_an_entity_belonging_to_another_row_is_rejected(verifier, sources, loaded_corpus):
    assert not supported(verifier, sources, ("Das Projekt nutzt Microsoft.", 1))


def test_ordinary_german_absent_from_a_small_corpus_is_not_an_entity(verifier, sources, loaded_corpus):
    """A 44-row portfolio is not a dictionary; "Jahre" asserts nothing."""
    assert supported(verifier, sources, ("Luca nutzt Python seit Jahren.", 1))


def test_an_unknown_capitalised_word_is_still_rejected(verifier, sources, loaded_corpus):
    assert not supported(verifier, sources, ("Luca studierte an der ETH.", 1))


def test_only_cited_evidence_is_compared(verifier, sources):
    def embed(texts):
        return [np.array([0.0, 1.0]) if "React" in t else np.array([1.0, 0.0]) for t in texts]
    verifier.embedding_service.generate_embeddings.side_effect = embed
    verifier.embedding_service.embed_documents.side_effect = embed
    assert not supported(verifier, sources, ("Luca nutzt Python.", 2))


def compared_with(verifier, document, claim, table="projects", language="de", question=""):
    """The passages of a row that a claim is compared with, and what of the claim."""
    source = SearchResult(1, table, "", "", "row", table, "row", 0.8, {})
    source.document = document
    verifier.verify_statements([statement(claim, 1)], [source], language=language, question=question)
    if not verifier.embedding_service.embed_documents.called:
        return [], ""
    [query] = verifier.embedding_service.generate_embeddings.call_args.args[0]
    return verifier.embedding_service.embed_documents.call_args.args[0], query


PAXI = ("name: Paxi\ndescription: Eine App für die Vorsorge. Sie entstand am BaselHack in drei Tagen. "
        "Das Sprachmodell rechnet nie.\nstart_date: 2026-10-30\nend_date: 2026-11-01\n"
        "technologies: Angular; NestJS\nteam_size: 5")


def test_a_claim_is_compared_with_single_statements_of_the_row(verifier):
    """Against the whole row even a literal quote scored below the threshold."""
    passages, _ = compared_with(verifier, PAXI, "Paxi entstand am BaselHack.")
    assert "Sie entstand am BaselHack in drei Tagen" in passages
    assert PAXI not in passages


@pytest.mark.parametrize("claim,expected", [
    # Says nothing beyond the name, so the name is evidence enough.
    ("Luca hat Paxi entwickelt.", True),
    # "Paxi" is no evidence for a claim about Paxi.
    ("Paxi hat viele Vereine überzeugt.", False),
    ("Paxi ist Lucas Arbeitgeber.", False),
])
def test_a_project_name_only_supports_the_name(verifier, claim, expected, monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    passages, _ = compared_with(verifier, PAXI, claim)
    assert ("Paxi" in passages) is expected


def test_names_every_passage_shares_are_left_out_of_the_comparison(verifier, monkeypatch):
    """With them in it, a false sentence about Paxi is as close as a true one."""
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca", "lucas"}))
    _, query = compared_with(verifier, PAXI, "Lucas App Paxi ist für die Vorsorge.")
    assert query == "App ist für die Vorsorge"


def test_a_claim_with_a_figure_needs_a_passage_with_that_figure(verifier):
    passages, _ = compared_with(verifier, PAXI, "Paxi entstand mit 5 Personen.")
    assert passages == ["team size: 5", "Projekt im Team, 5 Personen"]


def test_dates_and_counts_are_no_evidence_for_a_claim_without_a_figure(verifier):
    passages, _ = compared_with(verifier, PAXI, "Paxi ist eine App für die Vorsorge.")
    assert not any(character.isdigit() for passage in passages for character in passage)


def test_only_the_named_technologies_are_compared(verifier):
    passages, _ = compared_with(verifier, PAXI, "Paxi nutzt Angular.")
    assert "Angular" in passages and not any("NestJS" in passage for passage in passages)


def test_a_negative_passage_supports_only_a_negative_claim(verifier):
    passages, _ = compared_with(verifier, PAXI, "Das Sprachmodell rechnet nie.")
    assert passages == ["Das Sprachmodell rechnet nie"]
    passages, _ = compared_with(verifier, PAXI, "Paxi ist eine App mit Sprachmodell.")
    assert passages and "Das Sprachmodell rechnet nie" not in passages


SKILL = "name: Python\nskill_level: Expert\ncategory: Language\ndescription: Einsatz in der Analyse."


@pytest.mark.parametrize("claim,document,table,expected", [
    ("Luca beherrscht Python auf Expertenniveau.", SKILL, "skills", "skill level: Expert"),
    ("Luca unterrichtet Python.", SKILL, "skills", None),
    ("Das Projekt ist noch nicht abgeschlossen.", "name: X\nstart_date: 2026-01-01\nend_date: läuft noch", "projects",
     "läuft noch"),
    ("Das Projekt gewann einen Preis.", "name: X\nstart_date: 2026-01-01\nend_date: läuft noch", "projects", None),
    ("Das Zertifikat ist abgelaufen.", "name: ITIL\nexpiration_date: 2026-03-03 (abgelaufen)", "certificates",
     "expiration date: 2026-03-03 (abgelaufen)"),
    ("Das Projekt war eine Einzelarbeit.", "name: X\nteam_size: 1", "projects", "Einzelarbeit, allein umgesetzt"),
    ("Luca arbeitete als Einziger daran.", "name: X\nteam_size: 1", "projects", "Einzelarbeit, allein umgesetzt"),
])
def test_a_level_a_state_and_working_alone_support_only_claims_about_them(verifier, claim, document, table, expected,
                                                                          monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    passages, _ = compared_with(verifier, document, claim, table)
    if expected:
        assert expected in passages
    else:
        assert not {"skill level: Expert", "läuft noch"} & set(passages)


@pytest.mark.parametrize("question,expected", [
    ("Ist das Zertifikat noch gültig?", True), ("Hat Luca ein gültiges Zertifikat?", True),
    # The answer is true, but it answers something else.
    ("Studiert Luca derzeit?", False),
    # "Nein" would say that there is no certificate, and the row says that there is one.
    ("Hat Luca ein Zertifikat?", False), ("", False),
])
def test_a_no_needs_a_question_about_the_state_or_evidence_of_its_own(verifier, question, expected):
    document = "name: ITIL\nexpiration_date: 2026-03-03 (abgelaufen)"
    passages, _ = compared_with(verifier, document, "Nein, das Zertifikat ist abgelaufen.", "certificates",
                                question=question)
    assert ("expiration date: 2026-03-03 (abgelaufen)" in passages) is expected


@pytest.mark.parametrize("question,claim,expected", [
    ("Arbeitet Luca noch bei Novartis?", "Nein, Luca arbeitet nicht mehr bei Novartis.", True),
    ("Arbeitet Luca bei Novartis?", "Nein, Luca hat die Lehre bei Novartis abgeschlossen.", True),
    # Each of these sentences is true. Behind "Nein" it answers a question that the row does not answer.
    ("Hat Luca bei Novartis programmiert?", "Nein, Luca hat die Lehre bei Novartis abgeschlossen.", False),
    ("Hat Luca bei Novartis programmiert?", "Nein, Luca arbeitet nicht mehr bei Novartis.", False),
    ("Studiert Luca derzeit?", "Nein, Luca hat die Lehre bei Novartis abgeschlossen.", False),
    ("Arbeitet Luca derzeit bei der Beispiel GmbH?", "Nein, die Lehre bei Novartis ist abgeschlossen.", False),
    ("Arbeitet Luca derzeit bei der Beispiel GmbH?", "Nein, Luca arbeitet nicht mehr bei Novartis.", False),
])
def test_a_no_answers_only_a_question_about_its_row(verifier, question, claim, expected, monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    job = "company: Novartis\nposition: Supporter\nstart_date: 2020-08-10\nend_date: 2024-08-09 (beendet)"
    passages, _ = compared_with(verifier, job, claim, "work_experiences", question=question)
    assert ("arbeitet nicht mehr bei Novartis" in passages) is expected


@pytest.mark.parametrize("claim,expected", [
    ("Luca nutzt Python seit 3 Jahren.", "nutzt seit 3 Jahren"),
    ("Luca ist Expert in Python.", "ist Expert in"),
    ("Luca nutzt Python.", "nutzt Python"),
])
def test_the_name_stays_only_where_it_is_the_evidence(verifier, claim, expected, monkeypatch):
    """"years of experience: 3.0" does not repeat the name, so the claim must not either."""
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    passages, query = compared_with(verifier, SKILL + "\nyears_of_experience: 3.0", claim, "skills")
    assert query == expected
    assert ("Python" in passages) is (expected == "nutzt Python")


@pytest.mark.parametrize("name,claim,expected", [
    ("HTML5", "Luca kennt HTML5.", ["HTML5"]),
    ("Swiss Roads 2026", "Luca hat Swiss Roads 2026 entwickelt.", ["Swiss Roads 2026"]),
    # The 3 is a figure of its own, the 5 is not.
    ("HTML5", "Luca nutzt HTML5 seit 3 Jahren.", ["years of experience: 3.0"]),
])
def test_a_digit_in_the_name_of_a_row_is_no_figure(verifier, name, claim, expected, monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    passages, _ = compared_with(verifier, f"name: {name}\nyears_of_experience: 3.0", claim, "skills")
    assert passages == expected


@pytest.mark.parametrize("claim,expected", [
    # Title and figure are all it says. Without the title, "Das umfasst 267'761" is left.
    ("Das Dashboard umfasst 267'761 Unfälle.", "Das Dashboard umfasst 267'761 Unfälle"),
    ("Das Dashboard umfasst 267'761 tödliche Unfälle.", "Das umfasst 267'761 tödliche"),
])
def test_the_name_stays_if_the_passage_with_the_figure_repeats_it(verifier, claim, expected):
    document = "name: Dashboard Unfälle\ndescription: Das Dashboard umfasst 267'761 Unfälle in der Schweiz."
    passages, query = compared_with(verifier, document, claim)
    assert passages == ["Das Dashboard umfasst 267'761 Unfälle in der Schweiz"] and query == expected


def test_a_letter_as_a_name_is_repeated_by_no_other_word(verifier, monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    document = "name: R\nyears_of_experience: 3.0"
    passages, query = compared_with(verifier, document, "Luca nutzt R seit 3 Jahren.", "skills")
    assert passages == ["years of experience: 3.0"] and query == "nutzt seit 3 Jahren"


def test_a_digit_in_a_part_of_the_name_is_no_figure(verifier, monkeypatch):
    """"20 Minuten" is a newspaper there. Only passages with a 20 would be left otherwise."""
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    document = ("name: Graphanalyse einer Redaktion: 20 Minuten 2020–2024\n"
                "description: Wer arbeitet als Nächstes zusammen?")
    for name in ("bei 20 Minuten", "bei „20 Minuten“", "in der Redaktion von 20 Minuten", "bei der Zeitung 20 Minuten"):
        passages, query = compared_with(verifier, document, f"Luca untersuchte, wer {name} zusammenarbeitet.")
        assert passages == ["Wer arbeitet als Nächstes zusammen?"] and "20" not in query
    # Here it is a time, and the row gives none.
    for time in ("dauerte 20 Minuten", "entstand in 20 Minuten", "entstand innerhalb von 20 Minuten",
                 "hatte eine Dauer von 20 Minuten"):
        verifier.embedding_service.embed_documents.reset_mock()
        assert compared_with(verifier, document, f"Die Graphanalyse {time}.") == ([], "")


def test_the_nicht_of_noch_nicht_abgeschlossen_denies_nothing_else(verifier):
    document = "name: X\nstart_date: 2023-06-06\nend_date: läuft noch"
    passages, _ = compared_with(verifier, document, "Das Projekt läuft seit Juni 2023 und ist noch nicht beendet.")
    assert passages == ["start date: 2023-06-06"]


def test_a_passage_with_ohne_still_supports_a_positive_claim(verifier):
    """"mit NumPy, ohne Frameworks" says that NumPy was used."""
    document = "name: MLP\ndescription: Netz mit NumPy, ohne Frameworks."
    passages, _ = compared_with(verifier, document, "Das Netz wurde mit NumPy gebaut.")
    assert "Netz mit NumPy, ohne Frameworks" in passages
    passages, _ = compared_with(verifier, document.replace("ohne Frameworks", "nicht mit Frameworks"),
                                "Das Netz wurde mit NumPy gebaut.")
    assert not any("nicht" in passage for passage in passages)


def test_every_statement_is_judged_on_its_own(verifier, sources):
    result = verifier.verify_statements([
        statement("Luca nutzt Python.", 1), statement("Luca nutzt Google.", 1), statement("Luca nutzt React.", 2),
    ], sources)
    assert [detail["is_verified"] for detail in result.details] == [True, False, True]
    assert result.details[1]["reason"] == "name"
    assert not result.is_verified


def test_only_the_rows_that_support_a_statement_remain_its_sources(verifier, sources):
    result = verifier.verify_statements([statement("Luca nutzt React.", 1, 2)], sources)
    assert result.is_verified and result.details[0]["sources"] == [2]


def test_two_rows_cannot_support_one_sentence_together(verifier, sources):
    """"PyTorch at Paxi" would pass that way: one row has the tool, one the project."""
    result = verifier.verify_statements([statement("Luca nutzt Python und React.", 1, 2)], sources)
    assert not result.is_verified


def test_a_statement_with_an_unsupported_second_sentence_fails_as_a_whole(verifier, sources):
    """Left alone, the "Er" of the next sentence would point to someone else."""
    result = verifier.verify_statements([statement("Luca nutzt Python. Er ist Arzt.", 1)], sources)
    assert not result.is_verified and result.details[0]["sources"] == []


def test_a_claim_below_the_threshold_names_the_similarity_as_the_reason(verifier, sources):
    verifier.embedding_service.generate_embeddings.side_effect = lambda texts: [np.array([0.0, 1.0]) for _ in texts]
    detail = verifier.verify_statements([statement("Luca nutzt Python.", 1)], sources).details[0]
    assert detail["reason"] == "similarity" and detail["similarity"] == 0.0


def test_an_english_claim_is_checked_against_the_english_row(verifier, monkeypatch):
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: frozenset({"luca"}))
    document = "company: Novartis\nposition: Support Specialist\nend_date: ongoing\nduration: 4 years"
    passages, _ = compared_with(verifier, document, "Luca has worked at Novartis for four years.", "work_experiences", "en")
    assert passages == ["duration: 4 years", "Support Specialist, Novartis, 4 years"]


@pytest.fixture
def chatbot(sources):
    service = ChatbotService.__new__(ChatbotService)
    service.retriever = Mock()
    service.generator = Mock()
    service.verifier = Mock()
    service._retrieve_documents = Mock(return_value=sources)
    service._overviews = Mock(return_value=[])
    service.generator.generate_response.return_value = {
        "statements": [statement("Luca arbeitet bei Google.", 1)], "sources": [],
        "confidence": 0.9, "model": "test", "tokens_used": 20,
    }
    service.verifier.verify_statements.return_value = checked([])
    return service


def test_failed_verification_replaces_generated_answer(chatbot):
    result = chatbot.process_message("Welche Projekte?")
    assert "Google" not in result.answer
    assert "Python" in result.answer
    assert result.outcome == "source_fallback"
    assert not result.verification or not result.verification.is_verified


def test_skip_verification_returns_excerpts_without_generation(chatbot, monkeypatch):
    monkeypatch.setenv("SKIP_VERIFICATION", "true")
    monkeypatch.setattr(settings, "SKIP_VERIFICATION", True)
    result = chatbot.process_message("Welche Projekte?")
    assert "Google" not in result.answer
    assert result.outcome == "source_fallback"
    chatbot.generator.generate_response.assert_not_called()


def test_excerpts_stay_readable_and_never_expose_field_labels(chatbot, sources):
    """Visitors see this text verbatim, so it must not become a raw row dump."""
    for source in sources:
        source.document = source.evidence_text()
    answer = chatbot._source_fallback(sources, ChatMode.NATURAL).answer
    assert "Luca nutzt Python seit 2020." in answer
    assert not any(label in answer for label in ("description:", "technologies:", "name:"))


@pytest.mark.parametrize("failure", ["empty", "exception", "verifier_exception"])
def test_incomplete_or_failed_generation_falls_back(chatbot, failure):
    if failure == "empty":
        chatbot.generator.generate_response.return_value["statements"] = []
    elif failure == "exception":
        chatbot.generator.generate_response.side_effect = TimeoutError()
    else:
        chatbot.verifier.verify_statements.side_effect = RuntimeError()
    result = chatbot.process_message("Welche Projekte?")
    assert "Google" not in result.answer
    assert result.outcome == "source_fallback"


@pytest.mark.parametrize("failure,reason", [
    ("outage", "llm_unavailable"), ("no_schema", "invalid_answer"), ("bug", "generator_error"),
    ("empty", "invalid_answer"), ("verifier_exception", "verifier_error"), ("unsupported", "rejected"),
])
def test_every_fallback_names_its_reason(chatbot, caplog, failure, reason):
    """Without it a dead model, a strict verifier and a bug look the same: the
    visitor reads excerpts and the log says source_fallback."""
    if failure in ("outage", "no_schema"):
        chatbot.generator.generate_response.side_effect = GenerationError(reason)
    elif failure == "bug":
        chatbot.generator.generate_response.side_effect = KeyError("answer")
    elif failure == "empty":
        chatbot.generator.generate_response.return_value["statements"] = []
    elif failure == "verifier_exception":
        chatbot.verifier.verify_statements.side_effect = RuntimeError()
    with caplog.at_level(logging.INFO):
        result = chatbot.process_message("Welche Projekte?")
    assert result.outcome == "source_fallback"
    assert result.metadata["fallback_reason"] == reason
    assert f"outcome=source_fallback reason={reason}" in caplog.text


def test_an_answer_carries_no_fallback_reason(chatbot):
    chatbot.verifier.verify_statements.return_value = checked([1])
    assert "fallback_reason" not in chatbot.process_message("Welche Projekte?").metadata


@pytest.mark.parametrize("language,outage,unverified", [
    ("de", "Der KI-Dienst antwortet gerade nicht", "keine geprüfte Antwort"),
    ("en", "The AI service is not responding right now", "do not have a verified answer"),
])
def test_an_outage_is_not_presented_as_a_missing_answer(chatbot, language, outage, unverified):
    chatbot.generator.generate_response.side_effect = GenerationError("llm_unavailable")
    result = chatbot.process_message("Welche Projekte?", language=language)
    assert outage in result.answer
    assert unverified not in result.answer
    assert "Python" in result.answer and result.sources


@pytest.mark.parametrize("language,outage,claim", [
    ("de", "Der KI-Dienst antwortet gerade nicht", "keine Information"),
    ("en", "The AI service is not responding right now", "cannot find"),
])
def test_an_outage_without_excerpts_does_not_claim_missing_data(chatbot, sources, language, outage, claim):
    """"Dazu finde ich keine Information" would be a statement about Luca that
    nobody checked."""
    for source in sources:
        source.similarity = 0.2
    chatbot.generator.generate_response.side_effect = GenerationError("llm_unavailable")
    result = chatbot.process_message("Welche Projekte?", language=language)
    assert outage in result.answer
    assert claim not in result.answer
    # The widget demands citations for every other outcome.
    assert result.outcome == "no_information" and not result.sources
    assert result.metadata["fallback_reason"] == "llm_unavailable"


def test_a_rejected_answer_without_excerpts_stays_distinguishable(chatbot, sources):
    """The evaluation must not count it as the model saying "not in the data"."""
    for source in sources:
        source.similarity = 0.2
    result = chatbot.process_message("Welche Projekte?")
    assert result.outcome == "no_information"
    assert result.metadata["fallback_reason"] == "rejected"


def test_a_question_the_documents_do_not_answer_is_reported_as_such(chatbot):
    chatbot.generator.generate_response.return_value.update(found=False, statements=[])
    result = chatbot.process_message("Hat Luca Kubernetes eingesetzt?")
    assert result.outcome == "no_information"
    assert "keine Information" in result.answer
    assert "fallback_reason" not in result.metadata
    chatbot.verifier.verify_statements.assert_not_called()


def test_no_results_has_honest_outcome_and_timings(chatbot):
    chatbot._retrieve_documents.return_value = []
    result = chatbot.process_message("Hat Luca Erfahrung mit COBOL?")
    assert result.outcome == "no_information"
    assert not result.sources
    assert "timings_ms" in result.metadata
    chatbot.generator.generate_response.assert_not_called()


def test_no_arbitrary_recent_records_on_empty_search(sources):
    service = ChatbotService.__new__(ChatbotService)
    service.retriever = Mock()
    service.retriever.search.return_value = []
    service.retriever.get_fallback_results.return_value = sources
    assert service._retrieve_documents("Unbekannt", ChatMode.NATURAL) == []
    service.retriever.get_fallback_results.assert_not_called()


def test_only_cited_sources_are_listed_and_counted_from_one(chatbot):
    """The second row of the evidence is the only source the visitor sees, so it is number 1."""
    chatbot.generator.generate_response.return_value["statements"] = [statement("Luca nutzt React.", 1, 2)]
    chatbot.verifier.verify_statements.return_value = checked([2])
    result = chatbot.process_message("Welche Technologien?")
    assert result.outcome == "answered"
    assert result.answer == "Luca nutzt React [1]."
    assert [(s.index, s.title) for s in result.sources] == [(1, "React Arbeit")]
    assert result.verification.is_verified


def answer(chatbot, statements, supported_by, language="de"):
    chatbot.generator.generate_response.return_value["statements"] = statements
    chatbot.verifier.verify_statements.return_value = checked(*supported_by, texts=[each.text for each in statements])
    return chatbot.process_message("Welche Technologien?", language=language)


@pytest.fixture
def overview():
    """What overview_service adds to the rows that were found."""
    return SearchResult(0, "overview", "Skills im Überblick", "", "skills-overview", "skills", "skills-overview", 0.0, {})


def test_an_overview_stands_behind_the_rows_and_can_be_cited(chatbot, sources, overview):
    chatbot._overviews.return_value = [overview]
    result = answer(chatbot, [statement("Luca kennt Python und React.", 3)], [[3]])
    given = chatbot.generator.generate_response.call_args.args[1]
    assert given == [*sources, overview]
    # A number has to mean the same row to the model and to the check.
    assert chatbot.verifier.verify_statements.call_args.args[1] == given
    assert chatbot.verifier.verify_statements.call_args.kwargs["question"] == "Welche Technologien?"
    assert result.answer == "Luca kennt Python und React [1]."
    assert [(s.index, s.table, s.slug) for s in result.sources] == [(1, "overview", "skills-overview")]


def test_sources_are_numbered_in_the_order_the_visitor_reads_them(chatbot, overview):
    chatbot._overviews.return_value = [overview]
    result = answer(chatbot, [statement("Luca kennt Python und React.", 3), statement("Luca arbeitet bei Google.", 1),
                              statement("Luca nutzt React und Python.", 2, 3)], [[3], [], [2, 3]])
    assert result.answer == "Luca kennt Python und React [1]. Luca nutzt React und Python [1][2]."
    assert [(s.index, s.title) for s in result.sources] == [(1, "Skills im Überblick"), (2, "React Arbeit")]


def test_the_visitor_reads_the_text_of_the_check(chatbot, overview):
    """A statement about all rows comes back in the words of the overview, and its lists are one source."""
    other = SearchResult(0, "overview", "Skills im Überblick", "", "skills-overview", "skills", "skills-overview", 0.0, {})
    chatbot._overviews.return_value = [overview, other]
    chatbot.generator.generate_response.return_value["statements"] = [
        statement("Er kann viel.", 3), statement("Er kann noch mehr.", 4), statement("Er kann wirklich viel.", 3)]
    chatbot.verifier.verify_statements.return_value = checked([3], [4], [3], texts=[
        "Luca hat 18 Skills.", "Luca kennt 4 Programmiersprachen.", "Luca hat 18 Skills."])
    result = chatbot.process_message("Welche Skills hat Luca?")
    # Said once, although two statements chose it.
    assert result.answer == "Luca hat 18 Skills [1]. Luca kennt 4 Programmiersprachen [1]."
    assert [(s.index, s.slug) for s in result.sources] == [(1, "skills-overview")]
    assert result.metadata["statements_dropped"] == 0


def test_a_sentence_said_twice_keeps_the_sources_of_both(chatbot):
    result = answer(chatbot, [statement("Luca nutzt React.", 1), statement("Luca nutzt React.", 2)], [[1], [2]])
    assert result.answer == "Luca nutzt React [1][2]."


def test_a_computed_sentence_can_open_the_answer(chatbot, overview):
    """It is complete by itself. "Er nutzt auch React." needs the sentence before it."""
    overview.listing = Listing("Luca hat 2 Skills", ("Python", "React"))
    chatbot._overviews.return_value = [overview]
    result = answer(chatbot, [statement("Luca arbeitet bei Google.", 1), statement("Er nutzt auch React.", 2),
                              statement("Luca hat 2 Skills.", 3), statement("Python nutzt er seit 2020.", 1)], [[], [2], [3], [1]])
    assert result.outcome == "answered"
    assert result.answer == "Luca hat 2 Skills [1]. Python nutzt er seit 2020 [2]."
    assert result.metadata["statements_dropped"] == 2


def test_an_overview_is_never_quoted_as_an_excerpt(chatbot, overview):
    """It was not found for this question, it is always there."""
    chatbot._overviews.return_value = [overview]
    result = chatbot.process_message("Welche Skills hat Luca?")
    assert result.outcome == "source_fallback" and "Überblick" not in result.answer
    assert "overview" not in {source.table for source in result.sources}
    assert result.metadata["results_count"] == 2


def test_an_overview_alone_does_not_ask_the_model(chatbot, overview):
    chatbot._retrieve_documents.return_value = []
    chatbot._overviews.return_value = [overview]
    assert chatbot.process_message("Hat Luca Erfahrung mit COBOL?").outcome == "no_information"
    chatbot.generator.generate_response.assert_not_called()


def test_excerpts_need_no_overview(chatbot, monkeypatch):
    chatbot.process_message("Welche Skills?", ChatMode.LISTEN)
    monkeypatch.setattr(settings, "SKIP_VERIFICATION", True)
    chatbot.process_message("Welche Skills?")
    chatbot._overviews.assert_not_called()


@pytest.mark.parametrize("mode,limit,use_mmr", [(ChatMode.NATURAL, 12, False), (ChatMode.LISTEN, 5, True)])
def test_the_model_gets_more_rows_than_a_visitor_reads(chatbot, sources, mode, limit, use_mmr):
    """Diversity makes a short list of excerpts readable. The model needs every row
    about the topic, and MMR replaced the second one with something unrelated."""
    del chatbot._retrieve_documents
    chatbot.retriever.search.return_value = sources
    chatbot.process_message("Welche Projekte?", mode)
    asked = chatbot.retriever.search.call_args.kwargs
    assert (asked["limit"], asked["use_mmr"]) == (limit, use_mmr)


def test_an_unsupported_addition_is_left_out_instead_of_the_whole_answer(chatbot):
    result = answer(chatbot, [statement("Luca nutzt Python.", 1), statement("Luca arbeitet bei Google.", 1),
                              statement("Luca nutzt React.", 2)], [[1], [], [2]])
    assert result.outcome == "answered"
    assert result.answer == "Luca nutzt Python [1]. Luca nutzt React [2]."
    assert [s.index for s in result.sources] == [1, 2]
    assert result.metadata["statements_dropped"] == 1
    # The confidence is that of what the visitor reads.
    assert result.confidence == 0.8


def test_an_answer_without_its_first_statement_is_no_answer(chatbot):
    """The first statement answers the question, the others only add to it."""
    result = answer(chatbot, [statement("Luca arbeitet bei Google.", 1), statement("Luca nutzt React.", 2)], [[], [2]])
    assert result.outcome == "source_fallback"
    assert result.metadata["fallback_reason"] == "rejected"
    assert "Google" not in result.answer


@pytest.mark.parametrize("statements,expected", [
    ([("Luca nutzt Python.", 1), ("Luca nutzt React", 2)], "Luca nutzt Python [1]. Luca nutzt React [2]."),
    ([("Luca nutzt Python.", 1, 2)], "Luca nutzt Python [1][2]."),
    ([("Luca studiert seit 2024. Er programmiert viel.", 1)], "Luca studiert seit 2024. Er programmiert viel [1]."),
    # The period of an abbreviation belongs to the word, the one after a grade does not.
    ([("Das Modell folgt dem Paper von Ho et al.", 1)], "Das Modell folgt dem Paper von Ho et al. [1]."),
    ([("Luca erreichte die Note 6.", 1)], "Luca erreichte die Note 6 [1]."),
])
def test_statements_are_shown_with_their_sources(chatbot, statements, expected):
    result = answer(chatbot, [statement(*each) for each in statements], [list(numbers) for _, *numbers in statements])
    assert result.answer == expected


def test_a_longer_enumeration_is_shown_as_a_list(chatbot):
    result = answer(chatbot, [statement(f"Luca nutzt Werkzeug {letter}.", 1) for letter in "ABCDE"],
                    [[1], [1], [], [1], [1]])
    assert result.answer.split("\n") == [f"• Luca nutzt Werkzeug {letter} [1]." for letter in "ABDE"]


@pytest.mark.parametrize("language", ["de", "en"])
def test_the_search_is_told_the_language_of_the_question(chatbot, sources, language):
    del chatbot._retrieve_documents
    chatbot.retriever.search.return_value = sources
    chatbot.verifier.verify_statements.return_value = checked([1])
    chatbot.process_message("Which projects?", language=language)
    assert chatbot.retriever.search.call_args.kwargs["language"] == language


def test_an_english_excerpt_is_not_announced_as_german(chatbot, sources):
    """The rows are translated before they are quoted, and cut by English rules."""
    sources[0].content = "He used tools, e.g. Python and SQL. He also cooked."
    chatbot.generator.generate_response.side_effect = GenerationError("invalid_answer")
    result = chatbot.process_message("Which tools?", language="en")
    assert "German" not in result.answer
    assert "He used tools, e.g. Python and SQL. [1]" in result.answer


@pytest.mark.parametrize("language", ["de", "en"])
def test_each_language_is_checked_with_its_own_threshold(chatbot, language):
    result = answer(chatbot, [statement("Luca nutzt React.", 2)], [[2]], language)
    expected = settings.VERIFICATION_THRESHOLD_EN if language == "en" else settings.VERIFICATION_THRESHOLD
    asked = chatbot.verifier.verify_statements.call_args.kwargs
    assert (asked["threshold"], asked["language"]) == (expected, language)
    assert result.verification.threshold == expected


@pytest.fixture
def noisy_results():
    """The shape behind the owner's complaint about "wo arbeitest du?": one
    plausible row, and two weaker ones from unrelated sections."""
    return [
        SearchResult(1, "work_experiences", "Applikationsentwickler bei Novartis",
                     "Entwicklung interner Web-Applikationen im Bereich Clinical Data. "
                     "Zusätzlich Betreuung der Datenpipelines und Abstimmung mit den Fachbereichen.",
                     "work", "experience", "work", 0.482, {}),
        SearchResult(2, "hobbies", "Fitness", "Krafttraining viermal pro Woche.",
                     "fitness", "hobbies", "fitness", 0.401, {}),
        SearchResult(3, "projects", "Heim Netzwerk", "Aufbau eines Heimnetzwerks mit VLANs.",
                     "heim", "projects", "heim", 0.372, {}),
    ]


def test_excerpts_say_they_are_unverified_and_quote_one_sentence(chatbot, noisy_results):
    """This is the "1 zu 1 Supabase Export" the owner reported: whole rows, no
    statement that nothing was verified, unrelated sections alongside."""
    answer = chatbot._source_fallback(noisy_results, ChatMode.NATURAL).answer
    assert "keine geprüfte Antwort" in answer
    assert "Novartis" in answer
    # One sentence of the row, not the paragraph.
    assert "Clinical Data." in answer
    assert "Datenpipelines" not in answer
    # Weaker rows from other sections are not presented as related answers.
    assert "Fitness" not in answer and "Heim Netzwerk" not in answer


def test_excerpts_stay_within_two_entries(chatbot):
    """Three equally close education rows answer "was hat er studiert"; a chat
    answer still shows two of them, not the whole table."""
    degrees = [SearchResult(index, "education", f"Abschluss {index}", f"Studium {index}.",
                            f"edu-{index}", "education", f"edu-{index}", 0.48 - index / 100, {})
               for index in (1, 2, 3)]
    response = chatbot._source_fallback(degrees, ChatMode.NATURAL)
    assert response.answer.count("•") == 2
    assert len(response.sources) == 2
    # Citation numbers still address the sources that are shown.
    assert {int(n) for n in re.findall(r"\[(\d+)\]", response.answer)} == {s.index for s in response.sources}


def test_a_close_row_from_another_section_is_not_listed_as_a_second_answer(chatbot):
    """The reported case: a hobby row 0.006 behind the job row. Measured on the
    live corpus for "Wo hat luca gearbeitet?" (Novartis 0.440, Heim Netzwerk
    0.434), and the reason the answer read like a database export."""
    job = SearchResult(1, "work_experiences", "IT-Supporter bei Novartis",
                       "Second Level Support für interne Systeme.", "work", "experience", "work", 0.440, {})
    hobby = SearchResult(2, "hobbies", "Heim Netzwerk", "Aufbau eines Heimnetzwerks mit VLANs.",
                         "heim", "hobbies", "heim", 0.434, {})
    hobby.off_topic = True  # A work question damps the hobby table.
    response = chatbot._source_fallback([job, hobby], ChatMode.NATURAL)
    assert "Novartis" in response.answer
    assert "Heim Netzwerk" not in response.answer
    assert [source.table for source in response.sources] == ["work_experiences"]


def test_a_row_from_a_section_nobody_asked_about_is_never_quoted(chatbot):
    """Measured: "Heim Netzwerk" scores 0.519 for "Kann er Docker?", above every
    project row. Intent damps the hobby table, and a damped row is evidence for
    the model but never an answer on its own."""
    hobby = SearchResult(1, "hobbies", "Heim Netzwerk", "Aufbau eines Heimnetzwerks mit VLANs.",
                         "heim", "hobbies", "heim", 0.519, {})
    hobby.off_topic = True
    project = SearchResult(2, "projects", "PostFinance Horizons", "Hackathon-Projekt mit Docker.",
                           "pfh", "projects", "pfh", 0.421, {})
    response = chatbot._source_fallback([hobby, project], ChatMode.NATURAL)
    assert "Heim Netzwerk" not in response.answer
    assert "PostFinance Horizons" in response.answer


def test_excerpts_below_the_floor_are_not_offered_at_all(chatbot, noisy_results):
    for result in noisy_results:
        result.similarity = 0.3
    response = chatbot._source_fallback(noisy_results, ChatMode.NATURAL)
    assert response.outcome == "no_information"
    assert not response.sources


@pytest.mark.parametrize('pronoun', ['I', "I'm", 'He', 'Luca'])
def test_english_age_claims_pass_fact_checks_but_wrong_ages_do_not(verifier, pronoun):
    source = SearchResult(1, 'contact_info', 'Luca', '', 'contact', 'contact', 'contact', 0.8, {})
    source.document = 'full_name: Luca\nage: 23 Jahre alt'
    verb = '' if pronoun == "I'm" else ' am' if pronoun == 'I' else ' is'
    assert supported(verifier, [source], (f'{pronoun}{verb} 23 years old.', 1), language='en')
    assert not supported(verifier, [source], (f'{pronoun}{verb} 24 years old.', 1), language='en')
