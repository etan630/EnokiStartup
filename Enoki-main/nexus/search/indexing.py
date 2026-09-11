"""Set up PostgreSQL full-text search indexes for BM25-style retrieval."""

from __future__ import annotations

import logging

from sqlalchemy import text
from nexus.db.connection import engine

logger = logging.getLogger(__name__)

# Schema-only: idempotent, no row locks, safe to run on every startup.
FTS_SETUP_SQL = """
ALTER TABLE researchers ADD COLUMN IF NOT EXISTS fts_doc tsvector;
CREATE INDEX IF NOT EXISTS ix_researchers_fts ON researchers USING gin(fts_doc);

ALTER TABLE papers ADD COLUMN IF NOT EXISTS fts_doc tsvector;
CREATE INDEX IF NOT EXISTS ix_papers_fts ON papers USING gin(fts_doc);
"""

# Data update: run from the ingestion pipeline after embeddings are written,
# not from startup — ingestion owns the table at that point and there is no
# lock contention with other writers.
FTS_UPDATE_SQL = """
UPDATE researchers SET fts_doc =
    setweight(to_tsvector('english', coalesce(name, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(research_summary, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(array_to_string(research_keywords, ' '), '')), 'A') ||
    setweight(to_tsvector('english', coalesce(array_to_string(capability_tags, ' '), '')), 'A');

UPDATE papers SET fts_doc =
    setweight(to_tsvector('english', coalesce(title, '')), 'A') ||
    setweight(to_tsvector('english', coalesce(abstract, '')), 'B') ||
    setweight(to_tsvector('english', coalesce(llm_summary, '')), 'C') ||
    setweight(to_tsvector('english', coalesce(array_to_string(llm_keywords, ' '), '')), 'A');
"""


def setup_fts_indexes(session=None):
    """Create tsvector columns and GIN indexes (schema setup only).

    Safe to call on every startup: all statements are idempotent and acquire
    no row locks. tsvector values are populated separately by update_fts_vectors,
    called from the ingestion pipeline after embeddings are written.
    """
    if session is not None:
        for statement in FTS_SETUP_SQL.strip().split(";"):
            stmt = statement.strip()
            if stmt:
                session.execute(text(stmt))
        session.commit()
    else:
        with engine.connect() as conn:
            for statement in FTS_SETUP_SQL.strip().split(";"):
                stmt = statement.strip()
                if stmt:
                    conn.execute(text(stmt))
            conn.commit()
    logger.info("Full-text search indexes ready.")


def update_fts_vectors(session=None):
    """Recompute tsvector values for all researchers and papers.

    Call this from the ingestion pipeline after the embed stage — not from
    startup — so it runs when data has actually changed and without contending
    with API traffic.
    """
    if session is not None:
        for statement in FTS_UPDATE_SQL.strip().split(";"):
            stmt = statement.strip()
            if stmt:
                session.execute(text(stmt))
        session.commit()
    else:
        with engine.connect() as conn:
            for statement in FTS_UPDATE_SQL.strip().split(";"):
                stmt = statement.strip()
                if stmt:
                    conn.execute(text(stmt))
            conn.commit()
    logger.info("FTS vectors updated.")
