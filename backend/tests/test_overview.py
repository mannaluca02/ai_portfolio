"""Questions about all rows together, which no single row answers.

The sentences about them are computed. The model chooses one, and whatever it says
itself, the visitor reads the computed sentence.
"""
from datetime import date
from unittest.mock import Mock

import numpy as np
import pytest

from app.services import overview_service, verifier_service
from app.services.claim_rules import Corpus, Listing, in_words_of
from app.services.generator_service import Statement
from app.services.overview_service import overview_sources
from app.services.retriever_service import SearchResult
from app.services.verifier_service import VerifierService

SKILLS = [("Python", "Expert", "Backend"), ("PHP", "Expert", "Backend"), ("MySQL / MariaDB", "Expert", "Database"),
          ("Docker", "Beginner", "DevOps"), ("React", "Beginner", "Frontend")]
PROJECTS = [("Paxi (Pax Digital Advisor)", "Hackathon", "2026-10-30", "2026-11-01", 5),
            ("PostFinance Horizons", "Hackathon", "2026-08-21", "2026-08-23", 4),
            ("Vereinsshop", "Startup", "2023-06-06", None, 3),
            ("Fourier Analysis", "Academic", "2025-04-28", "2025-06-10", 1)]


def tables():
    return {
        "skills": [dict(id=n, name=name, skill_level=level, category=category)
                   for n, (name, level, category) in enumerate(SKILLS, 1)],
        "projects": [dict(id=n, name=name, project_type=kind, start_date=date.fromisoformat(start),
                          end_date=end and date.fromisoformat(end), team_size=team)
                     for n, (name, kind, start, end, team) in enumerate(PROJECTS, 1)],
        "contact_info": [dict(id=1, full_name="Ada Muster", title="Studentin", city="Basel", country="Schweiz",
                              availability="Offen für Praktika", birth_date=date(2003, 5, 17))],
        "education": [dict(id=1, institution="FHNW", degree="BSc Data Science", location="Windisch",
                           start_date=date(2024, 9, 9), end_date=None),
                      dict(id=2, institution="Kantonsschule", degree="Matura", location="Basel",
                           start_date=date(2018, 8, 1), end_date=date(2021, 7, 1))],
        "work_experiences": [dict(id=1, company="Beispiel AG", position="Supporterin", employment_type="Vollzeit",
                                  location="Basel", start_date=date(2020, 8, 10), end_date=date(2024, 8, 9))],
        "languages": [dict(id=1, name="Deutsch", level="Muttersprache"), dict(id=2, name="Englisch", level="B2")],
    }


def database(rows, translations=()):
    """Answers a query with the rows of the table that it names."""
    def execute(statement, parameters=None):
        sql = str(statement)
        if "content_translations" in sql:
            found = [row for row in translations if row["source_table"] == parameters["table"]]
        else:
            found = next(rows[table] for table in rows if f"FROM {table}" in sql)
        result = Mock()
        result.mappings.return_value.all.return_value = found
        return result
    db = Mock()
    db.execute.side_effect = execute
    return db


@pytest.fixture(autouse=True)
def fresh(monkeypatch):
    monkeypatch.setattr(overview_service, "_cache", {})
    monkeypatch.setattr(overview_service, "local_today", lambda: date(2026, 12, 31))


def sentences(db, language="de"):
    return [source.evidence_text() for source in overview_sources(db, language) if source.listing]


def profile(db, language="de"):
    return next(source for source in overview_sources(db, language) if source.parts)


def test_every_list_is_a_sentence_of_its_own():
    assert sentences(database(tables())) == [
        "Ada hat 5 Skills in 4 Kategorien: Python, PHP, MySQL / MariaDB, Docker und React.",
        "Ada hat Skills in 4 Kategorien: Backend, Database, DevOps und Frontend.",
        "Ada kennt 2 Programmiersprachen: Python und PHP.",
        "Ada hat 2 Skills im Bereich Backend: Python und PHP.",
        "Ada hat einen Skill im Bereich Database: MySQL / MariaDB.",
        "Ada hat einen Skill im Bereich DevOps: Docker.",
        "Ada hat einen Skill im Bereich Frontend: React.",
        "Ada hat 3 Skills auf dem Niveau Expert: Python, PHP und MySQL / MariaDB.",
        "Ada hat 2 Skills auf dem Niveau Beginner: Docker und React.",
        "Ada hat an 4 Projekten gearbeitet: Paxi (Pax Digital Advisor), PostFinance Horizons, Vereinsshop und Fourier Analysis.",
        "Ada hat an einem Studienprojekt gearbeitet: Fourier Analysis.",
        "Ada hat an einem Startup-Projekt gearbeitet: Vereinsshop.",
        "Ada hat an 2 Hackathon-Projekten gearbeitet: Paxi (Pax Digital Advisor) und PostFinance Horizons.",
        "Ada arbeitet an einem laufenden Projekt: Vereinsshop.",
        "Ada hat 3 Projekte abgeschlossen: Paxi (Pax Digital Advisor), PostFinance Horizons und Fourier Analysis.",
        "Ada hat an einem Projekt allein gearbeitet: Fourier Analysis.",
        "Ada hat an 3 Teamprojekten gearbeitet: Paxi (Pax Digital Advisor), PostFinance Horizons und Vereinsshop.",
        "Ada spricht 2 Sprachen: Deutsch und Englisch.",
    ]


def test_each_source_leads_to_its_section():
    links = {(source.title, source.slug, source.section) for source in overview_sources(database(tables()))}
    assert links == {("Skills im Überblick", "skills-overview", "skills"),
                     ("Projekte im Überblick", "projects-overview", "projects"),
                     ("Kurzprofil", "profile-overview", "about")}


def test_the_profile_has_only_what_is_current():
    text = profile(database(tables())).evidence_text()
    assert "BSc Data Science" in text and "Matura" not in text
    # The only job is over.
    assert "Beispiel AG" not in text
    # He lives in Basel and studies in Windisch.
    assert "Offen für Praktika" in text and "Windisch" in text and "Englisch" in text
    # The age is a public fact, the date of birth is not.
    assert "23 Jahre alt" in text and "2003" not in text


def test_a_planned_date_makes_nothing_current_and_nothing_finished():
    rows = tables()
    rows["projects"] = [dict(id=n, name=name, project_type="Personal", team_size=1, start_date=start and date.fromisoformat(start),
                             end_date=end and date.fromisoformat(end)) for n, (name, start, end) in enumerate([
        ("Endet bald", "2026-09-01", "2027-01-31"), ("Endet heute", "2026-09-01", "2026-12-31"),
        ("Beginnt erst", "2027-03-01", None), ("Endete gestern", "2026-09-01", "2026-12-30"), ("Ohne Datum", None, None)], 1)]
    rows["education"].append(dict(id=3, institution="ETH", degree="MSc", location="Zürich", start_date=date(2027, 9, 1), end_date=None))
    db = database(rows)
    assert "Ada arbeitet an 2 laufenden Projekten: Endet bald und Endet heute." in sentences(db)
    assert "Ada hat ein Projekt abgeschlossen: Endete gestern." in sentences(db)
    assert "BSc Data Science" in profile(db).evidence_text() and "MSc" not in profile(db).evidence_text()


def test_an_english_overview_uses_the_translations():
    db = database(tables(), [
        {"source_table": "projects", "source_id": 3, "field": "name", "value": "Club shop"},
        {"source_table": "projects", "source_id": 3, "field": "description", "value": "Not selected, not shown"},
    ])
    said = sentences(db, "en")
    assert "Ada is working on one ongoing project: Club shop." in said
    assert "Ada has 2 skills in the category Backend: Python and PHP." in said
    # The rows of the languages are not translated.
    assert "Ada speaks 2 languages: German and English." in said
    assert "23 years old" in profile(db, "en").evidence_text()
    assert not any("Not selected" in source.evidence_text() for source in overview_sources(db, "en"))


@pytest.mark.parametrize("language", ["de", "en"])
def test_both_languages_have_the_same_sentences(language):
    words, other = (overview_service.WORDS[each] for each in (language, "de"))
    assert words.keys() == other.keys()
    for kind in words.keys() - {"titles"}:
        assert len(words[kind]) == 2 and ("{value}" in words[kind][0]) == ("{value}" in other[kind][0])


def test_the_rows_are_read_once_a_day_and_language(monkeypatch):
    db = database(tables())
    overview_sources(db, "de")
    reads = db.execute.call_count
    overview_sources(db, "de")
    assert db.execute.call_count == reads
    # From the next day on, an age or an end date can have changed.
    monkeypatch.setattr(overview_service, "local_today", lambda: date(2027, 5, 17))
    assert "24 Jahre alt" in profile(db).evidence_text()


def test_a_table_without_rows_has_no_sentence():
    rows = tables()
    rows["projects"], rows["languages"] = [], []
    assert {source.slug for source in overview_sources(database(rows))} == {"skills-overview", "profile-overview"}
    assert not any("Sprachen" in sentence for sentence in sentences(database(rows)))


def test_a_failing_database_costs_the_overview_and_is_not_remembered():
    broken = Mock()
    broken.execute.side_effect = RuntimeError("connection lost")
    assert overview_sources(broken, "de") == []
    # Postgres refuses every further statement of the request until then.
    broken.rollback.assert_called_once()
    assert overview_sources(database(tables()), "de")


BEGINNER = Listing("Ada hat 2 Skills auf dem Niveau Beginner", ("Docker", "React"))
EXPERT = Listing("Ada hat 3 Skills auf dem Niveau Expert", ("Python", "PHP", "MySQL / MariaDB"))
HACKATHONS = Listing("Ada hat an 2 Hackathon-Projekten gearbeitet", ("Paxi (Pax Digital Advisor)", "PostFinance Horizons"))
CORPUS = Corpus(frozenset({"ada", "adas"}), frozenset({"python", "php", "docker", "react", "mysql", "mariadb", "paxi"}),
                frozenset({"python", "php", "docker", "react", "mysql", "mariadb", "paxi", "betrieb"}))


@pytest.mark.parametrize("claim,said", [
    # As short as the claim, which calls the names as people call them.
    ("Ada hat 3 Skills auf dem Niveau Expert, darunter MySQL.", "Ada hat 3 Skills auf dem Niveau Expert, darunter MySQL / MariaDB."),
    ("Drei ihrer Skills sind auf Niveau Expert.", "Ada hat 3 Skills auf dem Niveau Expert."),
    ("Python, PHP und MariaDB sind auf Niveau Expert.", "ALL"),
    # Neither a name nor the count: nothing may be missing.
    ("Ada hat Skills auf dem Niveau Expert.", "ALL"),
    ("Manches kann Ada besonders gut.", "ALL"),
    # What is wrong is put right.
    ("Ada hat fünf Skills auf dem Niveau Expert.", "ALL"),
    # Shortened, these would sound like a yes to a name that is not on the list.
    ("Ada hat 3 Skills auf dem Niveau Expert, darunter Docker.", "ALL"),
    ("Ada hat 3 Skills auf dem Niveau Expert, darunter Python und Kubernetes.", "ALL"),
    ("Zu den 3 Skills auf dem Niveau Expert gehört auch Testing.", "ALL"),
    ("Ada hat 3 Skills auf dem Niveau Expert, darunter R.", "ALL"),
    ("Ada hat 3 Skills auf dem Niveau Expert, darunter S3.", "ALL"),
])
def test_a_list_speaks_for_itself(claim, said):
    assert in_words_of([EXPERT], claim, CORPUS) == (EXPERT.text if said == "ALL" else said)


def test_a_name_with_a_subtitle_is_known_by_either_half():
    listing = Listing("Ada hat an 2 Studienprojekten gearbeitet",
                      ("Graphanalyse einer Redaktion: 20 Minuten 2020–2024", "Fourier Analysis"))
    for called in ("die Graphanalyse einer Redaktion", "20 Minuten 2020–2024", "die Analyse von 20 Minuten"):
        assert in_words_of([listing], f"Ada hat an 2 Studienprojekten gearbeitet, darunter {called}.", CORPUS) == (
            "Ada hat an 2 Studienprojekten gearbeitet, darunter Graphanalyse einer Redaktion: 20 Minuten 2020–2024.")


@pytest.mark.parametrize("question,shortened", [
    ("Wie viele Skills hat Ada auf dem Niveau Expert?", True),
    ("Gib mir bitte schon mal einen Überblick: welche Skills beherrscht sie im Betrieb?", True),
    # The count alone would sound like a yes. Docker is a skill, but not on this level.
    ("Hat Ada Erfahrung mit COBOL?", False), ("kennt ada auch s3?", False), ("Kann sie R?", False),
    ("Beherrscht sie Docker im Betrieb?", False),
])
def test_a_count_only_answers_a_question_about_the_count(question, shortened):
    said = in_words_of([EXPERT], "Ada hat 3 Skills auf dem Niveau Expert.", CORPUS, question)
    assert said == ("Ada hat 3 Skills auf dem Niveau Expert." if shortened else EXPERT.text)


def test_an_english_question_about_the_count():
    listing = Listing("Ada has worked on 2 projects alone", ("Paxi", "Horizons"), "en")
    for question, said in (("How many projects has she done alone so far, and how many in teams?", "Ada has worked on 2 projects alone."),
                           ("Has she done projects with Kubernetes?", listing.text)):
        assert in_words_of([listing], "Ada has worked on 2 projects alone.", CORPUS, question) == said


def test_a_question_does_not_choose_the_names():
    """They are those of the claim. The question only decides whether these are enough."""
    assert in_words_of([EXPERT], "Ada hat 3 Skills auf dem Niveau Expert, darunter PHP.", CORPUS, "Kann sie PHP und Python?") == (
        "Ada hat 3 Skills auf dem Niveau Expert, darunter PHP.")


def test_two_lists_are_two_sentences():
    claim = "Expert ist Ada in Python und MySQL, Beginner in Docker."
    assert in_words_of([EXPERT, BEGINNER], claim, CORPUS) == (
        "Ada hat 3 Skills auf dem Niveau Expert, darunter Python und MySQL / MariaDB. "
        "Ada hat 2 Skills auf dem Niveau Beginner, darunter Docker.")
    # "Kubernetes" is on neither.
    assert in_words_of([EXPERT, BEGINNER], "Expert ist Ada in Python und Kubernetes.", CORPUS).count(":") == 2


def test_an_english_list():
    listing = Listing("Ada knows 3 programming languages", ("Python", "Java", "PHP"), "en")
    assert listing.text == "Ada knows 3 programming languages: Python, Java and PHP."
    assert in_words_of([listing], "She knows programming languages such as Java.") == (
        "Ada knows 3 programming languages, including Java.")
    assert in_words_of([listing], "Three is Ada's total of programming languages so far.", CORPUS) == (
        "Ada knows 3 programming languages.")


@pytest.fixture
def verifier(monkeypatch):
    """Every passage is close, so that only the rules decide about rows."""
    monkeypatch.setattr(verifier_service, "cached_subject_names", lambda: CORPUS.names)
    monkeypatch.setattr(verifier_service, "cached_corpus_entities", lambda: CORPUS.entities)
    monkeypatch.setattr(verifier_service, "cached_corpus_vocabulary", lambda: CORPUS.vocabulary)
    service = VerifierService.__new__(VerifierService)
    service.verification_threshold = 0.6
    service.embedding_service = Mock()
    service.embedding_service.generate_embeddings.side_effect = lambda texts: [np.array([1.0, 0.0]) for _ in texts]
    service.embedding_service.embed_documents.side_effect = lambda texts: [np.array([1.0, 0.0]) for _ in texts]
    return service


def listed(listing):
    source = SearchResult(0, "overview", "Überblick", "", "overview", "skills", "overview", 0.0, {})
    source.document, source.listing = listing.text, listing
    return source


PAXI = SearchResult(1, "projects", "Paxi (Pax Digital Advisor)", "Sprachgesteuerter Berater, 2. Platz.", "paxi", "projects",
                    "paxi", 0.9, {})


@pytest.mark.parametrize("text", [
    "Ada hat zwei Hackathons gewonnen.",
    "Paxi ist Adas einziges Hackathon-Projekt.",
    # True, and the row would support it. But whoever cites a list talks about all rows.
    "Paxi ist ein sprachgesteuerter Berater.",
])
@pytest.mark.parametrize("sources", [[2], [1, 2], [2, 1]])
def test_a_statement_that_cites_a_list_is_replaced_by_it(verifier, text, sources):
    detail = verifier.verify_statements([Statement(text=text, sources=sources)], [PAXI, listed(HACKATHONS)]).details[0]
    assert detail["sentence"] == HACKATHONS.text
    assert detail["is_verified"] and detail["sources"] == [2]


@pytest.mark.parametrize("first,second,said", [
    ("Ada hat an 2 Hackathon-Projekten gearbeitet.", "Dazu gehört unter anderem Paxi.", HACKATHONS.text),
    ("Ada hat an 2 Hackathon-Projekten gearbeitet.", "Ada hat an Paxi gearbeitet.",
     "Ada hat an 2 Hackathon-Projekten gearbeitet, darunter Paxi (Pax Digital Advisor)."),
])
def test_two_statements_about_one_list_become_one_sentence(verifier, first, second, said):
    """The count and then the names is how a model answers "Wie viele?". Each of them
    alone would repeat the beginning of the other."""
    details = verifier.verify_statements(
        [Statement(text=first, sources=[2]), Statement(text="Ada kennt Docker.", sources=[1]), Statement(text=second, sources=[2])],
        [listed(BEGINNER), listed(HACKATHONS)]).details
    assert [detail["sentence"] for detail in details] == [said, BEGINNER.text, said]


def test_the_order_of_two_cited_lists_does_not_matter(verifier):
    details = verifier.verify_statements(
        [Statement(text="Ada hat an 2 Hackathon-Projekten gearbeitet.", sources=[1, 2]),
         Statement(text="Ada hat 2 Skills auf dem Niveau Beginner.", sources=[2, 1])],
        [listed(BEGINNER), listed(HACKATHONS)]).details
    assert details[0]["sentence"] == details[1]["sentence"]


def test_the_question_reaches_the_lists(verifier):
    count = [Statement(text="Ada hat an 2 Hackathon-Projekten gearbeitet.", sources=[1])]
    said = [verifier.verify_statements(count, [listed(HACKATHONS)], question=question).details[0]["sentence"]
            for question in ("An wie vielen Hackathon-Projekten hat Ada gearbeitet?", "War Ada am HackZurich?")]
    assert said == ["Ada hat an 2 Hackathon-Projekten gearbeitet.", HACKATHONS.text]


@pytest.mark.parametrize("claim,expected", [
    ("Paxi ist ein sprachgesteuerter Berater.", True),
    ("Paxi ist Adas einziges Hackathon-Projekt.", False), ("Ada hat zwei Hackathons gewonnen.", False),
    ("Paxi war Adas erstes Projekt.", False), ("Ada hat nur Paxi gebaut.", False),
])
def test_one_row_never_speaks_for_the_others(verifier, claim, expected):
    result = verifier.verify_statements([Statement(text=claim, sources=[1])], [PAXI, listed(HACKATHONS)])
    assert result.is_verified is expected


@pytest.mark.parametrize("claim,expected", [
    ("Ada studiert noch an der FHNW.", True), ("Ada ist 23 Jahre alt.", True), ("Ada spricht Englisch.", True),
    ("Ada hat das Studium abgeschlossen.", False), ("Ada ist 24 Jahre alt.", False),
    # Each row stands for itself: the B2 belongs to English.
    ("Ada spricht Deutsch auf Niveau B2.", False), ("Ada spricht Französisch.", False),
])
def test_the_profile_is_checked_like_the_rows_it_comes_from(verifier, claim, expected):
    source = profile(database(tables()))
    assert verifier.verify_statements([Statement(text=claim, sources=[1])], [source]).is_verified is expected
