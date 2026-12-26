"""FastAPI backend for the Enoki frontend."""

from __future__ import annotations

import json
import logging
import uuid
from typing import Optional

from fastapi import BackgroundTasks, FastAPI, HTTPException, Depends, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel

from nexus.config import LOG_LEVEL, CORS_ORIGINS
from nexus.db.connection import (
    SessionLocal, get_tenant_session, ensure_public_tables, create_tenant_schema,
)
from nexus.db.models import (
    ActivityLog, Researcher, Paper, ResearcherPaper, Department, College,
    Tenant, User,
)
from nexus.search.indexing import setup_fts_indexes
from nexus.search.engine import search as run_search
from nexus.search.retrieval import SearchFilters
from nexus.agent.researcher import ResearcherAgent
from nexus.auth import (
    hash_password, verify_password, create_token,
    get_current_user, require_admin, CurrentUser,
)

logger = logging.getLogger(__name__)

app = FastAPI(title="Enoki API", version="0.2.0")


@app.middleware("http")
async def attach_request_id(request: Request, call_next):
    request.state.request_id = uuid.uuid4().hex[:8]
    response = await call_next(request)
    response.headers["X-Request-ID"] = request.state.request_id
    return response


_origins = [o.strip() for o in CORS_ORIGINS.split(",") if o.strip()]
app.add_middleware(
    CORSMiddleware,
    allow_origins=_origins,
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

_researcher_agents: dict[str, ResearcherAgent] = {}


def _write_activity_log(
    user_id: Optional[int],
    tenant_id: int,
    event_type: str,
    payload: Optional[dict],
    error: Optional[str] = None,
) -> None:
    """Write an activity log entry. Never raises — failures are logged at DEBUG level."""
    try:
        session = SessionLocal()
        session.add(ActivityLog(
            user_id=user_id,
            tenant_id=tenant_id,
            event_type=event_type,
            payload=payload,
            error=error,
        ))
        session.commit()
    except Exception:
        logger.warning("Activity log write failed (non-fatal)", exc_info=True)
    finally:
        session.close()


@app.on_event("startup")
def on_startup():
    level = logging.getLevelName(LOG_LEVEL.upper())
    if not isinstance(level, int):
        level = logging.INFO

    nexus_logger = logging.getLogger("nexus")
    nexus_logger.setLevel(level)
    nexus_logger.propagate = False
    if not nexus_logger.handlers:
        handler = logging.StreamHandler()
        handler.setFormatter(logging.Formatter("%(levelname)-8s %(name)s: %(message)s"))
        nexus_logger.addHandler(handler)

    ensure_public_tables()

    session = SessionLocal()
    try:
        tenants = session.query(Tenant).all()
        for t in tenants:
            ts = get_tenant_session(t.schema_name)
            try:
                setup_fts_indexes(ts)
            finally:
                ts.close()
        logger.info("FTS indexes ready for %d tenant(s).", len(tenants))
    finally:
        session.close()


@app.get("/health")
def health_check():
    return {"status": "ok"}


# ── Request / Response models ────────────────────────────────────────────

class LoginRequest(BaseModel):
    email: str
    password: str

class CreateTenantRequest(BaseModel):
    slug: str
    name: str

class CreateUserRequest(BaseModel):
    email: str
    password: str
    name: str
    role: str = "staff"
    tenant_slug: str

class SearchRequest(BaseModel):
    query: str
    refine_context: Optional[str] = None
    department_filter: Optional[str] = None
    num_results: int = 5

class ChatRequest(BaseModel):
    message: str

class TrackEventRequest(BaseModel):
    event_type: str
    payload: Optional[dict] = None


# ── Auth Endpoints ───────────────────────────────────────────────────────

@app.post("/auth/login")
def login(req: LoginRequest):
    session = SessionLocal()
    try:
        user = session.query(User).filter(User.email == req.email).first()
        if not user or not verify_password(req.password, user.password_hash):
            raise HTTPException(401, "Invalid credentials")
        tenant = session.query(Tenant).get(user.tenant_id)
        token = create_token(user.id, tenant.slug, user.role)
        return {
            "token": token,
            "user": {
                "id": user.id,
                "email": user.email,
                "name": user.name,
                "role": user.role,
                "tenant_slug": tenant.slug,
                "tenant_name": tenant.name,
            },
        }
    finally:
        session.close()


@app.get("/auth/me")
def get_me(user: CurrentUser = Depends(get_current_user)):
    session = SessionLocal()
    try:
        tenant = session.query(Tenant).get(user.tenant_id)
        return {
            "id": user.user_id,
            "email": user.email,
            "name": user.name,
            "role": user.role,
            "tenant_slug": user.tenant_slug,
            "tenant_name": tenant.name if tenant else user.tenant_slug,
        }
    finally:
        session.close()


# ── Admin Endpoints ──────────────────────────────────────────────────────

@app.post("/admin/tenants")
def admin_create_tenant(req: CreateTenantRequest, admin: CurrentUser = Depends(require_admin)):
    session = SessionLocal()
    try:
        existing = session.query(Tenant).filter(Tenant.slug == req.slug).first()
        if existing:
            raise HTTPException(409, f"Tenant '{req.slug}' already exists")

        schema = create_tenant_schema(req.slug)
        tenant = Tenant(slug=req.slug, name=req.name, schema_name=schema)
        session.add(tenant)
        session.commit()

        tenant_session = get_tenant_session(schema)
        try:
            setup_fts_indexes(tenant_session)
        finally:
            tenant_session.close()

        return {"id": tenant.id, "slug": tenant.slug, "schema": schema}
    finally:
        session.close()


@app.get("/admin/tenants")
def admin_list_tenants(admin: CurrentUser = Depends(require_admin)):
    session = SessionLocal()
    try:
        tenants = session.query(Tenant).order_by(Tenant.id).all()
        return [
            {"id": t.id, "slug": t.slug, "name": t.name, "schema": t.schema_name}
            for t in tenants
        ]
    finally:
        session.close()


@app.post("/admin/users")
def admin_create_user(req: CreateUserRequest, admin: CurrentUser = Depends(require_admin)):
    session = SessionLocal()
    try:
        tenant = session.query(Tenant).filter(Tenant.slug == req.tenant_slug).first()
        if not tenant:
            raise HTTPException(404, f"Tenant '{req.tenant_slug}' not found")

        existing = session.query(User).filter(User.email == req.email).first()
        if existing:
            raise HTTPException(409, f"User with email '{req.email}' already exists")

        user = User(
            email=req.email,
            password_hash=hash_password(req.password),
            name=req.name,
            role=req.role,
            tenant_id=tenant.id,
        )
        session.add(user)
        session.commit()
        return {"id": user.id, "email": user.email, "tenant": tenant.slug}
    finally:
        session.close()


# ── Protected API Endpoints ──────────────────────────────────────────────

@app.post("/api/search")
def search_researchers(
    req: SearchRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(get_current_user),
):
    request_id = request.state.request_id
    session = get_tenant_session(user.tenant_schema)
    try:
        query = req.query
        if req.refine_context:
            query = f"{req.refine_context}; specifically: {req.query}"

        filters = SearchFilters()
        if req.department_filter:
            dept = session.query(Department).filter(
                Department.name.ilike(f"%{req.department_filter}%")
            ).first()
            if dept:
                filters.department_id = dept.id

        result = run_search(
            query=query,
            session=session,
            filters=filters,
            retrieval_k=req.num_results * 2,
            rerank_k=req.num_results,
            search_id=request_id,
        )

        matches = []
        for m in result.ranked_matches:
            researcher = session.query(Researcher).get(m.researcher_id)
            dept_name = None
            college_name = None
            if researcher and researcher.department:
                dept_name = researcher.department.name
                if researcher.department.college:
                    college_name = researcher.department.college.name

            paper_count = session.query(ResearcherPaper).filter_by(
                researcher_id=m.researcher_id
            ).count()

            matches.append({
                "researcher_id": m.researcher_id,
                "name": m.name,
                "title": m.title,
                "department": dept_name,
                "college": college_name,
                "relevance_score": m.relevance_score,
                "rationale": m.rationale,
                "matching_points": m.matching_points,
                "keywords": (researcher.research_keywords or [])[:6] if researcher else [],
                "paper_count": paper_count,
                "photo_url": researcher.photo_url if researcher else None,
            })

        logger.info("[SEARCH] request_id=%s user=%s tenant=%s query=%s results=%d",
                    request_id, user.email, user.tenant_slug, req.query, len(matches))

        background_tasks.add_task(_write_activity_log, user.user_id, user.tenant_id, "search", {
            "request_id": request_id,
            "query": req.query,
            "refine_context": req.refine_context,
            "result_count": len(matches),
            "results": [
                {
                    "researcher_id": m["researcher_id"],
                    "name": m["name"],
                    "relevance_score": m["relevance_score"],
                    "rationale": m["rationale"],
                    "matching_points": m["matching_points"],
                }
                for m in matches
            ],
        })

        return {
            "query": req.query,
            "refine_context": req.refine_context,
            "expanded_terms": result.search_terms[:8],
            "matches": matches,
        }
    except HTTPException:
        raise
    except Exception as exc:
        _write_activity_log(user.user_id, user.tenant_id, "search",
                            {"request_id": request_id, "query": req.query},
                            error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        session.close()


@app.get("/api/researchers/{researcher_id}")
def get_researcher(researcher_id: int, user: CurrentUser = Depends(get_current_user)):
    session = get_tenant_session(user.tenant_schema)
    try:
        r = session.query(Researcher).get(researcher_id)
        if not r:
            raise HTTPException(404, "Researcher not found")

        dept_name = college_name = uni_name = None
        if r.department:
            dept_name = r.department.name
            if r.department.college:
                college_name = r.department.college.name
                if r.department.college.university:
                    uni_name = r.department.college.university.name

        paper_count = session.query(ResearcherPaper).filter_by(researcher_id=r.id).count()

        return {
            "id": r.id,
            "name": r.name,
            "title": r.title,
            "email": r.email,
            "department": dept_name,
            "college": college_name,
            "university": uni_name,
            "research_summary": r.research_summary,
            "keywords": r.research_keywords,
            "capability_tags": r.capability_tags,
            "paper_count": paper_count,
            "homepage": r.homepage_url,
            "lab": r.lab_name,
            "photo_url": r.photo_url,
        }
    finally:
        session.close()


@app.get("/api/researchers/{researcher_id}/papers")
def get_researcher_papers(
    researcher_id: int,
    keyword: Optional[str] = None,
    limit: int = 20,
    user: CurrentUser = Depends(get_current_user),
):
    session = get_tenant_session(user.tenant_schema)
    try:
        query = (
            session.query(Paper)
            .join(ResearcherPaper)
            .filter(ResearcherPaper.researcher_id == researcher_id)
        )
        if keyword:
            query = query.filter(
                Paper.title.ilike(f"%{keyword}%")
                | Paper.abstract.ilike(f"%{keyword}%")
                | Paper.llm_summary.ilike(f"%{keyword}%")
            )
        papers = (
            query.order_by(
                Paper.year.desc().nullslast(),
                Paper.citation_count.desc().nullslast(),
            )
            .limit(limit)
            .all()
        )

        return {
            "researcher_id": researcher_id,
            "papers": [
                {
                    "id": p.id,
                    "title": p.title,
                    "year": p.year,
                    "venue": p.venue,
                    "citations": p.citation_count,
                    "abstract": p.abstract,
                    "summary": p.llm_summary,
                    "keywords": p.llm_keywords,
                    "doi": p.doi,
                    "arxiv_id": p.arxiv_id,
                }
                for p in papers
            ],
        }
    finally:
        session.close()


@app.post("/api/researchers/{researcher_id}/chat")
def chat_with_researcher(
    researcher_id: int,
    req: ChatRequest,
    request: Request,
    background_tasks: BackgroundTasks,
    user: CurrentUser = Depends(get_current_user),
):
    request_id = request.state.request_id
    session = get_tenant_session(user.tenant_schema)
    agent_key = f"{user.tenant_slug}:{researcher_id}"
    try:
        if agent_key not in _researcher_agents:
            try:
                _researcher_agents[agent_key] = ResearcherAgent(researcher_id, session)
            except ValueError:
                raise HTTPException(404, "Researcher not found")

        agent = _researcher_agents[agent_key]
        response = agent.chat(req.message, chat_id=request_id)

        logger.info("[CHAT] request_id=%s researcher_id=%d user=%s",
                    request_id, researcher_id, user.email)

        background_tasks.add_task(_write_activity_log, user.user_id, user.tenant_id, "chat_message", {
            "request_id": request_id,
            "researcher_id": researcher_id,
            "message": req.message,
            "response": response,
        })

        return {"response": response}
    except HTTPException:
        raise
    except Exception as exc:
        _write_activity_log(user.user_id, user.tenant_id, "chat_message",
                            {"request_id": request_id, "researcher_id": researcher_id,
                             "message": req.message},
                            error=f"{type(exc).__name__}: {exc}")
        raise
    finally:
        session.close()


@app.post("/api/researchers/{researcher_id}/chat/reset")
def reset_researcher_chat(
    researcher_id: int,
    user: CurrentUser = Depends(get_current_user),
):
    agent_key = f"{user.tenant_slug}:{researcher_id}"
    if agent_key in _researcher_agents:
        del _researcher_agents[agent_key]
    return {"status": "reset"}


@app.post("/api/events")
def track_event(
    req: TrackEventRequest,
    user: CurrentUser = Depends(get_current_user),
):
    """Record a client-side interaction event (clicks, copies, profile views)."""
    _write_activity_log(user.user_id, user.tenant_id, req.event_type, req.payload)
    return {"ok": True}


@app.get("/admin/activity")
def admin_activity(
    tenant_id: Optional[int] = None,
    user_id: Optional[int] = None,
    event_type: Optional[str] = None,
    limit: int = 100,
    offset: int = 0,
    admin: CurrentUser = Depends(require_admin),
):
    """Return paginated activity log entries, optionally filtered."""
    session = SessionLocal()
    try:
        q = session.query(ActivityLog, User.email, Tenant.slug).join(
            User, ActivityLog.user_id == User.id, isouter=True
        ).join(
            Tenant, ActivityLog.tenant_id == Tenant.id
        )
        if tenant_id is not None:
            q = q.filter(ActivityLog.tenant_id == tenant_id)
        if user_id is not None:
            q = q.filter(ActivityLog.user_id == user_id)
        if event_type is not None:
            q = q.filter(ActivityLog.event_type == event_type)

        total = q.count()
        rows = q.order_by(ActivityLog.created_at.desc()).offset(offset).limit(limit).all()

        return {
            "total": total,
            "offset": offset,
            "limit": limit,
            "events": [
                {
                    "id": log.id,
                    "user_email": email,
                    "tenant_slug": slug,
                    "event_type": log.event_type,
                    "payload": log.payload,
                    "error": log.error,
                    "created_at": log.created_at.isoformat(),
                }
                for log, email, slug in rows
            ],
        }
    finally:
        session.close()
