"""Tool definitions and implementations for the agent layer.

Each tool is exposed as an OpenAI function-calling schema and has a
corresponding Python implementation that talks to the DB / search engine.
"""

from __future__ import annotations

import json
import logging
from typing import Any, Optional

from sqlalchemy.orm import Session

from nexus.db.models import Researcher, Paper, ResearcherPaper, Department, College, University
from nexus.search.engine import search as run_search
from nexus.search.retrieval import SearchFilters

logger = logging.getLogger(__name__)

# ── OpenAI function schemas ──────────────────────────────────────────────

DISCOVERY_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_researchers",
            "description": (
                "Search for university researchers whose expertise matches a company's "
                "need. Returns ranked matches with relevance scores and rationale."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Description of the technical capability or research area needed.",
                    },
                    "department_filter": {
                        "type": "string",
                        "description": "Optional department name to filter by (e.g. 'Computer Science').",
                    },
                    "num_results": {
                        "type": "integer",
                        "description": "Number of results to return (default 5, max 10).",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_researcher_profile",
            "description": "Get the full profile of a specific researcher by their ID or name.",
            "parameters": {
                "type": "object",
                "properties": {
                    "researcher_id": {
                        "type": "integer",
                        "description": "Database ID of the researcher.",
                    },
                    "name": {
                        "type": "string",
                        "description": "Name of the researcher (used if ID not provided).",
                    },
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "list_researcher_papers",
            "description": "List publications for a researcher, optionally filtered by keyword.",
            "parameters": {
                "type": "object",
                "properties": {
                    "researcher_id": {
                        "type": "integer",
                        "description": "Database ID of the researcher.",
                    },
                    "keyword": {
                        "type": "string",
                        "description": "Optional keyword to filter papers by title/abstract.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max papers to return (default 10).",
                    },
                },
                "required": ["researcher_id"],
            },
        },
    },
]

RESEARCHER_TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "search_my_papers",
            "description": "Search through this researcher's publications by keyword or topic.",
            "parameters": {
                "type": "object",
                "properties": {
                    "query": {
                        "type": "string",
                        "description": "Keyword or topic to search for in paper titles, abstracts, and summaries.",
                    },
                    "limit": {
                        "type": "integer",
                        "description": "Max papers to return (default 10).",
                    },
                },
                "required": ["query"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "get_paper_details",
            "description": "Get full details of a specific paper by its ID.",
            "parameters": {
                "type": "object",
                "properties": {
                    "paper_id": {
                        "type": "integer",
                        "description": "Database ID of the paper.",
                    },
                },
                "required": ["paper_id"],
            },
        },
    },
]


# ── Tool implementations ─────────────────────────────────────────────────

def exec_search_researchers(
    session: Session, query: str, department_filter: Optional[str] = None, num_results: int = 5
) -> str:
    """Run the full search pipeline and return formatted results."""
    num_results = min(num_results, 10)

    filters = SearchFilters()
    if department_filter:
        dept = session.query(Department).filter(
            Department.name.ilike(f"%{department_filter}%")
        ).first()
        if dept:
            filters.department_id = dept.id

    result = run_search(
        query=query,
        session=session,
        filters=filters,
        retrieval_k=num_results * 2,
        rerank_k=num_results,
    )

    matches = []
    for m in result.ranked_matches:
        matches.append({
            "researcher_id": m.researcher_id,
            "name": m.name,
            "title": m.title,
            "relevance_score": m.relevance_score,
            "rationale": m.rationale,
            "matching_points": m.matching_points,
        })

    return json.dumps({
        "query": query,
        "expanded_to": result.search_terms[:6],
        "matches": matches,
    }, indent=2)


def exec_get_researcher_profile(
    session: Session, researcher_id: Optional[int] = None, name: Optional[str] = None
) -> str:
    """Fetch a researcher's full profile."""
    researcher = None
    if researcher_id:
        researcher = session.query(Researcher).get(researcher_id)
    elif name:
        researcher = session.query(Researcher).filter(
            Researcher.name.ilike(f"%{name}%")
        ).first()

    if not researcher:
        return json.dumps({"error": "Researcher not found"})

    dept_name = college_name = uni_name = None
    if researcher.department:
        dept_name = researcher.department.name
        if researcher.department.college:
            college_name = researcher.department.college.name
            if researcher.department.college.university:
                uni_name = researcher.department.college.university.name

    paper_count = session.query(ResearcherPaper).filter_by(
        researcher_id=researcher.id
    ).count()

    return json.dumps({
        "id": researcher.id,
        "name": researcher.name,
        "title": researcher.title,
        "email": researcher.email,
        "department": dept_name,
        "college": college_name,
        "university": uni_name,
        "research_summary": researcher.research_summary,
        "keywords": researcher.research_keywords,
        "capability_tags": researcher.capability_tags,
        "paper_count": paper_count,
        "homepage": researcher.homepage_url,
        "lab": researcher.lab_name,
    }, indent=2)


def exec_list_researcher_papers(
    session: Session, researcher_id: int, keyword: Optional[str] = None, limit: int = 10
) -> str:
    """List papers for a researcher."""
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
        query
        .order_by(Paper.year.desc().nullslast(), Paper.citation_count.desc().nullslast())
        .limit(limit)
        .all()
    )

    results = []
    for p in papers:
        results.append({
            "paper_id": p.id,
            "title": p.title,
            "year": p.year,
            "venue": p.venue,
            "citations": p.citation_count,
            "summary": p.llm_summary,
        })

    return json.dumps({"papers": results, "total_shown": len(results)}, indent=2)


def exec_search_my_papers(
    session: Session, researcher_id: int, query: str, limit: int = 10
) -> str:
    """Search a specific researcher's papers by keyword."""
    return exec_list_researcher_papers(session, researcher_id, keyword=query, limit=limit)


def exec_get_paper_details(session: Session, paper_id: int) -> str:
    """Get full paper details."""
    paper = session.query(Paper).get(paper_id)
    if not paper:
        return json.dumps({"error": "Paper not found"})

    return json.dumps({
        "id": paper.id,
        "title": paper.title,
        "year": paper.year,
        "venue": paper.venue,
        "citations": paper.citation_count,
        "abstract": paper.abstract,
        "llm_summary": paper.llm_summary,
        "keywords": paper.llm_keywords,
        "doi": paper.doi,
        "arxiv_id": paper.arxiv_id,
    }, indent=2)


# ── Dispatcher ────────────────────────────────────────────────────────────

def dispatch_tool(
    tool_name: str,
    arguments: dict[str, Any],
    session: Session,
    researcher_id: Optional[int] = None,
) -> str:
    """Route a tool call to the correct implementation."""
    if tool_name == "search_researchers":
        return exec_search_researchers(session, **arguments)
    elif tool_name == "get_researcher_profile":
        return exec_get_researcher_profile(session, **arguments)
    elif tool_name == "list_researcher_papers":
        return exec_list_researcher_papers(session, **arguments)
    elif tool_name == "search_my_papers":
        if researcher_id is None:
            return json.dumps({"error": "No researcher context set"})
        return exec_search_my_papers(session, researcher_id, **arguments)
    elif tool_name == "get_paper_details":
        return exec_get_paper_details(session, **arguments)
    else:
        return json.dumps({"error": f"Unknown tool: {tool_name}"})
