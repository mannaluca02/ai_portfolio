"""The models have to know every value the database may return.

SQLAlchemy raises for an unknown one, so a single skill in a new category would
take down the whole list of skills.
"""
import re
from pathlib import Path

from app.models.skill import skill_category_enum

SETUP = Path(__file__).resolve().parents[1] / "database" / "supabase-script.sql"


def test_the_skill_categories_are_those_of_the_database():
    created = re.search(r"CREATE TYPE skill_category AS ENUM \((.*?)\);", SETUP.read_text(), re.S)
    assert skill_category_enum.enums == re.findall(r"'([^']+)'", created[1])


def test_machine_learning_is_a_skill_category():
    assert "Machine Learning" in skill_category_enum.enums
