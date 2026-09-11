import logging

from sqlalchemy import create_engine, text, event
from sqlalchemy.orm import sessionmaker, Session
from nexus.config import DATABASE_URL
from nexus.db.models import Base, PublicBase

logger = logging.getLogger(__name__)

engine = create_engine(DATABASE_URL, echo=False)
SessionLocal = sessionmaker(bind=engine)


def get_session() -> Session:
    return SessionLocal()


def get_tenant_session(schema_name: str) -> Session:
    """Return a session whose search_path is pinned to the given tenant schema."""
    session = SessionLocal()
    session.execute(text(f"SET search_path TO {schema_name}, public"))
    return session


def ensure_pgvector():
    """Create the pgvector extension if it doesn't exist."""
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.commit()


def ensure_public_tables():
    """Create all public-schema tables (tenants, users, activity_logs) if missing."""
    import nexus.db.models  # noqa: F401 — registers all PublicBase models with metadata
    PublicBase.metadata.create_all(engine)


def create_tenant_schema(slug: str) -> str:
    """Provision a new tenant schema with all research tables.

    Returns the schema name (``tenant_{slug}``).
    """
    schema = f"tenant_{slug}"
    with engine.connect() as conn:
        conn.execute(text("CREATE EXTENSION IF NOT EXISTS vector"))
        conn.execute(text(f"CREATE SCHEMA IF NOT EXISTS {schema}"))
        conn.commit()

    tenant_engine = engine.execution_options(
        schema_translate_map={None: schema}
    )
    Base.metadata.create_all(tenant_engine)
    logger.info("Created tenant schema: %s", schema)
    return schema
