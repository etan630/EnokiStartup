# Enoki MVP TODO

## P0 — Search speed

- [x] **Parallelize reranking** (`nexus/search/reranker.py:rerank`): replace the `for candidate in candidates` loop with `ThreadPoolExecutor` to fire all N gpt-4o calls concurrently. Alone this turns ~12s into ~2s.
<!-- - [ ] **Batch reranking** (alternative/follow-up): put all N candidate profiles into a single LLM call returning a JSON array of scores. Fewer API calls, but needs careful prompting. -->
<!-- - [ ] **Switch query expansion to gpt-4o-mini** (`nexus/search/query_expansion.py:36`): term extraction doesn't need gpt-4o. Pure cost/speed savings with no quality loss. -->

## P0 — Match honesty

- [ ] **Hard-filter low scores** (`nexus/api.py`): don't return matches with `relevance_score < 4`. A 3/10 match currently gets a polished rationale and ends up in the results list.
- [ ] **Update `RERANK_PROMPT`** (`nexus/search/reranker.py:34`): instruct explicit rejection language for weak matches — *"If the score is below 5, the rationale must plainly state the researcher does not work in this area. Do not soften it."* Currently "Be critical" isn't strong enough.

## P1 — Bug fixes

- [ ] **`ResearcherAgent` holds a closed session** (`nexus/api.py:205-213`, `nexus/agent/researcher.py:56`): the agent is initialized with a `session` and cached in `_researcher_agents`, but the session is closed after each request. Subsequent `chat()` calls hit a dead session. Fix: pass a `SessionLocal` factory to the agent and open a fresh session per `chat()` call.
- [ ] **`_researcher_agents` grows unbounded** (`nexus/api.py:33`): add a max size (~100 entries) with LRU eviction.
- [ ] **Deprecated SQLAlchemy `.get()` pattern** (`nexus/api.py:82`, `nexus/search/reranker.py:110`): `session.query(Model).get(id)` is removed in SQLAlchemy 2.0. Replace with `session.get(Model, id)`.

## more aesthetic, useful result cards

- [x] **Professor photos**: fetch and display faculty profile photos wherever possible. Georgia Tech faculty pages and Semantic Scholar both expose photos — add photo URL to the `Researcher` model and attempt to populate during ingestion or on first profile view. Display these photos large on the professor cards
- [x] **Home departments**: include home departments (Mechanical Engineering, etc) after job titles
- [x] **Generate bullet point relevance summaries**: the current text is long-winded and does not convey concisely how their work is useful to industry. Bullet points with large professor photos will convey that the information is visual in nature and easy to digest, improving usability and confidence in matches.
- [x] **Evidence chips on cards**: remove the awkward full-sentence tags in the current result cards

## Frontend lift-up

- [ ] **Concept tags**: display `expanded_terms` from the search response as pill tags below the search bar so users can see how their query was interpreted.
- [ ] **easier access to refined search**: it's not necessary to click a button to even access that text entry interface.
- [ ] **Fix misaligned, rectangular search button in search bar**
<!-- - [ ] **Aesthetic alignment with mockup**: adopt the color palette (warm parchment `#f5f2ec` background, forest green `#2d5a3d` accents, gold `#b07d2e` for grants/awards), typography (Libre Baskerville italic for names/logo, DM Mono for scores and data labels, DM Sans for body), and overall institutional tone from `enoki_prototyping/`. -->
<!-- - [ ] **Match score display**: show score as a prominent number (0-100) in monospace font on each `ResearcherCard`, consistent with the wireframe. -->

## P2 - Search UX Improvements
- [ ] **Clear results on new searches**: show that a new search is being worked on, and the status of that search.
- [ ] **Stream results progressively**: the API currently waits for all N rerank calls to finish before returning. Streaming each result as it resolves would make the UI feel much more responsive even before total latency is reduced.
- [ ] **resize UI elements**: so that results can take up maximal space, rather than the enoki headline

## Debug contact info
- [x] **Add contact information to researcher pages**: on the profile page of each faculty. This isn't showing up for faculty like Frank Dellaert, even though it exists on the CC website (https://www.cc.gatech.edu/people/frank-dellaert)

## Faster, Robust Ingestion
- [ ] **Parallelize ingestion processes**: as much as possible while respecting ratelimits
- [ ] **Report summary statistics & failures**: to provide confidence or understanding of professors whose informations couldn't be found and to guide future improvements on the ingestion pipeline
- [ ] **Towards robust pipelines**: e.g. a queue of professors to index, papers to summarize and embed, etc.

## P2 — Codebase QoL

- [ ] **Expose `skip_rerank` in API**: add `debug_skip_rerank: bool = False` to `SearchRequest` (`nexus/api.py:44`) for faster development iteration.
- [ ] **Add request IDs to logs**: each search touches 10+ log lines across 3 modules with no shared identifier. Thread a short UUID through logs to make debugging easier.
- [ ] **Document `run_ingestion.py` flags**: `--scrape`, `--summarize`, `--embed` are undocumented. Add `--help` text.
- [ ] **Add linter**

## P2 — Data quality

- [ ] **Structured evidence in reranker output**: have the reranker return evidence as `{"type": "paper"|"grant", "title": "...", "year": ...}` so the frontend can render chips with source links rather than plain strings.
- [ ] **Recency weighting in retrieval** (`nexus/search/retrieval.py`): add a small score boost for papers/grants from the past 36 months to align retrieval with the stated design principle.


## Professor CRM: Fragmentation Problem
- [ ] **Sidebar in professor page for custom notes**: allows CE staff to track interactions with professors
- [ ] **Summarize existing work with industry**: scan CVs to display list of existing interactions with industry on a professor's profile

## Searching from Expanded Terms
- [ ] **allow user to click on expanded terms to start a new search from that term**

## P3 — Testing

- [ ] **Migrate scripts to pytest**: consolidate `scripts/test_search.py`, `test_agents.py`, `test_disambig.py`, and `test_pipeline.py` into a proper `tests/` directory with pytest. Each script's sample queries and assertions become parameterized test cases. Add a `pyproject.toml` or `pytest.ini` with config.
