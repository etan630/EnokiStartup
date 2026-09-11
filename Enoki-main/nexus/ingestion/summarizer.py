"""LLM summarization: generate per-paper summaries, per-researcher persona
summaries, keywords, and capability tags."""

from __future__ import annotations

import logging
import json
from concurrent.futures import ThreadPoolExecutor, as_completed
from typing import Sequence

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential
from sqlalchemy.orm import Session
from tqdm import tqdm

from nexus.config import OPENAI_API_KEY, LLM_MODEL, LLM_MODEL_FAST
from nexus.db.models import Paper, Researcher, ResearcherPaper

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)

MAX_WORKERS_PAPERS = 10
MAX_WORKERS_RESEARCHERS = 5

# ── Paper summarization ──────────────────────────────────────────────────

PAPER_SYSTEM_PROMPT = """You are a research analyst. Given a paper title and abstract,
produce a JSON object with:
- "summary": A 2-3 sentence plain-language summary accessible to a non-technical
  business audience. Explain what the paper does and why it matters.
- "keywords": A list of 5-10 keywords, mixing academic terminology with
  industry-equivalent terms (e.g., include both "federated learning" and
  "distributed AI training").

Return ONLY valid JSON, no markdown fences."""


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _summarize_paper_llm(title: str, abstract: str | None) -> dict:
    if not abstract:
        text = f"Title: {title}"
    else:
        text = f"Title: {title}\n\nAbstract: {abstract}"

    resp = client.chat.completions.create(
        model=LLM_MODEL_FAST,
        messages=[
            {"role": "system", "content": PAPER_SYSTEM_PROMPT},
            {"role": "user", "content": text},
        ],
        temperature=0.3,
        max_tokens=500,
    )
    raw = resp.choices[0].message.content.strip()
    raw = raw.removeprefix("```json").removesuffix("```").strip()
    return json.loads(raw)


def summarize_papers(session: Session, batch_size: int = 200):
    """Summarize all papers that don't yet have an LLM summary. Loops until done."""
    while True:
        papers = (
            session.query(Paper)
            .filter(Paper.llm_summary.is_(None), Paper.abstract.isnot(None))
            .limit(batch_size)
            .all()
        )
        if not papers:
            logger.info("All papers summarized.")
            return

        logger.info("Summarizing batch of %d papers (parallel, %d workers)...", len(papers), MAX_WORKERS_PAPERS)
        results: dict[int, dict] = {}

        def _do_paper(paper_id: int, title: str, abstract: str | None) -> tuple[int, dict | None]:
            try:
                return paper_id, _summarize_paper_llm(title, abstract)
            except Exception as e:
                logger.error("Failed to summarize paper %d ('%s'): %s", paper_id, title[:60], e)
                return paper_id, None

        with ThreadPoolExecutor(max_workers=MAX_WORKERS_PAPERS) as pool:
            futures = {
                pool.submit(_do_paper, p.id, p.title, p.abstract): p
                for p in papers
            }
            for future in tqdm(as_completed(futures), total=len(futures), desc="Summarizing papers"):
                paper_id, result = future.result()
                if result:
                    results[paper_id] = result

        newly_summarized = 0
        for paper in papers:
            if paper.id in results:
                r = results[paper.id]
                summary = r.get("summary", "").strip()
                if not summary:
                    # Empty string from LLM — leave as NULL so it can be retried
                    logger.warning("Empty summary returned for paper %d ('%s'), skipping.", paper.id, paper.title[:60])
                    continue
                paper.llm_summary = summary
                paper.llm_keywords = r.get("keywords", [])
                newly_summarized += 1

        session.commit()
        logger.info("Batch complete: %d/%d papers summarized.", newly_summarized, len(papers))

        if newly_summarized == 0:
            logger.error(
                "No progress in this batch (%d papers attempted, all failed). "
                "Stopping to avoid infinite loop — re-run --summarize to retry.",
                len(papers),
            )
            return


# ── Researcher persona summarization ─────────────────────────────────────

RESEARCHER_SYSTEM_PROMPT = """You are a research analyst creating a researcher profile
for a university corporate engagement platform. You will receive a researcher's name,
title, and a list of their recent publications with summaries.

Produce a JSON object with:
- "research_summary": A 2-3 paragraph summary of this researcher's work, written in
  accessible language that bridges academic and industry terminology. Highlight their
  main research themes, methodologies, and potential industry applications.
- "research_keywords": A list of 10-15 keywords mixing academic and industry terms.
- "capability_tags": A list of 5-8 high-level capability categories relevant to
  industry (e.g., "computer vision", "natural language processing", "cybersecurity",
  "real-time systems", "drug discovery ML").

Return ONLY valid JSON, no markdown fences."""


def _build_researcher_context(researcher: Researcher, session: Session) -> str:
    links = (
        session.query(ResearcherPaper)
        .filter_by(researcher_id=researcher.id)
        .all()
    )
    paper_ids = [link.paper_id for link in links]
    papers: Sequence[Paper] = (
        session.query(Paper)
        .filter(Paper.id.in_(paper_ids))
        .order_by(Paper.year.desc().nullslast(), Paper.citation_count.desc().nullslast())
        .limit(30)
        .all()
    ) if paper_ids else []

    lines = [f"Name: {researcher.name}", f"Title: {researcher.title or 'Faculty'}"]
    lines.append(f"\nRecent publications ({len(papers)} shown):\n")
    for p in papers:
        summary = p.llm_summary or p.abstract or ""
        lines.append(f"- [{p.year or '?'}] {p.title}")
        if summary:
            lines.append(f"  {summary[:300]}")
    return "\n".join(lines)


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=30))
def _generate_researcher_summary(context: str) -> dict:
    resp = client.chat.completions.create(
        model=LLM_MODEL,
        messages=[
            {"role": "system", "content": RESEARCHER_SYSTEM_PROMPT},
            {"role": "user", "content": context},
        ],
        temperature=0.3,
        max_tokens=1000,
    )
    raw = resp.choices[0].message.content.strip()
    raw = raw.removeprefix("```json").removesuffix("```").strip()
    return json.loads(raw)


def summarize_researchers(session: Session, batch_size: int = 50):
    """Generate persona summaries for all researchers without one. Loops until done."""
    while True:
        researchers = (
            session.query(Researcher)
            .filter(Researcher.research_summary.is_(None))
            .limit(batch_size)
            .all()
        )
        if not researchers:
            logger.info("All researchers summarized.")
            return

        logger.info(
            "Building contexts for %d researchers...", len(researchers)
        )
        contexts: dict[int, str] = {}
        for r in researchers:
            contexts[r.id] = _build_researcher_context(r, session)

        logger.info("Summarizing %d researchers (parallel, %d workers)...", len(researchers), MAX_WORKERS_RESEARCHERS)
        results: dict[int, dict] = {}

        def _do_researcher(rid: int, context: str) -> tuple[int, dict | None]:
            try:
                return rid, _generate_researcher_summary(context)
            except Exception as e:
                logger.error("Failed to summarize researcher %d: %s", rid, e)
                return rid, None

        with ThreadPoolExecutor(max_workers=MAX_WORKERS_RESEARCHERS) as pool:
            futures = {
                pool.submit(_do_researcher, r.id, contexts[r.id]): r
                for r in researchers
            }
            for future in tqdm(as_completed(futures), total=len(futures), desc="Researcher personas"):
                rid, result = future.result()
                if result:
                    results[rid] = result

        newly_summarized = 0
        for r in researchers:
            if r.id in results:
                res = results[r.id]
                summary = res.get("research_summary", "").strip()
                if not summary:
                    # Empty string from LLM — leave as NULL so it can be retried
                    logger.warning("Empty summary returned for researcher %d ('%s'), skipping.", r.id, r.name)
                    continue
                r.research_summary = summary
                r.research_keywords = res.get("research_keywords", [])
                r.capability_tags = res.get("capability_tags", [])
                newly_summarized += 1

        session.commit()
        logger.info("Batch complete: %d/%d researchers summarized.", newly_summarized, len(researchers))

        if newly_summarized == 0:
            logger.error(
                "No progress in this batch (%d researchers attempted, all failed). "
                "Stopping to avoid infinite loop — re-run --summarize to retry.",
                len(researchers),
            )
            return
