"""Semantic Scholar API client for author lookup and paper fetching."""

from __future__ import annotations

import asyncio
import logging
import re
from dataclasses import dataclass, field

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

from nexus.config import SEMANTIC_SCHOLAR_API_KEY

logger = logging.getLogger(__name__)

# Matches trailing generational suffixes, optionally preceded by a comma.
_SUFFIX_RE = re.compile(
    r",?\s+(?:Jr\.?|Sr\.?|2nd|3rd|4th|VII|VI|V|IV|III|II)\s*$",
    re.IGNORECASE,
)

BASE_URL = "https://api.semanticscholar.org/graph/v1"
PAPERS_PER_PAGE = 100
MAX_PAPERS = 500

AUTHOR_FIELDS = "name,affiliations,homepage,paperCount,citationCount,hIndex"
PAPER_FIELDS = "title,abstract,year,venue,citationCount,externalIds,url,openAccessPdf"


def _headers() -> dict[str, str]:
    h: dict[str, str] = {}
    if SEMANTIC_SCHOLAR_API_KEY:
        h["x-api-key"] = SEMANTIC_SCHOLAR_API_KEY
    return h

def _strip_name_suffix(name: str) -> str:
    return _SUFFIX_RE.sub("", name).strip()

@dataclass
class S2Author:
    author_id: str
    name: str
    paper_count: int = 0
    citation_count: int = 0
    h_index: int = 0
    affiliations: list[str] = field(default_factory=list)
    homepage: str | None = None


@dataclass
class S2Paper:
    paper_id: str
    title: str
    abstract: str | None = None
    year: int | None = None
    venue: str | None = None
    citation_count: int | None = None
    arxiv_id: str | None = None
    doi: str | None = None
    dblp_key: str | None = None
    semantic_scholar_url: str | None = None


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=30),
    retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.ConnectError)),
)
async def search_author(name: str, client: httpx.AsyncClient) -> list[S2Author]:
    """Search for authors by name, returns candidates sorted by relevance."""
    resp = await client.get(
        f"{BASE_URL}/author/search",
        params={"query": name, "fields": AUTHOR_FIELDS, "limit": 10},
        headers=_headers(),
    )
    resp.raise_for_status()
    data = resp.json().get("data", [])
    return [
        S2Author(
            author_id=str(a["authorId"]),
            name=a["name"],
            paper_count=a.get("paperCount", 0),
            citation_count=a.get("citationCount", 0),
            h_index=a.get("hIndex", 0),
            affiliations=a.get("affiliations") or [],
            homepage=a.get("homepage"),
        )
        for a in data
    ]


async def search_author_multi(
    name: str,
    client: httpx.AsyncClient,
    alt_names: list[str] | None = None,
) -> list[S2Author]:
    """Search S2 with multiple name variants and merge/deduplicate results."""
    queries = [name]
    stripped = _strip_name_suffix(name)
    if stripped != name:
        queries.append(stripped)
    if alt_names:
        queries.extend(alt_names)

    seen_ids: set[str] = set()
    all_candidates: list[S2Author] = []

    for query in queries:
        candidates = await search_author(query, client)
        for c in candidates:
            if c.author_id not in seen_ids:
                seen_ids.add(c.author_id)
                all_candidates.append(c)
        await asyncio.sleep(0.5)

    return all_candidates


def _affiliation_matches(author: S2Author, hint: str) -> bool:
    """Check if any of the author's affiliations contain the hint string."""
    hint_lower = hint.lower()
    return any(hint_lower in aff.lower() for aff in author.affiliations)


def _last_name_matches(author: S2Author, expected_name: str) -> bool:
    last_name = _strip_name_suffix(expected_name).lower().split()[-1]
    author_parts = set(author.name.lower().replace(".", "").split())
    return last_name in author_parts


def disambiguate_author(
    candidates: list[S2Author],
    expected_name: str,
    affiliation_hint: str = "Georgia",
) -> S2Author | None:
    """Pick the most likely correct author using a tiered strategy.

    Tier 1: Candidates whose S2 affiliations mention the university.
            Among these, pick highest paper count.
    Tier 2: All name-matched candidates, highest paper count.

    The affiliation_hint defaults to "Georgia" which catches both
    "Georgia Institute of Technology" and "Georgia Tech".
    """
    if not candidates:
        return None

    name_matched = [a for a in candidates if _last_name_matches(a, expected_name)]
    if not name_matched:
        return None

    # Tier 1: affiliation match
    affil_matched = [a for a in name_matched if _affiliation_matches(a, affiliation_hint)]
    if affil_matched:
        affil_matched.sort(key=lambda a: a.paper_count, reverse=True)
        logger.debug(
            "Disambiguated '%s' via affiliation: %s (papers=%d)",
            expected_name, affil_matched[0].name, affil_matched[0].paper_count,
        )
        return affil_matched[0]

    # Tier 2: highest paper count among name matches
    name_matched.sort(key=lambda a: a.paper_count, reverse=True)
    logger.debug(
        "Disambiguated '%s' via paper count: %s (papers=%d)",
        expected_name, name_matched[0].name, name_matched[0].paper_count,
    )
    return name_matched[0]


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=30),
    retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.ConnectError)),
)
async def fetch_author_papers(
    author_id: str, client: httpx.AsyncClient, max_papers: int = MAX_PAPERS
) -> list[S2Paper]:
    """Fetch all papers for an author, paginating as needed."""
    papers: list[S2Paper] = []
    offset = 0

    while offset < max_papers:
        resp = await client.get(
            f"{BASE_URL}/author/{author_id}/papers",
            params={
                "fields": PAPER_FIELDS,
                "limit": PAPERS_PER_PAGE,
                "offset": offset,
            },
            headers=_headers(),
        )
        resp.raise_for_status()
        body = resp.json()
        batch = body.get("data", [])
        if not batch:
            break

        for p in batch:
            ext = p.get("externalIds") or {}
            papers.append(
                S2Paper(
                    paper_id=p["paperId"],
                    title=p.get("title", ""),
                    abstract=p.get("abstract"),
                    year=p.get("year"),
                    venue=p.get("venue") or None,
                    citation_count=p.get("citationCount"),
                    arxiv_id=ext.get("ArXiv"),
                    doi=ext.get("DOI"),
                    dblp_key=ext.get("DBLP"),
                    semantic_scholar_url=p.get("url"),
                )
            )
        offset += PAPERS_PER_PAGE
        if "next" not in body:
            break

    logger.info("Fetched %d papers for author %s.", len(papers), author_id)
    return papers
