"""LLM reranking: score and explain matches using full researcher profiles."""

from __future__ import annotations

import json
import logging
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from dataclasses import dataclass
from typing import Optional

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential
from sqlalchemy.orm import Session

from nexus.config import OPENAI_API_KEY, LLM_MODEL, TRACE
from nexus.db.models import Researcher, Paper, ResearcherPaper
from nexus.search.retrieval import ScoredResearcher

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)


@dataclass
class RankedMatch:
    researcher_id: int
    name: str
    title: Optional[str]
    relevance_score: float
    rationale: str
    matching_points: list[str]
    rrf_score: float


RERANK_PROMPT = """You are an expert at translating academic research into business value for corporate partnerships.

Given an industry query and a researcher profile, evaluate how well this researcher
matches the query. Produce a JSON object with:
- "relevance_score": Integer 1-10 (10 = perfect match, 1 = no relevance)
- "rationale": 2-3 sentence explanation of WHY this researcher matches (or doesn't),
  written for a non-technical corporate engagement team member.
- "matching_points": 2-4 short bullets written for a business executive with no technical background.
  Each bullet must be a plain-English sentence of 10-15 words that frames specific academic work into concrete value:
  what problem does this researcher's work solve, what product could it improve, or what
  capability does it unlock for the company? Translate academic work into outcomes.
  Never use paper titles, acronyms, or jargon a non-engineer wouldn't know.
  Bad: "Neural Visibility Field for Uncertainty-Driven Active Mapping"
  Good: "Helps autonomous vehicles stay oriented in GPS-denied or visually complex environments"

Be critical. A score of 7+ means strong, direct relevance. 4-6 means tangential.
1-3 means weak or no match.

Return ONLY valid JSON, no markdown fences."""


def _build_profile_context(researcher: Researcher, papers: list) -> str:
    """Build a concise profile for LLM reranking from pre-fetched data."""
    lines = [
        f"Name: {researcher.name}",
        f"Title: {researcher.title or 'Faculty'}",
    ]
    if researcher.research_summary:
        lines.append(f"\nResearch Summary:\n{researcher.research_summary}")
    if researcher.research_keywords:
        lines.append(f"\nKeywords: {', '.join(researcher.research_keywords)}")
    if researcher.capability_tags:
        lines.append(f"Capability Tags: {', '.join(researcher.capability_tags)}")
    if papers:
        lines.append(f"\nTop Publications ({len(papers)} shown):")
        for p in papers:
            cite = f" (cited {p.citation_count}x)" if p.citation_count else ""
            lines.append(f"  - [{p.year or '?'}] {p.title}{cite}")
    return "\n".join(lines)


@retry(stop=stop_after_attempt(2), wait=wait_exponential(min=2, max=15))
def _score_one(query: str, profile: str, search_id: str = "") -> dict:
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[
            {"role": "system", "content": RERANK_PROMPT},
            {"role": "user", "content": f"Industry Query:\n{query}\n\nResearcher Profile:\n{profile}"},
        ],
        temperature=0.2,
        max_tokens=400,
    )
    logger.log(TRACE, f"[{search_id}] [reranker] _score_one: {time.perf_counter() - t0:.2f}s")
    raw = resp.choices[0].message.content.strip()
    raw = raw.removeprefix("```json").removesuffix("```").strip()
    return json.loads(raw)


def rerank(
    query: str,
    candidates: list[ScoredResearcher],
    session: Session,
    top_k: int = 10,
    search_id: str = "",
) -> list[RankedMatch]:
    """Rerank retrieval candidates using LLM scoring with full profiles."""
    subset = candidates[:top_k]
    researcher_ids = [c.researcher_id for c in subset]

    # --- Phase 1: batch DB fetch (3 queries) ---
    t0 = time.perf_counter()
    researchers = {
        r.id: r
        for r in session.query(Researcher).filter(Researcher.id.in_(researcher_ids)).all()
    }

    links_by_researcher: dict[int, list[int]] = {}
    for link in (
        session.query(ResearcherPaper)
        .filter(ResearcherPaper.researcher_id.in_(researcher_ids))
        .all()
    ):
        links_by_researcher.setdefault(link.researcher_id, []).append(link.paper_id)

    all_paper_ids = [pid for pids in links_by_researcher.values() for pid in pids]
    papers_by_id: dict[int, Paper] = {}
    if all_paper_ids:
        for p in session.query(Paper).filter(Paper.id.in_(all_paper_ids)).all():
            papers_by_id[p.id] = p
    logger.log(TRACE, f"[{search_id}] [reranker] db fetch ({len(researchers)} researchers, {len(papers_by_id)} papers): {time.perf_counter() - t0:.2f}s")

    # Build profiles in memory — no more DB access needed
    t0 = time.perf_counter()
    items: list[tuple[ScoredResearcher, str]] = []
    for candidate in subset:
        researcher = researchers.get(candidate.researcher_id)
        if not researcher:
            continue
        paper_ids = links_by_researcher.get(candidate.researcher_id, [])
        all_papers = [papers_by_id[pid] for pid in paper_ids if pid in papers_by_id]

        # Lead with papers that drove the retrieval match, then fill with top-cited
        matched_ids = set(candidate.matched_paper_ids)
        matched = [p for p in all_papers if p.id in matched_ids]
        others = sorted(
            [p for p in all_papers if p.id not in matched_ids],
            key=lambda p: (p.year or 0, p.citation_count or 0),
            reverse=True,
        )
        papers = (matched + others)[:10]
        profile = _build_profile_context(researcher, papers)
        items.append((candidate, profile))
    logger.log(TRACE, f"[{search_id}] [reranker] profile build ({len(items)} profiles): {time.perf_counter() - t0:.2f}s")

    # --- Phase 2: parallel LLM scoring ---
    t0 = time.perf_counter()
    results: list[RankedMatch] = []
    with ThreadPoolExecutor() as executor:
        future_to_candidate = {
            executor.submit(_score_one, query, profile, search_id): candidate
            for candidate, profile in items
        }
        for future in as_completed(future_to_candidate):
            candidate = future_to_candidate[future]
            try:
                scored = future.result()
                results.append(RankedMatch(
                    researcher_id=candidate.researcher_id,
                    name=candidate.name,
                    title=candidate.title,
                    relevance_score=scored.get("relevance_score", 0),
                    rationale=scored.get("rationale", ""),
                    matching_points=scored.get("matching_points", []),
                    rrf_score=candidate.rrf_score,
                ))
            except Exception as e:
                logger.error("Reranking failed for '%s': %s", candidate.name, e)
                results.append(RankedMatch(
                    researcher_id=candidate.researcher_id,
                    name=candidate.name,
                    title=candidate.title,
                    relevance_score=0,
                    rationale="Scoring failed",
                    matching_points=[],
                    rrf_score=candidate.rrf_score,
                ))
    logger.log(TRACE, f"[{search_id}] [reranker] parallel scoring ({len(items)} candidates): {time.perf_counter() - t0:.2f}s")

    results.sort(key=lambda m: m.relevance_score, reverse=True)
    return results
