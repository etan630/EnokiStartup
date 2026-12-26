# search — Search Pipeline

Three-stage pipeline: query expansion → hybrid retrieval → LLM reranking.

## Stages

1. **Query expansion** (`query_expansion.py`) — Rewrites the user query into related terms via LLM to improve recall
2. **Hybrid retrieval** (`retrieval.py`) — Runs vector similarity search and full-text search in parallel, fuses results via Reciprocal Rank Fusion (RRF)
3. **LLM reranking** (`reranker.py`) — Final pass: scores candidates with an LLM, attaches rationale and matching points per result

## Other Files

- `engine.py` — Orchestrates the three stages into a single search call
- `indexing.py` — Builds and maintains the search index (embeddings + full-text)
