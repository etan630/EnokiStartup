# ingestion — Data Pipeline

Three independent stages: scrape → summarize → embed. Each can be run standalone via `scripts/run_ingestion.py`.

## Stages

1. **Scrape** — Scrapers in `nexus/scrapers/` pull faculty profiles from the GT CoC Directory and fetch papers from DBLP and Semantic Scholar
2. **Summarize** (`summarizer.py`) — Calls the LLM to generate structured summaries for papers and researchers
3. **Embed** (`embedder.py`) — Computes vector embeddings and writes them to PostgreSQL

## Gotchas

- **Stages are not fully independent for researchers.** `--embed` skips researchers whose `research_summary` is NULL, so `--summarize` must run first. Paper embedding works without LLM summaries (falls back to raw abstract), so paper counts look complete even if `--summarize` was never run — use `validate` to get a true picture.
- **`--summarize` is the expensive step.** It calls the LLM for every paper with an abstract and every researcher. It loops until all items are processed, so partial runs pick up where they left off.

## Files

- `pipeline.py` — Coordinates the stages; called by `scripts/run_ingestion.py`
- `summarizer.py` — LLM summarization logic for papers and researcher profiles
- `embedder.py` — Embedding computation and storage
