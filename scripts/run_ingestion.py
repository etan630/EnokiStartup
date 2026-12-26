"""Run the full Phase 1 ingestion pipeline.

Usage:
    python scripts/run_ingestion.py                        # full pipeline (public schema)
    python scripts/run_ingestion.py --tenant gt            # full pipeline into tenant_gt
    python scripts/run_ingestion.py --tenant gt --scrape   # scrape only into tenant_gt
    python scripts/run_ingestion.py --summarize            # LLM summarization only
    python scripts/run_ingestion.py --embed                # embedding generation only
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexus.config import LOG_LEVEL
from nexus.db.connection import get_session, get_tenant_session, SessionLocal
from nexus.db.models import Tenant
from nexus.ingestion.pipeline import run_ingestion
from nexus.ingestion.summarizer import summarize_papers, summarize_researchers
from nexus.ingestion.embedder import embed_papers, embed_researchers
from nexus.search.indexing import update_fts_vectors

logging.basicConfig(
    level=getattr(logging, LOG_LEVEL, logging.INFO),
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _resolve_session(tenant_slug: str | None):
    """Return a session scoped to the given tenant, or the default public session."""
    if not tenant_slug:
        return get_session()

    lookup = SessionLocal()
    try:
        tenant = lookup.query(Tenant).filter(Tenant.slug == tenant_slug).first()
        if not tenant:
            logger.error("Tenant '%s' not found. Run setup_tenant.py first.", tenant_slug)
            sys.exit(1)
        schema = tenant.schema_name
    finally:
        lookup.close()

    logger.info("Using tenant schema: %s", schema)
    return get_tenant_session(schema)


async def main(args: argparse.Namespace):
    session = _resolve_session(args.tenant)
    try:
        if args.scrape or args.all:
            logger.info("=== Stage 1: Scraping & Ingestion ===")
            await run_ingestion(session)
            slug_arg = f" --tenant {args.tenant}" if args.tenant else ""
            logger.info(
                "Run validate to check for gaps:\n"
                "  ./deploy/run-remote.sh validate%s",
                slug_arg,
            )

        if args.summarize or args.all:
            logger.info("=== Stage 2: LLM Summarization ===")
            summarize_papers(session, batch_size=200)
            summarize_researchers(session, batch_size=50)

        if args.embed or args.all:
            logger.info("=== Stage 3: Embedding Generation ===")
            embed_papers(session, batch_size=200)
            embed_researchers(session, batch_size=50)
            logger.info("=== Stage 3b: FTS Vector Update ===")
            update_fts_vectors(session)

        logger.info("=== Pipeline complete ===")
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Nexus ingestion pipeline")
    parser.add_argument("--tenant", type=str, default=None,
                        help="Tenant slug to ingest into (e.g. gt, mit). Omit for public schema.")
    parser.add_argument("--scrape", action="store_true", help="Run scraping & DB storage")
    parser.add_argument("--summarize", action="store_true", help="Run LLM summarization")
    parser.add_argument("--embed", action="store_true", help="Run embedding generation")
    parsed = parser.parse_args()

    # If no stage flags given, run everything
    parsed.all = not (parsed.scrape or parsed.summarize or parsed.embed)

    asyncio.run(main(parsed))
