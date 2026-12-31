"""Canonical, allowlisted portfolio evidence for embeddings and answers."""
import re
from collections.abc import Mapping, Sequence
from datetime import date, datetime, timedelta
from enum import Enum
from typing import Any, NamedTuple

from app.services.sentence_service import split_sentences

# These are public evidence fields, not an invitation to serialize entire rows.
# Keep private fields and vector/version columns out even if schemas expand.
DOCUMENT_FIELDS = {
    "work_experiences": ("company", "position", "location", "employment_type", "start_date", "end_date",
                         "description", "responsibilities", "technologies"),
    "projects": ("name", "description", "project_type", "start_date", "end_date", "technologies",
                 "your_role", "team_size", "client_company", "project_url", "github_url", "demo_url"),
    "skills": ("name", "skill_level", "category", "years_of_experience", "description"),
    "certificates": ("name", "issuing_organization", "issue_date", "expiration_date", "description"),
    "education": ("institution", "degree", "degree_type", "field_of_study", "location", "start_date",
                  "end_date", "grade", "description", "achievements"),
    "hobbies": ("name", "description", "since_year"),
    "languages": ("name", "level", "description"),
    "contact_info": ("full_name", "title", "bio", "city", "country", "email", "availability"),
    "social_links": ("platform", "url", "username"),
}

# Read to derive a value, never emitted verbatim. The age is a public fact the
# chatbot is asked for; the exact date of birth is personal data the model has
# no reason to repeat, so it is kept out of the evidence text entirely.
DERIVED_FIELDS = {"contact_info": ("birth_date",)}

TITLE_FIELDS = {"work_experiences": "position", "education": "degree",
                "contact_info": "full_name", "social_links": "platform"}

# Without an end date the site shows these as ongoing. The model knows neither that
# nor today's date, so the text has to say whether an entry is over.
OPEN_ENDED_TABLES = frozenset({"work_experiences", "education", "projects"})
WORDING = {
    "de": {"ongoing": "läuft noch", "ended": "beendet", "expired": "abgelaufen", "age": "{} Jahre alt",
           "alone": "Einzelarbeit, allein umgesetzt", "team": "Projekt im Team, {} Personen", "and": " und ",
           "year": ("Jahr", "Jahre"), "month": ("Monat", "Monate"),
           "work_experiences": {
               "over": ("arbeitet nicht mehr bei {place}", "arbeitet seit {end} nicht mehr bei {place}"),
               "ongoing": ("arbeitet noch bei {place}",)},
           "education": {
               "over": ("Ausbildung bei {place} abgeschlossen", "Ausbildung bei {place} am {end} abgeschlossen"),
               "ongoing": ("Ausbildung bei {place} noch nicht abgeschlossen",)}},
    "en": {"ongoing": "ongoing", "ended": "ended", "expired": "expired", "age": "{} years old",
           "alone": "solo work, built alone", "team": "team project, {} people", "and": " and ",
           "year": ("year", "years"), "month": ("month", "months"),
           "work_experiences": {
               "over": ("no longer works at {place}", "has not worked at {place} since {end}"),
               "ongoing": ("still works at {place}",)},
           "education": {
               "over": ("education at {place} completed", "education at {place} completed on {end}"),
               "ongoing": ("education at {place} not finished yet",)}},
}

# How document_passages reads the fields. Every other field is one statement.
PROSE_FIELDS = frozenset({"description", "bio"})
ITEM_FIELDS = frozenset({"responsibilities", "achievements"})
ADDRESS_FIELDS = frozenset({"email", "url", "username", "project_url", "github_url", "demo_url"})
FIGURE_FIELDS = frozenset({"start_date", "end_date", "duration", "issue_date", "expiration_date", "grade",
                           "age", "team_size", "years_of_experience", "since_year"})
# Their title only names something. A degree or a job title is a statement.
NAMED_TABLES = frozenset({"projects", "skills"})
CLAUSE_BREAK = re.compile(r"\s+[–—-]\s+|;\s+")


def _value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, Enum):
        return _value(value.value)
    if isinstance(value, (date, datetime)):
        return value.isoformat()
    if isinstance(value, (list, tuple)):
        return "; ".join(part for item in value if (part := _value(item)))
    # One line per field, so that a document can be taken apart again.
    return " ".join(str(value).split())


def redact_phones(text: str, numbers: Sequence[str]) -> str:
    """Remove known numbers even if punctuation/spacing differs in free text.

    A corpus loader should supply all denied numbers, not just the current row's.
    Do not guess phone numbers from arbitrary numeric facts such as dates/grades.
    """
    for number in numbers:
        digits = re.sub(r"\D", "", str(number))
        if len(digits) >= 7:
            pattern = r"(?<!\d)\+?" + r"[\s()./-]*".join(digits) + r"(?!\d)"
            text = re.sub(pattern, "[entfernt]", text)
    return text


def _as_date(value: Any) -> date | None:
    """Accept a date column, a datetime, or an ISO string from a mapping."""
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    try:
        return date.fromisoformat(str(value).strip()[:10])
    except (TypeError, ValueError):
        return None


def local_today() -> date:
    """Local date on purpose: the age a Swiss visitor expects, not a UTC one."""
    return datetime.now().astimezone().date()


def age_in_years(birth_date: Any, *, today: date | None = None) -> int | None:
    """Completed years, or None when the date is missing or not yet reached."""
    birth = _as_date(birth_date)
    if birth is None:
        return None
    today = today or local_today()
    years = today.year - birth.year - ((today.month, today.day) < (birth.month, birth.day))
    return years if years >= 0 else None


def _duration(start: date, end: date, language: str) -> str:
    """Completed years and months, both days included: "4 Jahre"."""
    after = end + timedelta(days=1)
    months = (after.year - start.year) * 12 + after.month - start.month - (after.day < start.day)
    words = WORDING[language]
    parts = [f"{count} {words[unit][count != 1]}"
             for unit, count in zip(("year", "month"), divmod(max(months, 0), 12)) if count]
    return words["and"].join(parts)


def _computed(table: str, row: Mapping[str, Any], today: date, language: str) -> dict[str, str]:
    """What follows from the dates of a row.

    Computed on every request, never stored: an age written into the database is
    silently wrong from the next birthday onwards, and a language model cannot be
    trusted to subtract one date from another.
    """
    words = WORDING[language]
    facts = {}
    start, end = _as_date(row.get("start_date")), _as_date(row.get("end_date"))
    if start and table in OPEN_ENDED_TABLES:
        if not end:
            facts["end_date"] = words["ongoing"]
        elif end < today:
            facts["end_date"] = f"{end.isoformat()} ({words['ended']})"
        if table != "projects":
            facts["duration"] = _duration(start, end or today, language)
    expires = _as_date(row.get("expiration_date"))
    if expires and expires < today:
        facts["expiration_date"] = f"{expires.isoformat()} ({words['expired']})"
    age = age_in_years(row.get("birth_date"), today=today) if table == "contact_info" else None
    if age is not None:
        facts["age"] = words["age"].format(age)
    return facts


def document_text(table: str, row: Mapping[str, Any], *, phone_numbers: Sequence[str] = (),
                  today: date | None = None, language: str = "de") -> str:
    """One "field: value" line per field. `language` is that of the computed words."""
    if table not in DOCUMENT_FIELDS:
        raise ValueError(f"Unsupported portfolio table: {table}")
    values = {field: _value(row.get(field)) for field in DOCUMENT_FIELDS[table]}
    values.update(_computed(table, row, today or local_today(), language))
    denied = [*phone_numbers]
    if row.get("phone"):
        denied.append(str(row["phone"]))
    return redact_phones("\n".join(f"{field}: {value}" for field, value in values.items() if value), denied)


def document_from_record(table: str, record: Any, *, phone_numbers: Sequence[str] = (),
                         today: date | None = None, language: str = "de") -> str:
    """Accept ORM/SQL rows or mappings without serializing internal attributes."""
    if table not in DOCUMENT_FIELDS:
        raise ValueError(f"Unsupported portfolio table: {table}")
    if isinstance(record, Mapping):
        row = record
    else:
        fields = (*DOCUMENT_FIELDS[table], *DERIVED_FIELDS.get(table, ()), "phone")
        row = {field: getattr(record, field, None) for field in fields}
    return document_text(table, row, phone_numbers=phone_numbers, today=today, language=language)


class Passage(NamedTuple):
    """One statement of a row. The kind says for which claims it is evidence:

    statement   for any claim
    name        only for a claim that says nothing beyond the name
    technology  only for a claim that names it
    figure      a labelled number or date, only for a claim with a figure
    address     only for a claim with an address
    level       only for a claim about a skill level
    state       "läuft noch", only for a claim about whether something is over
    alone       only for a claim that somebody worked alone

    Short texts such as "Expert" or "läuft noch" are close to almost any sentence.
    """
    kind: str
    text: str


def document_fields(document: str) -> dict[str, str]:
    """The fields of a text written by document_text."""
    return dict(line.partition(": ")[::2] for line in document.split("\n"))


def entry_state(fields: Mapping[str, str]) -> str:
    """"over", "ongoing" or "" if the row does not say, from the fields of a document."""
    end = fields.get("end_date", "")
    if end.endswith(")") or fields.get("expiration_date", "").endswith(")"):
        return "over"
    return "ongoing" if end and not end[0].isdigit() else ""


def document_passages(table: str, document: str, language: str = "de") -> list[Passage]:
    """The single statements of a row.

    A claim is one short sentence. Compared with a whole row it looked unrelated
    even when one line of the row said exactly the same.
    """
    fields = document_fields(document)
    title_field = TITLE_FIELDS.get(table, "name")
    state = entry_state(fields)
    passages = []
    for field, value in fields.items():
        if field in PROSE_FIELDS:
            for sentence in split_sentences(value, language):
                passages += [Passage("statement", part) for part in (sentence, *CLAUSE_BREAK.split(sentence))]
        elif field in ITEM_FIELDS:
            passages += [Passage("statement", item) for item in value.split("; ")]
        elif field == "technologies":
            passages += [Passage("technology", item) for item in value.split("; ")]
        elif field in ADDRESS_FIELDS:
            passages.append(Passage("address", value))
        elif field in FIGURE_FIELDS:
            labelled = f"{field.replace('_', ' ')}: {value}"
            if value[:1].isdigit():
                passages.append(Passage("figure", labelled))
            if field == "team_size":
                passages.append(Passage("alone", WORDING[language]["alone"]) if value == "1"
                                else Passage("figure", WORDING[language]["team"].format(value)))
            if field in ("end_date", "expiration_date") and state:
                passages.append(Passage("state", labelled if state == "over" else value))
        elif field == "skill_level":
            passages += [Passage("level", value), Passage("level", f"skill level: {value}")]
        elif field == title_field and table in NAMED_TABLES:
            passages.append(Passage("name", value))
        else:
            passages.append(Passage("statement", value))
    organisation = fields.get("company") or fields.get("institution")
    if organisation:
        # "Supporter" alone answers neither where nor for how long.
        words = WORDING[language]
        headline = ", ".join(part for part in (fields.get(title_field), organisation, fields.get("location")) if part)
        end = fields.get("end_date", "")
        end = end.partition(" ")[0] if state == "over" else end
        passages.append(Passage("statement", headline))
        if state:
            passages.append(Passage("state", f"{headline}, {words['ended' if state == 'over' else 'ongoing']}"))
            # Behind a title and an address, "beendet" is too far from "arbeitet nicht mehr dort".
            passages += [Passage("state", sentence.format(place=organisation, end=end))
                         for sentence in words[table][state]]
        if fields.get("duration"):
            passages.append(Passage("figure", f"{headline}, {fields['duration']}"))
        if state and fields.get("start_date"):
            passages.append(Passage("figure", f"{headline}, {fields['start_date']} – {end}"))
    bare = [Passage(kind, text.strip(" .")) for kind, text in passages]
    return [passage for passage in dict.fromkeys(bare) if len(passage.text) > 1]
