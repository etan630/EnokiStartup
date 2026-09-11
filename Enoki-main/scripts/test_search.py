#!/usr/bin/env python3
"""Test the Phase 2 search/matching engine against the 20-researcher dataset."""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging
from nexus.db.connection import SessionLocal
from nexus.search.indexing import setup_fts_indexes
from nexus.search.engine import search

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")

TEST_QUERIES = [
    "We need help building a real-time fraud detection system using machine learning on streaming data",
    "Looking for researchers who work on making large language models more efficient and faster to run",
    "We want to improve our cybersecurity posture using AI-driven threat detection",
    "Need expertise in computer vision for autonomous drone navigation in GPS-denied environments",
    "We're building a recommendation engine for e-commerce and need help with scalable graph algorithms",
]


def main():
    print("=" * 70)
    print("Phase 2 – Matching Engine Test")
    print("=" * 70)

    print("\n[1/2] Setting up full-text search indexes...")
    setup_fts_indexes()
    print("  Done.\n")

    session = SessionLocal()
    try:
        for i, query in enumerate(TEST_QUERIES, 1):
            print(f"\n{'─' * 70}")
            print(f"Query {i}: {query}")
            print(f"{'─' * 70}")

            result = search(query, session, retrieval_k=10, rerank_k=5)

            print(f"\n  Expanded query: {result.expanded_query[:120]}...")
            print(f"  Search terms: {result.search_terms}")

            print(f"\n  Retrieval candidates ({len(result.retrieval_candidates)}):")
            for j, c in enumerate(result.retrieval_candidates, 1):
                print(f"    {j:2d}. {c.name:<30s}  RRF={c.rrf_score:.4f}  "
                      f"[bm25={c.component_scores.get('r_bm25', 0):.3f}, "
                      f"vec={c.component_scores.get('r_vector', 0):.3f}, "
                      f"p_bm25={c.component_scores.get('p_bm25_agg', 0):.4f}, "
                      f"p_vec={c.component_scores.get('p_vector_agg', 0):.4f}]")

            if result.ranked_matches:
                print(f"\n  LLM Reranked (top {len(result.ranked_matches)}):")
                for j, m in enumerate(result.ranked_matches, 1):
                    print(f"    {j:2d}. {m.name:<30s}  Score={m.relevance_score}/10  "
                          f"(RRF={m.rrf_score:.4f})")
                    print(f"        Rationale: {m.rationale}")
                    if m.matching_points:
                        for pt in m.matching_points:
                            print(f"          • {pt}")
    finally:
        session.close()

    print(f"\n{'=' * 70}")
    print("Test complete.")


if __name__ == "__main__":
    main()
