"""Hybrid retrieval engine: BM25 + vector search over researchers and papers,
fused with Reciprocal Rank Fusion (RRF)."""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy import text
from sqlalchemy.orm import Session

from nexus.config import TRACE

logger = logging.getLogger(__name__)

RRF_K = 60  # standard RRF constant


def _to_or_tsquery(query: str) -> str:
    """Convert a free-text query into a PostgreSQL tsquery with OR semantics.

    We strip non-alphanumeric chars, split into words, and join with ' | '
    so ts_rank_cd rewards documents matching more terms without requiring all.
    """
    words = re.findall(r"[a-zA-Z0-9]+", query)
    unique = list(dict.fromkeys(w.lower() for w in words if len(w) > 1))
    if not unique:
        return "empty"
    return " | ".join(unique)


@dataclass
class ScoredResearcher:
    researcher_id: int
    name: str
    title: Optional[str] = None
    rrf_score: float = 0.0
    component_scores: dict = field(default_factory=dict)
    matched_paper_ids: list = field(default_factory=list)


@dataclass
class SearchFilters:
    department_id: Optional[int] = None
    college_id: Optional[int] = None
    university_id: Optional[int] = None


def _researcher_bm25(
    session: Session, query: str, filters: SearchFilters, limit: int = 50
) -> list[tuple[int, str, str, float]]:
    """BM25 search over researcher fts_doc. Returns (id, name, title, rank)."""
    or_query = _to_or_tsquery(query)
    where_clauses = ["r.fts_doc @@ to_tsquery('english', :orq)"]
    if filters.department_id:
        where_clauses.append("r.department_id = :dept_id")
    if filters.college_id:
        where_clauses.append("d.college_id = :college_id")
    if filters.university_id:
        where_clauses.append("c.university_id = :uni_id")

    needs_joins = filters.college_id or filters.university_id
    joins = ""
    if needs_joins:
        joins = """
            LEFT JOIN departments d ON r.department_id = d.id
            LEFT JOIN colleges c ON d.college_id = c.id
        """

    sql = f"""
        SELECT r.id, r.name, r.title,
               ts_rank_cd(r.fts_doc, to_tsquery('english', :orq)) AS rank
        FROM researchers r
        {joins}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY rank DESC
        LIMIT :lim
    """
    params = {"orq": or_query, "lim": limit}
    if filters.department_id:
        params["dept_id"] = filters.department_id
    if filters.college_id:
        params["college_id"] = filters.college_id
    if filters.university_id:
        params["uni_id"] = filters.university_id

    rows = session.execute(text(sql), params).fetchall()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def _researcher_vector(
    session: Session, query_embedding: list[float], filters: SearchFilters, limit: int = 50
) -> list[tuple[int, str, str, float]]:
    """Vector similarity search over researcher summary embeddings."""
    where_clauses = ["r.summary_embedding IS NOT NULL"]
    if filters.department_id:
        where_clauses.append("r.department_id = :dept_id")

    needs_joins = filters.college_id or filters.university_id
    joins = ""
    if needs_joins:
        joins = """
            LEFT JOIN departments d ON r.department_id = d.id
            LEFT JOIN colleges c ON d.college_id = c.id
        """
        if filters.college_id:
            where_clauses.append("d.college_id = :college_id")
        if filters.university_id:
            where_clauses.append("c.university_id = :uni_id")

    sql = f"""
        SELECT r.id, r.name, r.title,
               1 - (r.summary_embedding <=> CAST(:emb AS vector)) AS similarity
        FROM researchers r
        {joins}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY r.summary_embedding <=> CAST(:emb AS vector)
        LIMIT :lim
    """
    params = {"emb": str(query_embedding), "lim": limit}
    if filters.department_id:
        params["dept_id"] = filters.department_id
    if filters.college_id:
        params["college_id"] = filters.college_id
    if filters.university_id:
        params["uni_id"] = filters.university_id

    rows = session.execute(text(sql), params).fetchall()
    return [(r[0], r[1], r[2], r[3]) for r in rows]


def _paper_bm25(
    session: Session, query: str, filters: SearchFilters, limit: int = 100
) -> list[tuple[int, int, float]]:
    """BM25 search over paper fts_doc. Returns (paper_id, researcher_id, rank)."""
    or_query = _to_or_tsquery(query)
    where_clauses = ["p.fts_doc @@ to_tsquery('english', :orq)"]
    filter_joins = ""
    if filters.department_id or filters.college_id or filters.university_id:
        filter_joins = """
            LEFT JOIN departments d ON r.department_id = d.id
            LEFT JOIN colleges c ON d.college_id = c.id
        """
        if filters.department_id:
            where_clauses.append("r.department_id = :dept_id")
        if filters.college_id:
            where_clauses.append("d.college_id = :college_id")
        if filters.university_id:
            where_clauses.append("c.university_id = :uni_id")

    sql = f"""
        SELECT p.id, rp.researcher_id,
               ts_rank_cd(p.fts_doc, to_tsquery('english', :orq)) AS rank
        FROM papers p
        JOIN researcher_papers rp ON rp.paper_id = p.id
        JOIN researchers r ON r.id = rp.researcher_id
        {filter_joins}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY rank DESC
        LIMIT :lim
    """
    params = {"orq": or_query, "lim": limit}
    if filters.department_id:
        params["dept_id"] = filters.department_id
    if filters.college_id:
        params["college_id"] = filters.college_id
    if filters.university_id:
        params["uni_id"] = filters.university_id

    rows = session.execute(text(sql), params).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def _paper_vector(
    session: Session, query_embedding: list[float], filters: SearchFilters, limit: int = 100
) -> list[tuple[int, int, float]]:
    """Vector similarity search over paper embeddings. Returns (paper_id, researcher_id, sim)."""
    where_clauses = ["p.embedding IS NOT NULL"]
    filter_joins = ""
    if filters.department_id or filters.college_id or filters.university_id:
        filter_joins = """
            LEFT JOIN departments d ON r.department_id = d.id
            LEFT JOIN colleges c ON d.college_id = c.id
        """
        if filters.department_id:
            where_clauses.append("r.department_id = :dept_id")
        if filters.college_id:
            where_clauses.append("d.college_id = :college_id")
        if filters.university_id:
            where_clauses.append("c.university_id = :uni_id")

    sql = f"""
        SELECT p.id, rp.researcher_id,
               1 - (p.embedding <=> CAST(:emb AS vector)) AS similarity
        FROM papers p
        JOIN researcher_papers rp ON rp.paper_id = p.id
        JOIN researchers r ON r.id = rp.researcher_id
        {filter_joins}
        WHERE {' AND '.join(where_clauses)}
        ORDER BY p.embedding <=> CAST(:emb AS vector)
        LIMIT :lim
    """
    params = {"emb": str(query_embedding), "lim": limit}
    if filters.department_id:
        params["dept_id"] = filters.department_id
    if filters.college_id:
        params["college_id"] = filters.college_id
    if filters.university_id:
        params["uni_id"] = filters.university_id

    rows = session.execute(text(sql), params).fetchall()
    return [(r[0], r[1], r[2]) for r in rows]


def _aggregate_paper_scores_to_researchers(
    paper_results: list[tuple[int, int, float]],
) -> dict[int, float]:
    """Aggregate paper-level RRF scores up to researchers.

    Each paper hit gets an RRF score 1/(k + rank). A researcher's score
    is the sum of their papers' RRF scores, rewarding researchers with
    multiple relevant papers.
    """
    researcher_scores: dict[int, float] = {}
    for rank, (_, researcher_id, _) in enumerate(paper_results, start=1):
        rrf = 1.0 / (RRF_K + rank)
        researcher_scores[researcher_id] = researcher_scores.get(researcher_id, 0) + rrf
    return researcher_scores


def _rrf_fuse(ranked_lists: list[dict[int, float]]) -> dict[int, float]:
    """Fuse multiple ranked lists using Reciprocal Rank Fusion.

    Each input is a dict of {researcher_id: score} where items are
    implicitly ranked by score descending.
    """
    fused: dict[int, float] = {}

    for scored_dict in ranked_lists:
        sorted_ids = sorted(scored_dict, key=lambda rid: scored_dict[rid], reverse=True)
        for rank, rid in enumerate(sorted_ids, start=1):
            fused[rid] = fused.get(rid, 0) + 1.0 / (RRF_K + rank)

    return fused


def _get_researcher_info(session: Session, researcher_ids: list[int]) -> dict[int, tuple[str, str]]:
    """Fetch name and title for a list of researcher IDs."""
    if not researcher_ids:
        return {}
    placeholders = ",".join(str(rid) for rid in researcher_ids)
    sql = f"SELECT id, name, title FROM researchers WHERE id IN ({placeholders})"
    rows = session.execute(text(sql)).fetchall()
    return {r[0]: (r[1], r[2]) for r in rows}


def hybrid_search(
    session: Session,
    query: str,
    query_embedding: list[float],
    filters: Optional[SearchFilters] = None,
    top_k: int = 10,
    bm25_query: Optional[str] = None,
    search_id: str = "",
) -> list[ScoredResearcher]:
    """Run the full 4-list hybrid retrieval with RRF fusion.

    1. Researcher-level BM25
    2. Researcher-level vector similarity
    3. Paper-level BM25 -> aggregate to researchers
    4. Paper-level vector similarity -> aggregate to researchers
    All four lists are fused via RRF into a single ranking.

    Args:
        bm25_query: Separate query for BM25 (defaults to ``query``). Useful
            when the embedding query has been expanded but BM25 works better
            with concise terms.
    """
    if filters is None:
        filters = SearchFilters()
    text_q = bm25_query or query

    # Path A: Researcher-level retrieval
    t0 = time.perf_counter()
    r_bm25_results = _researcher_bm25(session, text_q, filters)
    logger.log(TRACE, f"[{search_id}] [retrieval] researcher_bm25: {time.perf_counter() - t0:.2f}s ({len(r_bm25_results)} rows)")

    t0 = time.perf_counter()
    r_vec_results = _researcher_vector(session, query_embedding, filters)
    logger.log(TRACE, f"[{search_id}] [retrieval] researcher_vector: {time.perf_counter() - t0:.2f}s ({len(r_vec_results)} rows)")

    r_bm25_scores = {rid: rank for rid, _, _, rank in r_bm25_results}
    r_vec_scores = {rid: sim for rid, _, _, sim in r_vec_results}

    # Path B: Paper-level retrieval -> aggregate to researchers
    t0 = time.perf_counter()
    p_bm25_results = _paper_bm25(session, text_q, filters)
    logger.log(TRACE, f"[{search_id}] [retrieval] paper_bm25: {time.perf_counter() - t0:.2f}s ({len(p_bm25_results)} rows)")

    t0 = time.perf_counter()
    p_vec_results = _paper_vector(session, query_embedding, filters)
    logger.log(TRACE, f"[{search_id}] [retrieval] paper_vector: {time.perf_counter() - t0:.2f}s ({len(p_vec_results)} rows)")

    p_bm25_agg = _aggregate_paper_scores_to_researchers(p_bm25_results)
    p_vec_agg = _aggregate_paper_scores_to_researchers(p_vec_results)

    # Track which paper IDs drove each researcher's paper-level signal
    matched_papers_by_researcher: dict[int, set[int]] = {}
    for paper_id, researcher_id, _ in p_bm25_results:
        matched_papers_by_researcher.setdefault(researcher_id, set()).add(paper_id)
    for paper_id, researcher_id, _ in p_vec_results:
        matched_papers_by_researcher.setdefault(researcher_id, set()).add(paper_id)

    logger.info(
        "Retrieval counts: r_bm25=%d, r_vec=%d, p_bm25=%d papers -> %d researchers, "
        "p_vec=%d papers -> %d researchers",
        len(r_bm25_scores), len(r_vec_scores),
        len(p_bm25_results), len(p_bm25_agg),
        len(p_vec_results), len(p_vec_agg),
    )

    # RRF fusion across all four lists
    t0 = time.perf_counter()
    fused = _rrf_fuse([r_bm25_scores, r_vec_scores, p_bm25_agg, p_vec_agg])
    sorted_ids = sorted(fused, key=lambda rid: fused[rid], reverse=True)[:top_k]
    info = _get_researcher_info(session, sorted_ids)
    logger.log(TRACE, f"[{search_id}] [retrieval] rrf_fuse+info: {time.perf_counter() - t0:.2f}s")

    results = []
    for rid in sorted_ids:
        name, title = info.get(rid, ("Unknown", None))
        results.append(ScoredResearcher(
            researcher_id=rid,
            name=name,
            title=title,
            rrf_score=fused[rid],
            component_scores={
                "r_bm25": r_bm25_scores.get(rid, 0),
                "r_vector": r_vec_scores.get(rid, 0),
                "p_bm25_agg": p_bm25_agg.get(rid, 0),
                "p_vector_agg": p_vec_agg.get(rid, 0),
            },
            matched_paper_ids=list(matched_papers_by_researcher.get(rid, set())),
        ))

    return results
