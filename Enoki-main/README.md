# Enoki

Research intelligence for Corporate Engagement staff. Find the right faculty for any industry partnership — fast.

## Prerequisites

- Python 3.9+
- Node.js 18+ and npm
- Docker Desktop (for PostgreSQL)
- An OpenAI API key

## Setup

**1. Clone the repo:**
```bash
git clone https://github.com/dhirderay/Enoki.git
cd Enoki
```

**2. Create and activate a Python virtual environment:**
```bash
python3 -m venv .venv
source .venv/bin/activate
```

**3. Install Python dependencies:**
```bash
pip install -r requirements.txt
```

**4. Install frontend dependencies:**
```bash
cd frontend
npm install
cd ..
```

**5. Set up environment variables:**
```bash
cp .env.example .env
# Edit .env and add your OpenAI API key
```

**6. Start the PostgreSQL database** (Docker Desktop must be running):
```bash
docker compose up -d db
```

> To run the API in Docker instead of steps 7–8, use `docker compose up -d` (starts both `db` and `api`). Hot reload is not available in this mode.

**7. Initialize the database tables:**
```bash
python scripts/init_db.py
```

## Running the App

You need two terminal windows:

**Terminal 1 — Backend API:**
```bash
source .venv/bin/activate
python -m uvicorn nexus.api:app --host 0.0.0.0 --port 8000 --reload
```

**Terminal 2 — Frontend:**
```bash
cd frontend
npm run dev
```

Then open http://localhost:5173 in your browser.

## Populating Data

If the database is empty, run the ingestion pipeline to scrape and populate researcher profiles. Each stage can be run independently:

```bash
source .venv/bin/activate

# Scrape faculty from GT CoC directory + fetch papers from Semantic Scholar
python scripts/run_ingestion.py --scrape

# Generate LLM summaries for papers and researchers
python scripts/run_ingestion.py --summarize

# Compute vector embeddings
python scripts/run_ingestion.py --embed
```

> The `--summarize` and `--embed` steps require OpenAI API calls.

## Other Useful Commands

```bash
npm run build       # Production build (from frontend/)
npm run lint        # ESLint (from frontend/)

python scripts/test_search.py      # Test search/matching engine
python scripts/test_agents.py      # Test discovery and researcher agents
python scripts/chat.py             # Interactive agent chat
```
