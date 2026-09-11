"""Run ingestion on a batch of faculty members."""
import asyncio
import argparse
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")

from nexus.db.connection import get_session
from nexus.db.models import Researcher, Paper, ResearcherPaper
from nexus.ingestion.pipeline import run_ingestion


async def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--limit", type=int, default=20, help="Number of faculty to ingest")
    args = parser.parse_args()

    session = get_session()
    try:
        await run_ingestion(session, limit=args.limit)

        researchers = session.query(Researcher).count()
        papers = session.query(Paper).count()
        links = session.query(ResearcherPaper).count()
        print(f"\nDB totals: {researchers} researchers, {papers} papers, {links} links")

        for r in session.query(Researcher).all():
            pc = session.query(ResearcherPaper).filter_by(researcher_id=r.id).count()
            print(f"  {r.name:30s} S2={str(r.semantic_scholar_id):>12s}  papers={pc:>4d}")
    finally:
        session.close()


if __name__ == "__main__":
    asyncio.run(main())
