"""Backfill photo_url, email, and homepage_url for existing researchers from GT profile pages.

Usage:
    python scripts/fetch_photos.py              # update all researchers missing a photo
    python scripts/fetch_photos.py --all        # re-fetch even if photo already set
    python scripts/fetch_photos.py --dry-run    # print what would be updated, no DB writes
"""

from __future__ import annotations

import argparse
import asyncio
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import httpx
from tqdm import tqdm

from nexus.db.connection import get_session
from nexus.db.models import Researcher
from nexus.scrapers.coc_directory import (
    scrape_coc_directory,
    fetch_profile_details,
)

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s %(levelname)-8s %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


async def main(force: bool, dry_run: bool):
    session = get_session()
    try:
        # Step 1: scrape directory to build name → profile_url map
        logger.info("Scraping CoC directory for profile URLs...")
        entries = await scrape_coc_directory(include_non_research=True)
        profile_url_by_name = {
            e.name.lower(): e.profile_url
            for e in entries
            if e.profile_url
        }
        logger.info("Found %d profile URLs", len(profile_url_by_name))

        # Step 2: load researchers from DB
        query = session.query(Researcher)
        if not force:
            query = query.filter(Researcher.photo_url.is_(None))
        researchers = query.all()
        logger.info("%d researchers to process", len(researchers))

        updated = 0
        async with httpx.AsyncClient(timeout=15) as client:
            for researcher in tqdm(researchers, desc="Fetching profiles"):
                profile_url = profile_url_by_name.get(researcher.name.lower())
                if not profile_url:
                    # Try last-name-first-name permutations
                    parts = researcher.name.lower().split()
                    for i in range(1, len(parts)):
                        alt = " ".join(parts[i:] + parts[:i])
                        if alt in profile_url_by_name:
                            profile_url = profile_url_by_name[alt]
                            break

                if not profile_url:
                    logger.debug("No profile URL found for '%s', skipping", researcher.name)
                    continue

                details = await fetch_profile_details(profile_url, client)

                changed = False
                if details.photo_url and (force or not researcher.photo_url):
                    if not dry_run:
                        researcher.photo_url = details.photo_url
                    changed = True
                if details.title and (force or not researcher.title):
                    if not dry_run:
                        researcher.title = details.title
                    changed = True
                if details.email and not researcher.email:
                    if not dry_run:
                        researcher.email = details.email
                    changed = True
                if details.homepage_url and not researcher.homepage_url:
                    if not dry_run:
                        researcher.homepage_url = details.homepage_url
                    changed = True

                if changed:
                    updated += 1
                    logger.debug(
                        "%s -> photo=%s email=%s homepage=%s",
                        researcher.name, details.photo_url, details.email, details.homepage_url,
                    )
                    if not dry_run:
                        session.commit()

                await asyncio.sleep(0.1)  # gentle rate limit

        logger.info(
            "%s %d researchers",
            "Would update" if dry_run else "Updated",
            updated,
        )
    finally:
        session.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Backfill GT profile photos, emails, and homepages")
    parser.add_argument("--all", action="store_true", dest="force", help="Re-fetch even if photo already set")
    parser.add_argument("--dry-run", action="store_true", help="Print what would change without writing to DB")
    args = parser.parse_args()
    asyncio.run(main(force=args.force, dry_run=args.dry_run))
