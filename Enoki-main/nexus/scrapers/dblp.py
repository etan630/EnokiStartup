"""DBLP API client for CS publication lookup.

Used as a secondary/cross-reference source alongside Semantic Scholar.
DBLP is authoritative for CS venues and provides clean author PIDs.
Also useful for resolving name aliases (e.g., "Polo Chau" -> "Duen Horng Chau").
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field

import httpx
from tenacity import retry, stop_after_attempt, wait_exponential, retry_if_exception_type

logger = logging.getLogger(__name__)

SEARCH_URL = "https://dblp.org/search/author/api"


@dataclass
class DblpAuthor:
    pid: str
    name: str
    url: str
    aliases: list[str] = field(default_factory=list)


@retry(
    stop=stop_after_attempt(3),
    wait=wait_exponential(min=2, max=15),
    retry=retry_if_exception_type((httpx.HTTPStatusError, httpx.ConnectError)),
)
async def search_author(name: str, client: httpx.AsyncClient) -> list[DblpAuthor]:
    """Search DBLP for an author by name. Extracts aliases when available."""
    resp = await client.get(
        SEARCH_URL,
        params={"q": name, "format": "json", "h": 5},
    )
    resp.raise_for_status()
    data = resp.json()

    hits = data.get("result", {}).get("hits", {}).get("hit", [])
    results: list[DblpAuthor] = []
    for hit in hits:
        info = hit.get("info", {})
        pid = info.get("url", "").replace("https://dblp.org/pid/", "")

        aliases: list[str] = []
        alt = info.get("aliases", {}).get("alias", [])
        if isinstance(alt, str):
            aliases = [alt]
        elif isinstance(alt, list):
            aliases = alt

        results.append(
            DblpAuthor(
                pid=pid,
                name=info.get("author", ""),
                url=info.get("url", ""),
                aliases=aliases,
            )
        )
    return results


def disambiguate_author(candidates: list[DblpAuthor], expected_name: str) -> DblpAuthor | None:
    """Pick the best DBLP author match by name similarity.
    Checks primary name and aliases."""
    if not candidates:
        return None

    expected_lower = expected_name.lower()
    last = expected_name.split()[-1].lower()

    for c in candidates:
        all_names = [c.name.lower()] + [a.lower() for a in c.aliases]
        if expected_lower in all_names:
            return c

    for c in candidates:
        all_names = [c.name.lower()] + [a.lower() for a in c.aliases]
        if any(last in n for n in all_names):
            return c

    return candidates[0] if candidates else None


def get_all_names(author: DblpAuthor) -> list[str]:
    """Return all known names for a DBLP author (primary + aliases)."""
    names = [author.name]
    names.extend(author.aliases)
    return names
