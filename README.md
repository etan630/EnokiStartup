# Enoki

Research intelligence for university Corporate Engagement staff. Enoki uses semantic search and AI-assisted researcher profiles to match industry needs with academic expertise.

## Prerequisites

- Python 3.11 or 3.12 (the backend Docker image uses 3.11)
- Node.js 22.12+ and npm (Node.js 20.19+ on the 20.x release line also works with Vite)
- Docker with Docker Compose (for PostgreSQL with pgvector)
- An [OpenAI API key](https://platform.openai.com/api-keys) with access to `gpt-4o`, `gpt-4o-mini`, and `text-embedding-3-small`

## Setup

**1. Clone the repo:**

```bash
git clone https://github.com/etan630/EnokiStartup.git
cd EnokiStartup
```

**2. Create a Python virtual environment and install dependencies:**

```bash
python3 --version  # Ensure this is Python 3.11 or 3.12
python3 -m venv .venv
source .venv/bin/activate
pip install -r requirements.txt
```

**3. Install frontend dependencies:**

```bash
cd frontend
npm ci
cd ..
```

**4. Configure environment variables:**

```bash
cp .env.example .env
```

Edit `.env` in the repository root:

| Variable | Configuration |
| --- | --- |
| `OPENAI_API_KEY` | Required for search, chat, summarization and embeddings. Get a key from the [OpenAI API platform](https://platform.openai.com/api-keys) and enable API billing. |
| `JWT_SECRET` | Set to a random secret, generated with `openssl rand -hex 32`. |
| `DATABASE_URL` | Keep the default for the local Docker database. |
| `SEMANTIC_SCHOLAR_API_KEY` | Optional; [request a key](https://www.semanticscholar.org/product/api#api-key) for higher API rate limits during ingestion. |
| `LOG_LEVEL` | Optional; defaults to `INFO`. |
| `CORS_ORIGINS` | Optional comma-separated origins. Leave blank for local development; Vite proxies API requests. |

Do not commit your `.env` file.

**5. Start the PostgreSQL database** (Docker must be running):

```bash
docker compose up -d db
docker compose exec db pg_isready -U nexus -d nexus
```

Wait until PostgreSQL reports that it is accepting connections.

**6. Create a tenant and initial admin account:**

```bash
python scripts/setup_tenant.py --slug gt --name "Georgia Tech" \
  --admin-email admin@example.com --admin-password 'replace-with-your-password'
```

Choose your own password. This command creates the required database tables and search indexes.

## Running the App

Open two terminal windows from the repository root.

**Terminal 1 — Backend API:**

```bash
source .venv/bin/activate
python -m uvicorn nexus.api:app --host 127.0.0.1 --port 8000 --reload
```

**Terminal 2 — Frontend:**

```bash
cd frontend
npm run dev
```

Open http://localhost:5173 and sign in with the admin credentials created during setup.

To run the backend in Docker instead of Terminal 1, run `docker compose up -d --build api` from the repository root after completing setup. The frontend still runs separately, and backend hot reload is unavailable in Docker.

## Populating Data

A new tenant has no researcher data. Run the ingestion stages in order from the repository root with the virtual environment active:

```bash
# Scrape Georgia Tech faculty profiles and fetch publications
python scripts/run_ingestion.py --tenant gt --scrape

# Generate LLM summaries
python scripts/run_ingestion.py --tenant gt --summarize

# Compute embeddings and update full-text search indexes
python scripts/run_ingestion.py --tenant gt --embed
```

Use the same tenant slug created during setup. Summarization and embedding can take time and incur OpenAI API charges.

## Build and Verification

From the repository root, with the backend running:

```bash
curl http://localhost:8000/health
python scripts/validate_ingestion.py --tenant gt
```

From `frontend/`:

```bash
npm run build
npm run lint
```

The standalone search and agent integration tests and chat CLI use the legacy public schema, not tenant data. To run them, first initialize it with `python scripts/init_db.py` and run the ingestion pipeline without `--tenant`. Then run the desired utility (requires OpenAI API access):

```bash
python scripts/test_search.py
python scripts/test_agents.py
python scripts/chat.py
```

For AWS deployment, see [docs/deployment.md](docs/deployment.md).
