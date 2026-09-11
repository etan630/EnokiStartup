"""Ingestion pipeline: scrape sources, deduplicate, and store in the database."""

from __future__ import annotations

import asyncio
import logging
from dataclasses import dataclass, field
from datetime import datetime

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential
from sqlalchemy.orm import Session
from tqdm import tqdm

from nexus.db.models import Researcher, Paper, ResearcherPaper, Department
from nexus.scrapers.coc_directory import FacultyEntry, scrape_coc_directory, fetch_profile_details
from nexus.scrapers import semantic_scholar as s2
from nexus.scrapers import dblp

logger = logging.getLogger(__name__)

S2_RATE_LIMIT_DELAY = 1.0


@dataclass
class ScrapeResult:
    enriched: list[str] = field(default_factory=list)   # successfully resolved S2 + papers
    stubs: list[str] = field(default_factory=list)       # no S2 match found
    failed: list[str] = field(default_factory=list)      # exception during enrichment
    skipped: list[str] = field(default_factory=list)     # already in DB from prior run

    def print_summary(self, total_directory: int) -> None:
        lines = [
            "\n=== Scrape complete ===",
            f"  Processed from directory : {total_directory}",
            f"  \u2713 Enriched (S2 + papers)  : {len(self.enriched)}",
        ]
        if self.skipped:
            lines.append(f"  \u21a9 Skipped (already in DB) : {len(self.skipped)}")
        if self.stubs:
            lines.append(f"  \u26a0 Stubs (no S2 match)     : {len(self.stubs)}")
            for name in self.stubs:
                lines.append(f"      - {name}")
        if self.failed:
            lines.append(f"  \u2717 Errors (enrichment fail) : {len(self.failed)}")
            for name in self.failed:
                lines.append(f"      - {name}")
        logger.info("\n".join(lines))


def _get_or_create_paper(session: Session, s2paper: s2.S2Paper) -> Paper:
    """Find an existing paper by Semantic Scholar ID, or create a new one."""
    if s2paper.paper_id:
        existing = (
            session.query(Paper)
            .filter(Paper.semantic_scholar_id == s2paper.paper_id)
            .first()
        )
        if existing:
            return existing

    paper = Paper(
        title=s2paper.title,
        abstract=s2paper.abstract,
        year=s2paper.year,
        venue=s2paper.venue,
        citation_count=s2paper.citation_count,
        semantic_scholar_id=s2paper.paper_id,
        arxiv_id=s2paper.arxiv_id,
        doi=s2paper.doi,
        dblp_key=s2paper.dblp_key,
        source_urls={
            "semantic_scholar": s2paper.semantic_scholar_url or "",
        },
        source="semantic_scholar",
        ingested_at=datetime.utcnow(),
    )
    session.add(paper)
    session.flush()
    return paper


def _link_paper(session: Session, researcher: Researcher, paper: Paper):
    """Create a researcher-paper link if it doesn't already exist."""
    existing = (
        session.query(ResearcherPaper)
        .filter_by(researcher_id=researcher.id, paper_id=paper.id)
        .first()
    )
    if not existing:
        session.add(ResearcherPaper(researcher_id=researcher.id, paper_id=paper.id))


def _ensure_stub(
    entry: FacultyEntry,
    department: Department | None,
    session: Session,
    profile,
) -> tuple[Researcher, bool]:
    """Upsert a minimal researcher row and commit it immediately.

    Returns (researcher, is_new). The stub is durable regardless of what
    happens during S2 enrichment.
    """
    name_parts = entry.name.split()
    existing = session.query(Researcher).filter(
        Researcher.name.ilike(f"%{name_parts[-1]}%"),
        Researcher.name.ilike(f"%{name_parts[0]}%"),
    ).first()
    if existing:
        return existing, False

    researcher = Researcher(
        name=entry.name,
        title=(profile.title or entry.title) if profile else entry.title,
        department_id=department.id if department else None,
        photo_url=profile.photo_url if profile else None,
        email=profile.email if profile else None,
        homepage_url=profile.homepage_url if profile else None,
        sources={"coc_directory": True},
        last_updated=datetime.utcnow(),
    )
    session.add(researcher)
    session.commit()
    return researcher, True


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=15))
async def _search_s2_with_retry(
    name: str,
    client: httpx.AsyncClient,
    alt_names: list[str] | None,
) -> list[s2.S2Author]:
    return await s2.search_author_multi(name, client, alt_names=alt_names or None)


async def _resolve_author(
    entry: FacultyEntry,
    http_client: httpx.AsyncClient,
) -> tuple[s2.S2Author | None, str | None]:
    """Resolve a faculty entry to an S2 author using DBLP cross-reference.

    Strategy:
      1. Search DBLP to get canonical name + aliases (handles "Polo Chau"
         -> "Duen Horng Chau")
      2. Search S2 with original name AND any DBLP-discovered alternate names
         (retried up to 3× on transient network errors)
      3. Disambiguate with affiliation hint ("Georgia") to filter out
         namesakes in other fields
    Returns (S2Author | None, dblp_pid | None).
    """
    dblp_pid = None
    alt_names: list[str] = []

    # Step 1: DBLP name resolution
    try:
        dblp_candidates = await dblp.search_author(entry.name, http_client)
        dblp_match = dblp.disambiguate_author(dblp_candidates, entry.name)
        if dblp_match:
            dblp_pid = dblp_match.pid
            all_dblp_names = dblp.get_all_names(dblp_match)
            for n in all_dblp_names:
                if n.lower() != entry.name.lower():
                    alt_names.append(n)
            if alt_names:
                logger.info(
                    "DBLP found alternate names for '%s': %s",
                    entry.name, alt_names,
                )
    except Exception as e:
        logger.warning("DBLP lookup failed for '%s': %s", entry.name, e)
    await asyncio.sleep(0.5)

    # Step 2: Multi-query S2 search (with retry on transient failures)
    try:
        candidates = await _search_s2_with_retry(entry.name, http_client, alt_names)
    except Exception as e:
        logger.error("S2 author search failed for '%s' after retries: %s", entry.name, e)
        return None, dblp_pid
    await asyncio.sleep(S2_RATE_LIMIT_DELAY)

    # Step 3: Disambiguate with affiliation hint
    author = s2.disambiguate_author(candidates, entry.name, affiliation_hint="Georgia")
    if not author and alt_names:
        for alt in alt_names:
            author = s2.disambiguate_author(candidates, alt, affiliation_hint="Georgia")
            if author:
                break

    return author, dblp_pid


async def _enrich_researcher(
    researcher: Researcher,
    entry: FacultyEntry,
    session: Session,
    http_client: httpx.AsyncClient,
) -> bool:
    """Resolve S2, fetch papers, and update the researcher record.

    Returns True if enriched with an S2 ID, False if no S2 match found.
    The stub is already committed; this function only adds to it.

    If the researcher already has a semantic_scholar_id (paper-fetch retry path),
    S2 resolution is skipped entirely — we reuse the existing ID.
    """
    researcher.last_updated = datetime.utcnow()

    if researcher.semantic_scholar_id:
        # Paper-fetch retry: S2 resolution already done; just fetch missing papers.
        s2_author_id = researcher.semantic_scholar_id
        logger.info("Re-fetching papers for '%s' using existing S2 id=%s.", entry.name, s2_author_id)
    else:
        author, dblp_pid = await _resolve_author(entry, http_client)

        researcher.dblp_pid = dblp_pid

        if not author:
            logger.warning("Could not resolve S2 author for '%s'. Leaving as stub.", entry.name)
            researcher.sources = {**(researcher.sources or {}), "dblp": dblp_pid}
            session.commit()
            return False

        researcher.semantic_scholar_id = author.author_id
        researcher.homepage_url = researcher.homepage_url or author.homepage
        researcher.sources = {
            **(researcher.sources or {}),
            "semantic_scholar": author.author_id,
            "dblp": dblp_pid,
        }
        session.flush()
        s2_author_id = author.author_id

    # Fetch and store papers
    try:
        s2_papers = await s2.fetch_author_papers(s2_author_id, http_client)
    except Exception as e:
        logger.error("Failed to fetch papers for '%s': %s", entry.name, e)
        session.commit()
        return True  # S2 ID is set; papers can be retried later
    await asyncio.sleep(S2_RATE_LIMIT_DELAY)

    for s2paper in s2_papers:
        paper = _get_or_create_paper(session, s2paper)
        _link_paper(session, researcher, paper)

    session.commit()
    logger.info(
        "Enriched '%s': S2 id=%s, papers=%d",
        entry.name, s2_author_id, len(s2_papers),
    )
    return True


async def run_ingestion(
    session: Session,
    department_name: str | None = None,
    limit: int | None = None,
) -> ScrapeResult:
    """Full ingestion pipeline: scrape CoC directory, then enrich via S2/DBLP."""
    logger.info("Starting CoC directory scrape...")
    faculty = await scrape_coc_directory()
    if not faculty:
        logger.error("No faculty scraped. Aborting.")
        return ScrapeResult()

    if limit:
        faculty = faculty[:limit]

    logger.info("Processing %d faculty entries...", len(faculty))

    department = None
    if department_name:
        department = session.query(Department).filter_by(name=department_name).first()

    result = ScrapeResult()

    async with httpx.AsyncClient(timeout=30) as client:
        for entry in tqdm(faculty, desc="Ingesting researchers"):
            # Fetch GT profile details before creating stub (best-effort)
            profile = None
            if entry.profile_url:
                try:
                    profile = await fetch_profile_details(entry.profile_url, client)
                except Exception:
                    pass

            # Always commit a stub first — makes the researcher visible in the DB
            # even if S2 enrichment fails later
            researcher, is_new = _ensure_stub(entry, department, session, profile)

            if not is_new:
                if researcher.semantic_scholar_id:
                    paper_count = (
                        session.query(ResearcherPaper)
                        .filter_by(researcher_id=researcher.id)
                        .count()
                    )
                    if paper_count > 0:
                        result.skipped.append(entry.name)
                        logger.info("Researcher '%s' already enriched (id=%d), skipping.", entry.name, researcher.id)
                        continue
                    # Has S2 ID but no papers — paper fetch likely failed; retry
                    logger.info(
                        "Researcher '%s' has S2 ID but no papers — re-attempting paper fetch.",
                        entry.name,
                    )
                # Exists but not enriched — fall through to retry enrichment

            try:
                enriched = await _enrich_researcher(researcher, entry, session, client)
                if enriched:
                    result.enriched.append(entry.name)
                else:
                    result.stubs.append(entry.name)
            except Exception as e:
                logger.error("Enrichment failed for '%s': %s", entry.name, e)
                session.rollback()
                result.failed.append(entry.name)

    result.print_summary(len(faculty))
    return result
