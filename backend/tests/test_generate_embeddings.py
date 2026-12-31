"""The script that writes the embeddings, without a database and without a model."""
import logging
from types import SimpleNamespace
from unittest.mock import Mock

import numpy as np
import pytest

from app.services.document_service import DOCUMENT_FIELDS
from scripts import generate_embeddings as script

OLD, NEW = [0.0, 0.0], [1.0, 0.5]


class Session:
    """Answers query(model).all() and remembers how the transaction ended."""

    def __init__(self, tables):
        self.tables, self.ended = tables, []
        self.commit, self.rollback, self.close = (
            lambda how=how: self.ended.append(how) for how in ("commit", "rollback", "close"))

    def query(self, model):
        return SimpleNamespace(all=lambda: self.tables.get(model.__tablename__, []))


@pytest.fixture
def rows():
    return {
        "skills": [SimpleNamespace(slug="skill-python", name="Python", embedding=OLD),
                   SimpleNamespace(slug="skill-pytorch", name="PyTorch", embedding=None)],
        "contact_info": [SimpleNamespace(slug="contact", full_name="Ada Muster", phone="+41 79 000 00 00", embedding=OLD)],
    }


@pytest.fixture
def db(monkeypatch, rows):
    session = Session(rows)
    monkeypatch.setattr(script, "get_db_session", lambda: session)
    return session


@pytest.fixture
def model(monkeypatch):
    service = Mock()
    service.generate_embedding.return_value = np.array(NEW)
    load = Mock(return_value=service)
    monkeypatch.setattr(script, "get_embedding_service", load)
    return load


def embeddings(rows):
    return {row.slug: row.embedding for table in rows.values() for row in table}


def test_every_table_with_evidence_is_covered():
    assert set(script.MODELS) == set(DOCUMENT_FIELDS)
    assert all(model.__tablename__ == table for table, model in script.MODELS.items())


def test_without_arguments_every_row_is_embedded(db, model, rows):
    assert script.main([]) == 0
    assert set(map(tuple, embeddings(rows).values())) == {tuple(NEW)}
    assert db.ended == ["commit", "close"]


def test_the_text_is_the_evidence_of_the_row(db, model):
    assert script.main(["--slug", "contact"]) == 0
    model.return_value.generate_embedding.assert_called_once_with("full_name: Ada Muster")


@pytest.mark.parametrize("arguments", [
    ["--slug", "skill-pytorch", "contact"],
    ["--slug", "skill-pytorch", "--slug", "contact"],
])
def test_only_the_named_rows_change(db, model, rows, arguments):
    assert script.main(arguments) == 0
    assert embeddings(rows) == {"skill-python": OLD, "skill-pytorch": NEW, "contact": NEW}


def test_a_typing_error_changes_nothing(db, model, rows, caplog):
    before = embeddings(rows)
    assert script.main(["--slug", "contact", "skill-pytroch"]) == 1
    assert "skill-pytroch" in caplog.text and "contact" not in caplog.text
    assert embeddings(rows) == before and "commit" not in db.ended
    model.assert_not_called()


@pytest.mark.parametrize("arguments,listed", [
    (["--dry-run"], ["skills/skill-python", "skills/skill-pytorch", "contact_info/contact"]),
    (["--dry-run", "--slug", "contact"], ["contact_info/contact"]),
])
def test_a_dry_run_only_lists_the_rows(db, model, rows, caplog, monkeypatch, arguments, listed):
    caplog.set_level(logging.INFO)
    # On by default (DEBUG). Hundreds of lines of SQL would bury the list.
    monkeypatch.setattr(script.engine, "echo", True)
    before = embeddings(rows)
    assert script.main(arguments) == 0
    assert [word for word in caplog.text.split() if "/" in word] == listed
    assert not script.engine.echo
    assert embeddings(rows) == before and "commit" not in db.ended
    model.assert_not_called()


def test_a_failure_leaves_no_half_of_the_rows_behind(db, model):
    model.return_value.generate_embedding.side_effect = [np.array(NEW), RuntimeError("out of memory"), np.array(NEW)]
    assert script.main([]) == 1
    assert db.ended == ["rollback", "close"]
