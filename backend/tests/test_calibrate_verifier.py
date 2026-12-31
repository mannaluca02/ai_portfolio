"""Offline: the calibration statements and the way they reach the verifier."""
import json
from types import SimpleNamespace
from unittest.mock import Mock

import pytest
from app.services.document_service import DOCUMENT_FIELDS
from app.services.retriever_service import RetrieverService
from scripts import calibrate_verifier

# Without its embedding model: only the row formatters are needed.
RETRIEVER = RetrieverService.__new__(RetrieverService)
CLAIMS = json.loads(calibrate_verifier.CLAIMS.read_text())["claims"]


def test_both_sides_are_large_enough_in_both_languages():
    for supported in (True, False):
        assert sum(claim["supported"] is supported for claim in CLAIMS) >= 30
    assert all(claim["table"] in DOCUMENT_FIELDS and claim["slug"] for claim in CLAIMS)
    for language in ("de", "en"):
        texts = [(claim["slug"], claim[language]) for claim in CLAIMS]
        assert all(text.strip() for _, text in texts) and len(set(texts)) == len(texts)


@pytest.mark.parametrize("language,description", [("de", "Einsatz im Backend."), ("en", "Used in the backend.")])
def test_a_statement_is_compared_with_the_row_in_its_language(language, description):
    row = {"id": 1, "name": "Python", "description": "Einsatz im Backend.", "skill_level": "Expert", "category": None,
           "years_of_experience": 6, "slug": "skill-python", "section": "skills", "anchor": "python",
           "embedding": None, "similarity": 1.0}
    db, verifier = Mock(), Mock()
    db.execute.return_value.mappings.return_value.all.side_effect = [
        [row], [{"source_id": 1, "field": "description", "value": "Used in the backend."}]]
    verifier.verify_statements.return_value = SimpleNamespace(details=[{"similarity": 0.7, "reason": ""}])
    claim = {"table": "skills", "slug": "skill-python", "supported": True, "de": "Luca kennt Python.", "en": "Luca knows Python."}

    assert calibrate_verifier.score(db, RETRIEVER, verifier, [claim], language) == [(True, 0.7, "", claim[language])]
    (statements, sources), options = verifier.verify_statements.call_args
    assert statements[0].text == claim[language]
    assert f"description: {description}" in sources[0].evidence_text()
    assert options == {"threshold": 0.0, "language": language}


def test_a_missing_row_is_skipped_and_reported(capsys):
    db = Mock()
    db.execute.return_value.mappings.return_value.all.return_value = []
    claim = {"table": "skills", "slug": "gone", "supported": True, "de": "X", "en": "X"}
    assert calibrate_verifier.score(db, RETRIEVER, Mock(), [claim], "de") == []
    assert "skills/gone" in capsys.readouterr().err
