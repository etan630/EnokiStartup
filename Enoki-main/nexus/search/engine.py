"""Top-level search engine: query expansion -> hybrid retrieval -> LLM rerank."""

from __future__ import annotations

import logging
import time
import uuid
from dataclasses import dataclass, field
from typing import Optional

from sqlalchemy.orm import Session

from nexus.config import TRACE
from nexus.search.query_expansion import expand_query, get_query_embedding
from nexus.search.retrieval import hybrid_search, SearchFilters, ScoredResearcher
from nexus.search.reranker import rerank, RankedMatch

logger = logging.getLogger(__name__)


class _SearchAdapter(logging.LoggerAdapter):
    """Prepends [search_id] to every log message for a single search request."""
    def process(self, msg, kwargs):
        return f"[{self.extra['search_id']}] {msg}", kwargs


@dataclass
class SearchResult:
    search_id: str
    query: str
    expanded_query: str
    search_terms: list[str]
    retrieval_candidates: list[ScoredResearcher]
    ranked_matches: list[RankedMatch]


def search(
    query: str,
    session: Session,
    filters: Optional[SearchFilters] = None,
    retrieval_k: int = 20,
    rerank_k: int = 10,
    skip_rerank: bool = False,
    search_id: Optional[str] = None,
) -> SearchResult:
    """Full search pipeline: expand -> retrieve -> rerank.

    Args:
        query: Industry-language query describing the company's need.
        session: SQLAlchemy session.
        filters: Optional department/college/university filters.
        retrieval_k: Number of candidates to retrieve from hybrid search.
        rerank_k: Number of candidates to rerank with LLM.
        skip_rerank: If True, skip LLM reranking (faster, for debugging).
        search_id: Correlation ID for log tracing. Generated if not provided.
    """
    search_id = search_id or uuid.uuid4().hex[:8]
    log = _SearchAdapter(logger, {"search_id": search_id})
    t_total = time.perf_counter()

    log.info("query: %s", query)

    t0 = time.perf_counter()
    expansion = expand_query(query, search_id=search_id)
    expanded_q = expansion.get("expanded_query", query)
    search_terms = expansion.get("search_terms", [])
    log.log(TRACE, f"query_expansion: {time.perf_counter() - t0:.2f}s")
    log.info("expanded: %s", expanded_q)
    log.info("search terms: %s", search_terms)

    combined_text = f"{query} {expanded_q} {' '.join(search_terms)}"
    t0 = time.perf_counter()
    query_emb = get_query_embedding(combined_text, search_id=search_id)
    log.log(TRACE, f"embedding: {time.perf_counter() - t0:.2f}s")

    bm25_text = f"{query} {' '.join(search_terms)}"

    t0 = time.perf_counter()
    candidates = hybrid_search(
        session=session,
        query=combined_text,
        query_embedding=query_emb,
        filters=filters,
        top_k=retrieval_k,
        bm25_query=bm25_text,
        search_id=search_id,
    )
    log.log(TRACE, f"retrieval: {time.perf_counter() - t0:.2f}s")
    log.info("retrieved %d candidates", len(candidates))

    ranked: list[RankedMatch] = []
    if not skip_rerank and candidates:
        t0 = time.perf_counter()
        ranked = rerank(query, candidates, session, top_k=rerank_k, search_id=search_id)
        log.log(TRACE, f"reranking: {time.perf_counter() - t0:.2f}s")
        log.info("reranked %d candidates", len(ranked))

    log.log(TRACE, f"total: {time.perf_counter() - t_total:.2f}s")

    return SearchResult(
        search_id=search_id,
        query=query,
        expanded_query=expanded_q,
        search_terms=search_terms,
        retrieval_candidates=candidates,
        ranked_matches=ranked,
    )
