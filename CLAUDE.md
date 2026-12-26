# CLAUDE.md

Guidance for Claude Code when working in this repository. Please propose updates to keep product goals and architecture current.

## Reference Materials

`docs/` contains architecture and deployment references. Course reports and presentation decks are in `docs/archive/`.

## Product Vision

Enoki is a research intelligence tool for Corporate Engagement (CE) staff at universities. CE staff receive inbound requests from companies — "FANUC wants to fund robotics research" — and must quickly answer: *which of our 3,000 faculty are the best match, and why?* Today that relies on personal networks and manual searching. Enoki replaces that with a semantic search engine over a deep, continuously-updated index of faculty output.

**The primary user is a relationship manager, not a technical expert.** Enoki must do the interpretive work — not just surface matching faculty, but explain *why* the match matters in business language a non-expert can confidently repeat in a room with engineers.

### Design Principles

**Relevance is business-framed.** Explain why a faculty member's work matters to the *company's future*, not what the faculty member studies.

**Language is accessible.** No jargon or unexplained acronyms. Reframe academic concepts around the business problem they solve.

**Evidence is traceable.** Every match links to a specific document (paper, grant, patent, dissertation). Rationale must be grounded in real evidence, not hallucinated.

**Recency matters.** Work from the past 36 months is weighted more heavily. Active grants, current PhD students, and recent publications outrank historical output.

## Development Commands

See [README.md](README.md) for full setup and run instructions.

Quick reference:
- **Backend:** `source .venv/bin/activate && python -m uvicorn nexus.api:app --host 0.0.0.0 --port 8000 --reload`
- **Frontend:** `cd frontend && npm run dev` (proxies `/api` to `localhost:8000`, serves at `localhost:5173`)
- **Ingestion:** `python scripts/run_ingestion.py --scrape | --summarize | --embed` (stages are independent)
- **Validate:** `./deploy/run-remote.sh validate --tenant <slug>` — checks summary/embedding completeness against production DB
- **Tests:** standalone scripts in `scripts/` — `test_search.py`, `test_agents.py`, `test_disambig.py`, `test_pipeline.py`

> **Git Bash (Windows):** prefix `aws logs` commands with `MSYS_NO_PATHCONV=1` to prevent path mangling.

## Deployment

AWS infrastructure is managed by CDK (`cdk/`). Pushing to `main` auto-deploys via GitHub Actions.

- [docs/deployment.md](docs/deployment.md) — deploy workflows, CDK commands, rollback
- [docs/architecture.md](docs/architecture.md) — AWS service map, secrets, DNS
- [cdk/stacks/backend_stack.py](cdk/stacks/backend_stack.py) — ECS, RDS, IAM, security groups
- [cdk/stacks/frontend_stack.py](cdk/stacks/frontend_stack.py) — S3, CloudFront

Operational tasks (tenant setup, ingestion) run via `deploy/run-remote.sh`.

### Production debugging

`./deploy/run-remote.sh shell`, `validate`, and `db` all use ECS Exec — output is inline, no Fargate startup delay.

For raw ECS Exec (bypassing `run-remote.sh`), quoting rule: outer single quotes, inner double quotes, SQL single-quotes as `'"'"'`:

```bash
MSYS_NO_PATHCONV=1 aws ecs execute-command \
  --cluster enoki-cluster --task <task-arn> --container enoki \
  --command '/bin/bash -c "psql $DATABASE_URL -t -c \"SET search_path TO tenant_gt; SELECT ...;\""' \
  --interactive
```

## Architecture

Enoki is a three-phase pipeline: **Ingestion → Search → Agents**, served by a FastAPI backend and a React frontend.

For detailed architecture, see:
- [nexus/README.md](nexus/README.md) — backend structure, API endpoints, environment variables
- [nexus/ingestion/README.md](nexus/ingestion/README.md) — scrape → summarize → embed pipeline
- [nexus/search/README.md](nexus/search/README.md) — query expansion, hybrid retrieval, LLM reranking
- [nexus/agent/README.md](nexus/agent/README.md) — discovery and researcher agents
- [frontend/README.md](frontend/README.md) — component map, dev proxy setup

### Activity Logging

All user interactions are recorded to `activity_logs`. **Add logging to any new endpoint or interactive UI element.** See [nexus/CLAUDE.md](nexus/CLAUDE.md) for implementation details.
