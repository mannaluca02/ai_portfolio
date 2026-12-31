from datetime import date
from decimal import Decimal
from types import SimpleNamespace

import pytest

from app.services import document_service
from app.services.document_service import Passage, document_from_record, document_passages, document_text
from app.services.retriever_service import SearchResult


def test_project_technologies_and_role_are_embedded_not_only_description():
    row = {"name": "CNN", "description": "Image classification", "technologies": ["Python", "PyTorch"],
           "your_role": "Data Scientist", "start_date": date(2026, 3, 17)}
    text = document_text("projects", row)
    assert "PyTorch" in text
    assert "Data Scientist" in text
    assert "2026-03-17" in text
    assert text == document_from_record("projects", SimpleNamespace(**row))


def test_numbers_zero_values_and_education_achievements_are_preserved():
    text = document_text("education", {"institution": "FHNW", "grade": Decimal("5.5"),
                                      "achievements": ["Rang 9 von 97"], "end_date": None})
    assert "5.5" in text
    assert "Rang 9 von 97" in text
    assert "None" not in text
    assert "0" in document_text("skills", {"name": "Python", "years_of_experience": 0})


def test_phone_field_and_its_formatted_copy_in_bio_are_removed():
    text = document_text("contact_info", {"full_name": "Synthetic Person", "phone": "+41 79 123 45 67",
        "bio": "Kontakt unter +41 (79) 123-45-67.", "email": "test@example.com", "city": "Basel"})
    assert "123" not in text
    assert "phone" not in text
    assert "test@example.com" in text
    assert "Basel" in text


def test_phone_denylist_applies_to_other_tables_too():
    text = document_text("projects", {"name": "Test", "description": "Call +41 79 123 45 67"},
                         phone_numbers=["+41791234567"])
    assert "123" not in text


def test_unknown_fields_vectors_and_credentials_never_enter_documents():
    text = document_text("projects", {"name": "Test", "embedding": [0.7], "secret": "do-not-copy",
                                     "api_key": "private", "phone": "+41791234567"})
    assert text == "name: Test"


@pytest.mark.parametrize("table,row,expected", [
    ("work_experiences", {"responsibilities": ["Database indexing"]}, "Database indexing"),
    ("skills", {"skill_level": "Expert"}, "Expert"),
    ("certificates", {"issuing_organization": "Example University"}, "Example University"),
    ("hobbies", {"since_year": 2015}, "2015"),
    ("social_links", {"platform": "GitHub", "url": "https://github.com/example"}, "https://github.com/example"),
    ("contact_info", {"availability": "Available"}, "Available"),
])
def test_table_specific_fields_are_covered(table, row, expected):
    assert expected in document_text(table, row)


def test_unknown_table_fails_explicitly():
    with pytest.raises(ValueError):
        document_text("not_a_table", {"name": "Test"})


def test_search_result_uses_canonical_text_and_removes_phone():
    source = SearchResult(1, "contact_info", "Test", "Synthetic bio", "contact", "contact", "contact", 0.8,
                          {"phone": "+41791234567", "city": "Basel"})
    assert source.evidence_text() == document_text("contact_info", {
        "full_name": "Test", "bio": "Synthetic bio", "phone": "+41791234567", "city": "Basel"})


def retrieved_project():
    from unittest.mock import Mock

    from app.services.retriever_service import RetrieverService

    row = SimpleNamespace(name="CNN", description="Images", technologies=["PyTorch"])
    service = RetrieverService.__new__(RetrieverService)
    service.db = Mock()
    service.db.execute.return_value.fetchall.return_value = [row]
    formatter = Mock(return_value=SearchResult(1, "projects", "CNN", "Images", "cnn", "projects", "cnn", 0.8, {}))
    return service._search_table("projects", "[1,0]", 5, 0.2, formatter, None)[0], row


def test_retrieved_document_carries_the_full_evidence_for_verification():
    result, row = retrieved_project()
    assert result.evidence_text() == document_from_record("projects", row)
    assert "PyTorch" in result.evidence_text()


def test_retrieval_never_overwrites_the_visitor_facing_content():
    """Excerpts are shown verbatim, so `content` must not become a field dump."""
    result, _ = retrieved_project()
    assert result.content == "Images"
    assert "description:" not in result.content


def test_age_is_computed_from_the_birth_date_and_never_shows_it():
    """The visitor asked "wie alt", not for a date of birth: only the derived
    number of years reaches the model, so it cannot repeat the exact date."""
    text = document_service.document_text(
        "contact_info", {"full_name": "Luca Manna", "birth_date": date(2002, 11, 7)},
        today=date(2026, 9, 12))
    assert "age: 23 Jahre alt" in text
    assert "2002" not in text and "birth_date" not in text


@pytest.mark.parametrize("today,expected", [
    (date(2026, 11, 6), 23),   # the day before
    (date(2026, 11, 7), 24),   # the birthday itself
    (date(2026, 11, 8), 24),
])
def test_the_age_turns_over_on_the_birthday(today, expected):
    assert document_service.age_in_years(date(2002, 11, 7), today=today) == expected


@pytest.mark.parametrize("value", [None, "", "not-a-date", 0])
def test_a_missing_or_unusable_birth_date_adds_no_age_claim(value):
    assert document_service.age_in_years(value) is None
    text = document_service.document_text("contact_info", {"full_name": "Luca Manna", "birth_date": value})
    assert "age:" not in text


def test_an_iso_string_from_a_raw_row_is_accepted():
    assert document_service.age_in_years("2002-11-07", today=date(2026, 9, 12)) == 23


def test_a_record_without_the_column_still_produces_a_document():
    """A backend deployed before the migration must not break on contact_info."""
    class Row:
        full_name = "Luca Manna"
        bio = "Data Science Student"
    text = document_service.document_from_record("contact_info", Row())
    assert "full_name: Luca Manna" in text
    assert "age:" not in text


def test_a_spoken_language_carries_its_level_as_evidence():
    text = document_text("languages", {"name": "Englisch", "level": "B2 (Cambridge English: First)",
                                        "description": "Englisch auf Niveau B2 des GER."})
    assert "name: Englisch" in text
    assert "level: B2 (Cambridge English: First)" in text
    assert "Niveau B2" in text


TODAY = date(2026, 12, 31)


def test_every_field_stays_on_one_line():
    """A line break inside a field would read as the start of the next one."""
    text = document_text("contact_info", {"full_name": "Test", "bio": "Erste Zeile.\nZweite  Zeile."})
    assert text.split("\n") == ["full_name: Test", "bio: Erste Zeile. Zweite Zeile."]


@pytest.mark.parametrize("language,ongoing,duration", [
    ("de", "läuft noch", "2 Jahre und 3 Monate"), ("en", "ongoing", "2 years and 3 months"),
])
def test_an_open_entry_says_so_and_how_long_it_has_lasted(language, ongoing, duration):
    """An empty end date is invisible to the model, and it must not subtract dates."""
    row = {"degree": "BSc", "start_date": date(2024, 9, 9), "end_date": None}
    lines = document_text("education", row, today=TODAY, language=language).split("\n")
    assert f"end_date: {ongoing}" in lines and f"duration: {duration}" in lines


@pytest.mark.parametrize("start,end,expected", [
    (date(2020, 8, 10), date(2024, 8, 9), "4 Jahre"),       # the last day counts
    (date(2025, 1, 1), date(2025, 12, 31), "1 Jahr"),
    (date(2025, 3, 1), date(2025, 3, 31), "1 Monat"),
    ("2025-03-01", "2026-04-30", "1 Jahr und 2 Monate"),
])
def test_the_duration_of_a_job_is_computed(start, end, expected):
    text = document_text("work_experiences", {"company": "Test", "start_date": start, "end_date": end}, today=TODAY)
    assert text.endswith(f"duration: {expected}")


def test_a_duration_shorter_than_a_month_or_without_a_start_is_left_out():
    short = {"company": "Test", "start_date": date(2025, 3, 1), "end_date": date(2025, 3, 5)}
    assert "duration" not in document_text("work_experiences", short, today=TODAY)
    unknown = document_text("work_experiences", {"company": "Test"}, today=TODAY)
    assert unknown == "company: Test"


@pytest.mark.parametrize("language,expired", [("de", "abgelaufen"), ("en", "expired")])
def test_an_expired_certificate_is_marked(language, expired):
    def line(day):
        return document_text("certificates", {"name": "ITIL", "expiration_date": day}, today=TODAY, language=language)
    assert line(date(2026, 3, 3)).endswith(f"expiration_date: 2026-03-03 ({expired})")
    assert line(date(2027, 3, 3)).endswith("expiration_date: 2027-03-03")


def test_the_english_age_is_english():
    row = {"full_name": "Test", "birth_date": date(2000, 1, 1)}
    assert "age: 26 years old" in document_text("contact_info", row, today=TODAY, language="en")


def passages(table, row, language="de"):
    document = document_text(table, row, today=TODAY, language=language)
    return document_passages(table, document, language)


def test_a_row_is_taken_apart_into_single_statements():
    found = passages("projects", {
        "name": "Paxi", "description": "Eine App für die Vorsorge, z.B. die 3. Säule. Sie entstand 2026 – in drei Tagen.",
        "technologies": ["Angular", "NestJS"], "your_role": "Frontend Engineer", "team_size": 5,
        "github_url": "https://github.com/example/paxi"})
    assert Passage("statement", "Eine App für die Vorsorge, z.B. die 3. Säule") in found
    assert Passage("statement", "in drei Tagen") in found
    assert Passage("statement", "Frontend Engineer") in found
    assert Passage("name", "Paxi") in found
    assert [p.text for p in found if p.kind == "technology"] == ["Angular", "NestJS"]
    assert not any(p.kind in ("alone", "state") for p in found)
    # A bare "5" is close to nothing, the label makes it a statement.
    assert Passage("figure", "team size: 5") in found and Passage("figure", "Projekt im Team, 5 Personen") in found
    assert Passage("address", "https://github.com/example/paxi") in found


@pytest.mark.parametrize("language,ongoing,alone", [
    ("de", "läuft noch", "Einzelarbeit, allein umgesetzt"), ("en", "ongoing", "solo work, built alone")])
def test_a_state_a_level_and_working_alone_are_statements_of_their_own_kind(language, ongoing, alone):
    """Bare, "Expert" and "läuft noch" are close to almost any sentence."""
    project = passages("projects", {"name": "CNN", "start_date": date(2026, 3, 1), "team_size": 1}, language)
    assert Passage("state", ongoing) in project and Passage("alone", alone) in project
    skill = passages("skills", {"name": "Python", "skill_level": "Expert"}, language)
    assert Passage("level", "skill level: Expert") in skill and Passage("level", "Expert") in skill
    assert not any(p.kind == "statement" for p in skill)


@pytest.mark.parametrize("table,language,end,expected", [
    ("work_experiences", "de", date(2024, 8, 9),
     {"arbeitet nicht mehr bei Novartis", "arbeitet seit 2024-08-09 nicht mehr bei Novartis"}),
    ("work_experiences", "en", date(2024, 8, 9),
     {"no longer works at Novartis", "has not worked at Novartis since 2024-08-09"}),
    ("work_experiences", "de", None, {"arbeitet noch bei Novartis"}),
    ("work_experiences", "en", None, {"still works at Novartis"}),
    ("education", "de", date(2024, 8, 9),
     {"Ausbildung bei Novartis abgeschlossen", "Ausbildung bei Novartis am 2024-08-09 abgeschlossen"}),
    ("education", "en", None, {"education at Novartis not finished yet"}),
])
def test_a_sentence_says_whether_a_job_or_an_education_is_over(table, language, end, expected):
    """"Supporter, Novartis, Basel, beendet" is too far from "arbeitet nicht mehr bei Novartis"."""
    place = {"work_experiences": "company", "education": "institution"}[table]
    found = passages(table, {place: "Novartis", "start_date": date(2020, 8, 10), "end_date": end}, language)
    assert expected == {p.text for p in found if p.kind == "state" and ("bei " in p.text or " at " in p.text)}


def test_an_expired_certificate_has_a_state():
    found = passages("certificates", {"name": "ITIL", "expiration_date": date(2026, 3, 3)})
    assert Passage("state", "expiration date: 2026-03-03 (abgelaufen)") in found


def test_a_job_title_is_a_statement_and_stands_with_its_employer():
    row = {"company": "Novartis", "position": "Supporter", "location": "Basel",
           "start_date": date(2020, 8, 10), "end_date": date(2024, 8, 9), "responsibilities": ["Ticketing", "Monitoring"]}
    found = passages("work_experiences", row)
    assert Passage("statement", "Supporter, Novartis, Basel") in found
    assert Passage("figure", "Supporter, Novartis, Basel, 4 Jahre") in found
    assert Passage("figure", "Supporter, Novartis, Basel, 2020-08-10 – 2024-08-09") in found
    assert Passage("statement", "Monitoring") in found
    ongoing = passages("work_experiences", {**row, "end_date": None}, "en")
    assert Passage("state", "Supporter, Novartis, Basel, ongoing") in ongoing
    assert Passage("figure", "Supporter, Novartis, Basel, 2020-08-10 – ongoing") in ongoing
