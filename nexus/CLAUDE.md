# nexus — Backend

## Key Files

- `api.py` — FastAPI app: all HTTP endpoints, CORS, middleware, startup hooks
- `config.py` — env var config; model constants (`gpt-4o`, `text-embedding-3-small`, 1536 dims)
- `db/models.py` — SQLAlchemy ORM: University → College → Department → Researcher; Paper; Grant; ResearcherPaper (join)
- `db/connection.py` — engine, `SessionLocal`, `get_tenant_session(schema)`

## Activity Logging

All user interactions are recorded to the `activity_logs` table (public schema).

- **Server-side** (search, chat): call `_write_activity_log(user_id, tenant_id, event_type, payload)` via `BackgroundTasks` on success; call synchronously in `except Exception` on failure. Never catch `HTTPException`. The `error` argument stores `"ExceptionClass: message"`.
- **Client-side** (clicks, copies, suggestion use): call `trackEvent(eventType, payload)` from `frontend/src/lib/api.ts`. Posts to `POST /api/events` with `keepalive: true`, swallows all errors. Current event types: `researcher_view`, `paper_link_click`, `contact_click`, `contact_copy`, `suggestion_click`.
- **Request correlation**: middleware in `api.py` attaches a `request_id` (8-char hex) to every request. Include it in server-side event payloads and pass as `search_id` into `search()` so CloudWatch log lines can be found from an activity log row.

**Sensitivity:** `activity_logs` contains search queries and chat messages that may include company names and deal context. Treat as internal-confidential.
