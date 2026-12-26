"""Quick smoke test: run the ingestion pipeline on a small subset of faculty."""

import asyncio
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")

from nexus.db.connection import get_session
from nexus.db.models import Researcher, Paper, ResearcherPaper
from nexus.ingestion.pipeline import run_ingestion

LIMIT = 5


async def main():
    session = get_session()
    result = await run_ingestion(session, limit=LIMIT)

    researchers = session.query(Researcher).all()
    total_papers = session.query(Paper).count()
    print(f"\n{'='*60}")
    print(f"DB state: {len(researchers)} researchers, {total_papers} papers")
    for r in researchers:
        paper_count = session.query(ResearcherPaper).filter_by(researcher_id=r.id).count()
        s2 = r.semantic_scholar_id or "stub"
        print(f"  {r.name} (S2: {s2}): {paper_count} papers")

    print(f"\nScrapeResult: enriched={len(result.enriched)} stubs={len(result.stubs)} "
          f"failed={len(result.failed)} skipped={len(result.skipped)}")
    session.close()


if __name__ == "__main__":
    asyncio.run(main())
