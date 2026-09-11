# nexus — Backend Architecture

Enoki's backend is a three-phase pipeline: **Ingestion → Search → Agents**, served via a FastAPI app.

## Three-Phase Design

**Phase 1 — Ingestion** (`ingestion/`, `scrapers/`)
- Scrapers pull data from DBLP, Semantic Scholar, and the CoC Directory
- Pipeline: scrape → LLM summarize → embed
- Outputs: researcher summaries and paper embeddings stored in PostgreSQL
- See [`ingestion/README.md`](ingestion/README.md)

**Phase 2 — Search** (`search/`)
- Query expansion → hybrid retrieval (vector + full-text, fused via RRF) → LLM reranking
- See [`search/README.md`](search/README.md)

**Phase 3 — Agents** (`agent/`)
- Conversational discovery agent and per-researcher Q&A agent
- See [`agent/README.md`](agent/README.md)

## API Endpoints

| Method | Path | Purpose |
|--------|------|---------|
| POST | `/api/search` | Search with optional `refine_context` for conversational refinement |
| GET | `/api/researchers/{id}` | Full researcher profile |
| GET | `/api/researchers/{id}/papers` | Researcher's papers, filterable by keyword |
| POST | `/api/researchers/{id}/chat` | Chat with researcher agent |
| POST | `/api/researchers/{id}/chat/reset` | Reset researcher agent conversation |

## Environment Variables

See `.env.example` at the repo root. Required: `DATABASE_URL`, `OPENAI_API_KEY`. Optional: `SEMANTIC_SCHOLAR_API_KEY` (raises rate limits).
