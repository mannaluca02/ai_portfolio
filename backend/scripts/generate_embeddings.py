"""
Generate the embeddings that the search finds the portfolio rows by.

    python scripts/generate_embeddings.py                                 every row
    python scripts/generate_embeddings.py --slug contact skill-python     only these rows
    python scripts/generate_embeddings.py --dry-run [--slug ...]          list them, change nothing

A changed row needs a new embedding. Name the rows you changed: the others keep
their updated_at. Either all embeddings are written or none.
"""
import argparse
import logging
import os
import sys
from collections.abc import Sequence

# Add parent directory to path
sys.path.insert(0, os.path.abspath(os.path.join(os.path.dirname(__file__), '..')))

from app.database import engine, get_db_session
from app.models import (
    Certificate,
    ContactInfo,
    Education,
    Hobby,
    Language,
    Project,
    Skill,
    SocialLink,
    WorkExperience,
)
from app.services.document_service import document_from_record
from app.services.embedding_service import get_embedding_service

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

MODELS = {model.__tablename__: model for model in (
    WorkExperience, Project, Skill, Certificate, Education, Hobby, Language, ContactInfo, SocialLink)}


def generate_embeddings(slugs: Sequence[str] = (), dry_run: bool = False) -> bool:
    """Embed the rows with these slugs, or every row if none is named."""
    db = get_db_session()
    try:
        rows = [(table, row) for table, model in MODELS.items() for row in db.query(model).all()
                if not slugs or row.slug in slugs]
        unknown = sorted(set(slugs) - {row.slug for _, row in rows})
        if unknown:
            logger.error(f"❌ No row has the slug {', '.join(unknown)}. Nothing was changed.")
            return False
        if dry_run:
            for table, row in rows:
                logger.info(f"{table}/{row.slug}")
            logger.info(f"Dry run: {len(rows)} rows would get a new embedding, nothing was changed.")
            return True

        embedding_service = get_embedding_service()
        for table, row in rows:
            row.embedding = embedding_service.generate_embedding(document_from_record(table, row)).tolist()
            logger.info(f"{table}/{row.slug}")
        db.commit()
        logger.info(f"✅ {len(rows)} embeddings written")
        return True

    except Exception:
        logger.exception("Failed to generate embeddings, nothing was changed")
        db.rollback()
        return False

    finally:
        db.close()


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--slug", nargs="+", action="extend", default=[], help="only the rows with these slugs")
    parser.add_argument("--dry-run", action="store_true", help="list the rows, change nothing")
    args = parser.parse_args(argv)
    engine.echo = False  # With DEBUG the SQL would bury the list of rows.
    return 0 if generate_embeddings(args.slug, args.dry_run) else 1


if __name__ == "__main__":
    sys.exit(main())
