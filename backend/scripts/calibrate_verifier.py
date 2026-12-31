"""Measure the verification threshold against the live corpus.

Read-only. Prints how many supported and unsupported statements each threshold
accepts, so the thresholds in app/config.py are measurements rather than
guesses. Every statement is pinned to the row it cites: retrieval quality is a
separate question and must not silently change the calibration.

    python backend/scripts/calibrate_verifier.py --language en
"""
import argparse
import json
import logging
import os
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), "..")))

from app.services.document_service import document_from_record
from app.services.generator_service import Statement
from app.services.query_service import corpus_entities, corpus_vocabulary, subject_names
from app.services.retriever_service import RetrieverService
from app.services.translation_service import overlay_translations
from app.services.verifier_service import get_verifier_service
from sqlalchemy import text

CLAIMS = Path(__file__).resolve().parents[1] / "tests" / "data" / "verifier_claims.json"
THRESHOLDS = (0.40, 0.45, 0.50, 0.55, 0.60, 0.65)


def load_source(db, retriever, table, slug, language):
    """The row as the chatbot would hand it to the verifier, or None."""
    rows = db.execute(text(f"SELECT *, 1.0 AS similarity FROM {table} WHERE slug = :slug"),
                      {"slug": slug}).mappings().all()
    if not rows:
        return None
    row = SimpleNamespace(**overlay_translations(db, table, [dict(rows[0])], language)[0])
    source = retriever._formatters()[table](row, table)
    source.document = document_from_record(table, row, language=language)
    return source


def score(db, retriever, verifier, claims, language):
    """(supported, similarity, reason, text) of every statement whose row exists.

    A statement that a rule rejects scores zero.
    """
    scored = []
    for claim in claims:
        source = load_source(db, retriever, claim["table"], claim["slug"], language)
        if source is None:
            print(f"SKIP missing row {claim['table']}/{claim['slug']}", file=sys.stderr)
            continue
        detail = verifier.verify_statements([Statement(text=claim[language], sources=[1])], [source],
                                            threshold=0.0, language=language).details[0]
        scored.append((claim["supported"], detail["similarity"], detail["reason"], claim[language]))
    return scored


def main() -> int:
    from app.database import get_db_session

    parser = argparse.ArgumentParser()
    parser.add_argument("--language", choices=["de", "en"], default="de")
    args = parser.parse_args()
    logging.disable(logging.INFO)
    claims = json.loads(CLAIMS.read_text())["claims"]
    db = get_db_session()
    try:
        corpus_vocabulary(db)
        corpus_entities(db)
        subject_names(db)
        scored = score(db, RetrieverService(db), get_verifier_service(), claims, args.language)
    finally:
        db.close()

    for supported, similarity, reason, claim in sorted(scored, key=lambda row: -row[1]):
        print(f"{'SUPPORTED  ' if supported else 'UNSUPPORTED'} {similarity:6.3f}  {claim}{f'  ({reason})' if reason else ''}")
    print()
    for threshold in THRESHOLDS:
        accepted = {side: [similarity >= threshold for supported, similarity, *_ in scored if supported is side]
                    for side in (True, False)}
        print(f"threshold {threshold:.2f}: accepts {sum(accepted[True])}/{len(accepted[True])} supported, "
              f"{sum(accepted[False])}/{len(accepted[False])} unsupported")
    return 0


if __name__ == "__main__":
    sys.exit(main())
