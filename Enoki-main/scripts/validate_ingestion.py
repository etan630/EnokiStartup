"""Validate that the database has summaries and embeddings for all ingested researchers.

Usage:
    # locally (requires DATABASE_URL in env or .env):
    python scripts/validate_ingestion.py --tenant gt

    # against production via ECS:
    ./deploy/run-remote.sh validate --tenant gt
"""

from __future__ import annotations

import argparse
import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from sqlalchemy import text
from nexus.db.connection import get_session, get_tenant_session, SessionLocal
from nexus.db.models import Tenant, Researcher, Paper, ResearcherPaper

PASS = "[OK]  "
WARN = "[WARN]"
FAIL = "[FAIL]"


def _resolve_session(tenant_slug: str | None):
    if not tenant_slug:
        return get_session(), "public"

    lookup = SessionLocal()
    try:
        tenant = lookup.query(Tenant).filter(Tenant.slug == tenant_slug).first()
        if not tenant:
            print(f"ERROR: Tenant '{tenant_slug}' not found.", file=sys.stderr)
            sys.exit(1)
        schema = tenant.schema_name
    finally:
        lookup.close()

    return get_tenant_session(schema), schema


def _paper_count(session, researcher_id: int) -> int:
    return (
        session.query(ResearcherPaper)
        .filter(ResearcherPaper.researcher_id == researcher_id)
        .count()
    )


def validate(tenant_slug: str | None):
    session, schema = _resolve_session(tenant_slug)
    print(f"\n=== Enoki ingestion validation  (schema: {schema}) ===\n")

    has_failures = False

    try:
        # ── Researcher stats ─────────────────────────────────────────────
        total_researchers = session.query(Researcher).count()
        enriched_count = session.query(Researcher).filter(
            Researcher.semantic_scholar_id.isnot(None)
        ).count()
        summarized = session.query(Researcher).filter(
            Researcher.research_summary.isnot(None)
        ).count()
        embedded = session.query(Researcher).filter(
            Researcher.summary_embedding.isnot(None)
        ).count()

        # Split stubs by paper count: 0 papers = likely enrichment failure
        all_stubs: list[Researcher] = (
            session.query(Researcher)
            .filter(Researcher.semantic_scholar_id.is_(None))
            .order_by(Researcher.name)
            .all()
        )
        stubs_no_papers = [r for r in all_stubs if _paper_count(session, r.id) == 0]
        stubs_with_papers = [r for r in all_stubs if _paper_count(session, r.id) > 0]

        print("Researchers")
        print(f"  Total ingested       : {total_researchers}")
        print(
            f"  Enriched (S2 id)     : {enriched_count} / {total_researchers}  "
            + (PASS if enriched_count == total_researchers else WARN)
        )
        if stubs_with_papers:
            print(
                f"  Stubs (no S2, has papers)  : {len(stubs_with_papers)}  {WARN}"
                "  (likely no S2 profile — review manually)"
            )
        if stubs_no_papers:
            print(
                f"  Stubs (no S2, no papers)   : {len(stubs_no_papers)}  {FAIL}"
                "  (enrichment likely failed)"
            )
            has_failures = True

        print(
            f"  Have summary         : {summarized} / {total_researchers}  "
            + (PASS if summarized == total_researchers else WARN)
        )
        print(
            f"  Have embedding       : {embedded} / {total_researchers}  "
            + (PASS if embedded == total_researchers else WARN)
        )

        # Enriched researchers (have S2 ID) with 0 papers — paper fetch likely failed
        enriched_no_papers: list[Researcher] = [
            r for r in session.query(Researcher)
            .filter(Researcher.semantic_scholar_id.isnot(None))
            .order_by(Researcher.name)
            .all()
            if _paper_count(session, r.id) == 0
        ]
        if enriched_no_papers:
            print(
                f"  Enriched, no papers      : {len(enriched_no_papers)}  {WARN}"
                "  (paper fetch may have failed — re-run scrape)"
            )

        if stubs_no_papers:
            print(f"\n  {FAIL} Stubs without papers — enrichment likely failed ({len(stubs_no_papers)}):")
            for r in stubs_no_papers:
                label = f"{r.name} ({r.title})" if r.title else r.name
                print(f"    - {label}")
            print("  Re-run scrape to retry enrichment:")
            slug_arg = f" --tenant {tenant_slug}" if tenant_slug else ""
            print(f"      ./deploy/run-remote.sh ingest{slug_arg} --scrape")

        if stubs_with_papers:
            print(f"\n  {WARN} Stubs with papers but no S2 id ({len(stubs_with_papers)}):")
            for r in stubs_with_papers:
                pc = _paper_count(session, r.id)
                label = f"{r.name} ({r.title})" if r.title else r.name
                print(f"    - {label:<50}  [{pc} papers]")

        # Researchers missing summary (that have papers — stubs are expected to lack summaries)
        missing_summary: list[Researcher] = (
            session.query(Researcher)
            .filter(Researcher.research_summary.is_(None))
            .order_by(Researcher.name)
            .all()
        )
        # Only flag non-stub researchers missing a summary
        missing_summary_enriched = [
            r for r in missing_summary if r.semantic_scholar_id is not None
        ]

        missing_embedding: list[Researcher] = (
            session.query(Researcher)
            .filter(
                Researcher.research_summary.isnot(None),
                Researcher.summary_embedding.is_(None),
            )
            .order_by(Researcher.name)
            .all()
        )

        if missing_summary_enriched:
            print(f"\n  {FAIL} Enriched researchers without a summary ({len(missing_summary_enriched)}):")
            for r in missing_summary_enriched:
                pc = _paper_count(session, r.id)
                s2_id = r.semantic_scholar_id or "no-s2"
                print(f"    - {r.name:<40}  {s2_id:<20}  [{pc} papers]")
            has_failures = True

        if missing_embedding:
            print(f"\n  {FAIL} Researchers with summary but no embedding ({len(missing_embedding)}):")
            for r in missing_embedding:
                print(f"    - {r.name}")
            has_failures = True

        # ── Paper stats ──────────────────────────────────────────────────
        total_papers = session.query(Paper).count()
        with_abstract = session.query(Paper).filter(Paper.abstract.isnot(None)).count()
        with_summary = session.query(Paper).filter(Paper.llm_summary.isnot(None)).count()
        eligible_embed = session.query(Paper).filter(
            (Paper.abstract.isnot(None)) | (Paper.llm_summary.isnot(None))
        ).count()
        with_embedding = session.query(Paper).filter(Paper.embedding.isnot(None)).count()

        missing_paper_summary = session.query(Paper).filter(
            Paper.llm_summary.is_(None),
            Paper.abstract.isnot(None),
        ).count()
        missing_paper_embed = session.query(Paper).filter(
            Paper.embedding.is_(None),
            (Paper.abstract.isnot(None)) | (Paper.llm_summary.isnot(None)),
        ).count()

        print(f"\nPapers")
        print(f"  Total ingested        : {total_papers}")
        print(f"  Have abstract         : {with_abstract}")
        print(
            f"  Have LLM summary      : {with_summary} / {with_abstract} eligible  "
            + (PASS if missing_paper_summary == 0 else WARN)
        )
        print(
            f"  Have embedding        : {with_embedding} / {eligible_embed} eligible  "
            + (PASS if missing_paper_embed == 0 else WARN)
        )

        slug_arg = f" --tenant {tenant_slug}" if tenant_slug else ""
        if missing_paper_summary:
            print(f"\n  {FAIL} {missing_paper_summary} papers have an abstract but no LLM summary.")
            print(f"      Run:  ./deploy/run-remote.sh ingest{slug_arg} --summarize")
            has_failures = True

        if missing_paper_embed:
            print(f"\n  {FAIL} {missing_paper_embed} papers are eligible for embedding but have none.")
            print(f"      Run:  ./deploy/run-remote.sh ingest{slug_arg} --embed")
            has_failures = True

        # ── Search readiness ─────────────────────────────────────────────
        search_ready = session.query(Researcher).filter(
            Researcher.research_summary.isnot(None),
            Researcher.summary_embedding.isnot(None),
        ).count()

        print(f"\nSearch readiness")
        pct = 100 * search_ready // total_researchers if total_researchers else 0
        icon = PASS if search_ready == total_researchers else (WARN if pct >= 90 else FAIL)
        print(f"  Search-ready researchers : {search_ready} / {total_researchers}  ({pct}%)  {icon}")

        if search_ready == total_researchers:
            print("\n  All researchers are indexed and search-ready.")
        else:
            gap = total_researchers - search_ready
            print(f"\n  {gap} researcher(s) will not appear in search results.")
            if stubs_no_papers or enriched_no_papers:
                print(f"  To fix stubs/missing papers: ./deploy/run-remote.sh ingest{slug_arg} --scrape")
            if missing_summary_enriched:
                print(f"  To fix summaries:  ./deploy/run-remote.sh ingest{slug_arg} --summarize")
            if missing_embedding:
                print(f"  To fix embeddings: ./deploy/run-remote.sh ingest{slug_arg} --embed")

        print()

    finally:
        session.close()

    sys.exit(1 if has_failures else 0)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Validate ingestion completeness")
    parser.add_argument("--tenant", type=str, default=None,
                        help="Tenant slug (e.g. gt). Omit for public schema.")
    args = parser.parse_args()
    validate(args.tenant)
