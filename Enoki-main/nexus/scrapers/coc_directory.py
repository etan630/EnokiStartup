"""Scrape the GT College of Computing faculty directory for seed researcher list."""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from typing import Optional

import httpx
from bs4 import BeautifulSoup

logger = logging.getLogger(__name__)

COC_BASE_URL = "https://www.cc.gatech.edu"
COC_FACULTY_URL = f"{COC_BASE_URL}/people/faculty"
LETTER_URLS = [f"{COC_FACULTY_URL}/{chr(c)}" for c in range(ord("a"), ord("z") + 1)]

TITLE_EXCLUDE = re.compile(
    r"(emerit|memoriam|adjunct|visiting|lecturer|instruction)",
    re.IGNORECASE,
)

NAME_EXCLUDE = re.compile(
    r"^(pagination|news feed|all|faculty|staff|next|prev|page \d)$",
    re.IGNORECASE,
)

MIN_NAME_WORDS = 2


@dataclass
class FacultyEntry:
    name: str
    title: str
    profile_url: Optional[str] = field(default=None)


@dataclass
class ProfileDetails:
    photo_url: Optional[str] = field(default=None)
    email: Optional[str] = field(default=None)
    homepage_url: Optional[str] = field(default=None)
    title: Optional[str] = field(default=None)


def _parse_faculty_page(html: str) -> list[FacultyEntry]:
    soup = BeautifulSoup(html, "lxml")
    entries: list[FacultyEntry] = []

    for h4 in soup.find_all("h4"):
        name = h4.get_text(strip=True)
        h6 = h4.find_next_sibling("h6")
        title = h6.get_text(strip=True) if h6 else ""

        # The h4 is wrapped in (or is itself) an anchor linking to the profile page
        a = h4.find("a") or h4.find_parent("a")
        profile_path = a["href"] if a and a.get("href", "").startswith("/people/") else None
        profile_url = f"{COC_BASE_URL}{profile_path}" if profile_path else None

        if name:
            entries.append(FacultyEntry(name=name, title=title, profile_url=profile_url))
    return entries


def parse_profile_page(html: str) -> ProfileDetails:
    """Extract photo, email, and personal homepage from an individual profile page."""
    soup = BeautifulSoup(html, "lxml")

    # Title: h6 with class card-block__subtitle
    title = None
    title_el = soup.find("h6", class_="card-block__subtitle")
    if title_el:
        title = title_el.get_text(strip=True) or None

    # Photo: <img> whose src contains the Drupal profiles path
    photo_url = None
    img = soup.find("img", src=re.compile(r"/sites/default/files/.*profiles"))
    if img and img.get("src"):
        src = img["src"]
        photo_url = src if src.startswith("http") else f"{COC_BASE_URL}{src}"

    # Email: first mailto: link
    email = None
    mailto = soup.find("a", href=re.compile(r"^mailto:"))
    if mailto:
        email = mailto["href"].replace("mailto:", "").strip()

    # Homepage: external http link inside a card-block__text paragraph
    homepage_url = None
    for p in soup.find_all("p", class_="card-block__text"):
        a = p.find("a", href=re.compile(r"^https?://"))
        if a:
            homepage_url = a["href"]
            break

    return ProfileDetails(photo_url=photo_url, email=email, homepage_url=homepage_url, title=title)


async def fetch_profile_details(
    profile_url: str,
    client: httpx.AsyncClient,
) -> ProfileDetails:
    """Fetch an individual GT faculty profile page and return parsed details."""
    try:
        resp = await client.get(profile_url, timeout=15)
        resp.raise_for_status()
        return parse_profile_page(resp.text)
    except httpx.HTTPError as e:
        logger.warning("Failed to fetch profile %s: %s", profile_url, e)
        return ProfileDetails()


def _clean_name(name: str) -> str:
    """Remove parentheticals like '(1948-2015)' and extra whitespace."""
    name = re.sub(r"\s*\(.*?\)\s*", " ", name)
    return " ".join(name.split())


async def scrape_coc_directory(
    include_non_research: bool = False,
) -> list[FacultyEntry]:
    """Fetch the CoC faculty directory and return parsed entries.

    By default, filters out lecturers, adjuncts, visiting, emeritus, and
    in-memoriam entries since they're not the target for industry matching.
    """
    all_entries: list[FacultyEntry] = []

    async with httpx.AsyncClient(timeout=30) as client:
        for url in [COC_FACULTY_URL] + LETTER_URLS:
            try:
                resp = await client.get(url)
                resp.raise_for_status()
                entries = _parse_faculty_page(resp.text)
                all_entries.extend(entries)
            except httpx.HTTPError as e:
                logger.warning("Failed to fetch %s: %s", url, e)

    seen: set[str] = set()
    unique: list[FacultyEntry] = []
    for entry in all_entries:
        entry.name = _clean_name(entry.name)
        key = entry.name.lower()
        if key in seen:
            continue
        seen.add(key)
        if not include_non_research and TITLE_EXCLUDE.search(entry.title):
            continue
        if NAME_EXCLUDE.search(entry.name) or len(entry.name.split()) < MIN_NAME_WORDS:
            continue
        unique.append(entry)

    logger.info("Scraped %d unique research faculty from CoC directory.", len(unique))
    return unique
