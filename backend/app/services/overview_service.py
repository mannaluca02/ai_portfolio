"""Facts about all rows together, for questions that no single row answers.

The search returns the closest rows. "Welche Skills hat Luca?" has more of them as
its answer than it returns, and none says how many there are. So the code counts
and lists them, one sentence per list. The model only chooses the sentences that
answer the question, see claim_rules.Listing.
"""
import logging
from collections.abc import Callable, Iterable, Mapping
from datetime import date
from functools import partial
from typing import Any

from sqlalchemy import text

from app.services.claim_rules import SPOKEN, Listing
from app.services.document_service import document_from_record, local_today
from app.services.retriever_service import SearchResult
from app.services.translation_service import Language, overlay_translations

logger = logging.getLogger(__name__)

TABLE = "overview"
PROGRAMMING_LANGUAGES = frozenset({
    "python", "java", "javascript", "typescript", "php", "c", "c++", "c#", "go", "rust", "kotlin", "swift", "ruby",
    "scala", "r", "matlab", "dart"})

# What the sentence of a list says before the names: (about one entry, about several).
WORDS: dict[str, dict[str, Any]] = {
    "de": {
        "titles": ("Skills im Überblick", "Projekte im Überblick", "Kurzprofil"),
        "skills": ("hat einen Skill", "hat {n} Skills in {categories} Kategorien"),
        "categories": ("hat Skills in einer Kategorie", "hat Skills in {n} Kategorien"),
        "programming": ("kennt eine Programmiersprache", "kennt {n} Programmiersprachen"),
        "category": ("hat einen Skill im Bereich {value}", "hat {n} Skills im Bereich {value}"),
        "skill_level": ("hat einen Skill auf dem Niveau {value}", "hat {n} Skills auf dem Niveau {value}"),
        "projects": ("hat an einem Projekt gearbeitet", "hat an {n} Projekten gearbeitet"),
        "Personal": ("hat an einem persönlichen Projekt gearbeitet", "hat an {n} persönlichen Projekten gearbeitet"),
        "Professional": ("hat an einem beruflichen Projekt gearbeitet", "hat an {n} beruflichen Projekten gearbeitet"),
        "Open Source": ("hat an einem Open-Source-Projekt gearbeitet", "hat an {n} Open-Source-Projekten gearbeitet"),
        "Client Work": ("hat an einem Kundenprojekt gearbeitet", "hat an {n} Kundenprojekten gearbeitet"),
        "Academic": ("hat an einem Studienprojekt gearbeitet", "hat an {n} Studienprojekten gearbeitet"),
        "Startup": ("hat an einem Startup-Projekt gearbeitet", "hat an {n} Startup-Projekten gearbeitet"),
        "Hackathon": ("hat an einem Hackathon-Projekt gearbeitet", "hat an {n} Hackathon-Projekten gearbeitet"),
        "ongoing": ("arbeitet an einem laufenden Projekt", "arbeitet an {n} laufenden Projekten"),
        "finished": ("hat ein Projekt abgeschlossen", "hat {n} Projekte abgeschlossen"),
        "alone": ("hat an einem Projekt allein gearbeitet", "hat an {n} Projekten allein gearbeitet"),
        "team": ("hat an einem Teamprojekt gearbeitet", "hat an {n} Teamprojekten gearbeitet"),
        "languages": ("spricht eine Sprache", "spricht {n} Sprachen"),
    },
    "en": {
        "titles": ("Skills at a glance", "Projects at a glance", "Short profile"),
        "skills": ("has one skill", "has {n} skills in {categories} categories"),
        "categories": ("has skills in one category", "has skills in {n} categories"),
        "programming": ("knows one programming language", "knows {n} programming languages"),
        "category": ("has one skill in the category {value}", "has {n} skills in the category {value}"),
        "skill_level": ("has one skill at level {value}", "has {n} skills at level {value}"),
        "projects": ("has worked on one project", "has worked on {n} projects"),
        "Personal": ("has worked on one personal project", "has worked on {n} personal projects"),
        "Professional": ("has worked on one professional project", "has worked on {n} professional projects"),
        "Open Source": ("has worked on one open source project", "has worked on {n} open source projects"),
        "Client Work": ("has worked on one client project", "has worked on {n} client projects"),
        "Academic": ("has worked on one academic project", "has worked on {n} academic projects"),
        "Startup": ("has worked on one startup project", "has worked on {n} startup projects"),
        "Hackathon": ("has worked on one hackathon project", "has worked on {n} hackathon projects"),
        "ongoing": ("is working on one ongoing project", "is working on {n} ongoing projects"),
        "finished": ("has finished one project", "has finished {n} projects"),
        "alone": ("has worked on one project alone", "has worked on {n} projects alone"),
        "team": ("has worked on one team project", "has worked on {n} team projects"),
        "languages": ("speaks one language", "speaks {n} languages"),
    },
}
PROJECT_TYPES = ("Personal", "Professional", "Open Source", "Client Work", "Academic", "Startup", "Hackathon")
LEVELS = ("Expert", "Intermediate", "Beginner")
# The rows of `languages` have no translation, and "speaks Deutsch" is no English.
LANGUAGE_NAMES = {"en": {german.capitalize(): english.capitalize() for english, german in SPOKEN.items()}}
# Columns and order per table: what comes first is what a sentence names first.
SELECTED: dict[str, tuple[tuple[str, ...], str]] = {
    "skills": (("name", "category", "skill_level"), "skill_level DESC, years_of_experience DESC NULLS LAST, id"),
    "projects": (("name", "project_type", "start_date", "end_date", "team_size"),
                 "featured DESC, display_order, start_date DESC NULLS LAST"),
    "contact_info": (("full_name", "title", "city", "country", "availability", "birth_date"), "id"),
    "education": (("institution", "degree", "location", "start_date", "end_date"), "start_date DESC"),
    "work_experiences": (("company", "position", "employment_type", "location", "start_date", "end_date"), "start_date DESC"),
    "languages": (("name", "level"), "id"),
}
# The profile holds what is true today. Everything else has a row of its own.
PROFILE_TABLES = ("contact_info", "education", "work_experiences", "languages")

_cache: dict[str, tuple[date, list[SearchResult]]] = {}


def overview_sources(db, language: Language = "de") -> list[SearchResult]:
    """Every list and the profile, or nothing if the database does not answer.

    Read once a day: ages and end dates change with it. Changed rows need a restart,
    like the vocabulary in query_service.
    """
    today = local_today()
    cached = _cache.get(language)
    if cached and cached[0] == today:
        return cached[1]
    skills, projects, profile = WORDS[language]["titles"]
    try:
        rows = {table: _rows(db, table, columns, order, language) for table, (columns, order) in SELECTED.items()}
        say = partial(_listing, rows["contact_info"][0]["full_name"].split()[0], language)
        names = LANGUAGE_NAMES.get(language, {})
        spoken = say("languages", (names.get(row["name"], row["name"]) for row in rows["languages"]))
        sources = [
            *(_source("skills-overview", "skills", skills, listing) for listing in _skill_lists(rows["skills"], say)),
            *(_source("projects-overview", "projects", projects, listing)
              for listing in _project_lists(rows["projects"], say, today)),
            *(_source("profile-overview", "about", profile, listing) for listing in spoken),
            _profile(profile, rows, today, language),
        ]
    except Exception:
        logger.exception("Overviews unavailable; the search results have to do")
        # Postgres refuses every further statement until then.
        db.rollback()
        return []
    _cache[language] = (today, sources)
    return sources


def _rows(db, table: str, columns: tuple[str, ...], order: str, language: Language) -> list[dict[str, Any]]:
    selected = db.execute(text(f"SELECT id, {', '.join(columns)} FROM {table} ORDER BY {order}")).mappings().all()
    translated = overlay_translations(db, table, [dict(row) for row in selected], language)
    # A translation also brings the fields that were not selected.
    return [{column: row[column] for column in columns} for row in translated]


def _listing(name: str, language: Language, kind: str, items: Iterable[str], **values) -> list[Listing]:
    """The sentence of one list. An empty list has none: it is no statement about anything."""
    items = tuple(items)
    lead = WORDS[language][kind][len(items) != 1].format(n=len(items), **values)
    return [Listing(f"{name} {lead}", items, language)] if items else []


def _skill_lists(rows: list[dict[str, Any]], say: Callable[..., list[Listing]]) -> list[Listing]:
    names = [row["name"] for row in rows]
    categories = list(dict.fromkeys(row["category"] for row in rows))
    lists = [*say("skills", names, categories=len(categories)), *say("categories", categories),
             *say("programming", (name for name in names if name.casefold() in PROGRAMMING_LANGUAGES))]
    for field, values in (("category", categories), ("skill_level", LEVELS)):
        for value in values:
            lists += say(field, (row["name"] for row in rows if row[field] == value), value=value)
    return lists


def _project_lists(rows: list[dict[str, Any]], say: Callable[..., list[Listing]], today: date) -> list[Listing]:
    def projects(kind: str, belongs) -> list[Listing]:
        return say(kind, (row["name"] for row in rows if belongs(row)))

    lists = projects("projects", lambda row: True)
    for kind in PROJECT_TYPES:
        lists += projects(kind, lambda row, kind=kind: row["project_type"] == kind)
    return [*lists,
            *projects("ongoing", lambda row: row["start_date"] and _is_current(row, today)),
            *projects("finished", lambda row: row["end_date"] and row["end_date"] < today),
            *projects("alone", lambda row: row["team_size"] == 1),
            *projects("team", lambda row: (row["team_size"] or 0) > 1)]


def _is_current(row: Mapping[str, Any], today: date) -> bool:
    """Has begun and is not over. A date in the future is only a plan."""
    start, end = row.get("start_date"), row.get("end_date")
    return (start is None or start <= today) and (end is None or end >= today)


def _profile(title: str, rows: Mapping[str, list[dict[str, Any]]], today: date, language: Language) -> SearchResult:
    """Ordinary rows, checked one by one like those the search finds."""
    source = _result("profile-overview", "about", title)
    source.parts = [(table, document_from_record(table, row, today=today, language=language))
                    for table in PROFILE_TABLES for row in rows[table] if _is_current(row, today)]
    source.document = "\n".join([title, *(document.replace("\n", ", ") for _, document in source.parts)])
    return source


def _source(slug: str, section: str, title: str, listing: Listing) -> SearchResult:
    source = _result(slug, section, title)
    source.document, source.listing = listing.text, listing
    return source


def _result(slug: str, section: str, title: str) -> SearchResult:
    """Similarity 0, because it was not found by it. Excerpts therefore never quote it."""
    return SearchResult(0, TABLE, title, "", slug, section, slug, 0.0, {})
