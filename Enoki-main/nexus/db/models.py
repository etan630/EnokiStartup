from datetime import datetime, date
from typing import Dict, List, Optional

from sqlalchemy import (
    String, Text, Integer, Float, Boolean, DateTime, Date,
    ForeignKey, UniqueConstraint, Index, Enum as SAEnum,
)
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship
from pgvector.sqlalchemy import Vector
from nexus.config import EMBEDDING_DIMENSIONS


class Base(DeclarativeBase):
    """Base for tenant-scoped research tables (live inside each tenant schema)."""
    pass


class PublicBase(DeclarativeBase):
    """Base for global tables that live in the public schema."""
    pass


# ── Global / Auth tables (public schema) ────────────────────────────────


class Tenant(PublicBase):
    __tablename__ = "tenants"

    id: Mapped[int] = mapped_column(primary_key=True)
    slug: Mapped[str] = mapped_column(String(64), unique=True)
    name: Mapped[str] = mapped_column(String(256))
    schema_name: Mapped[str] = mapped_column(String(128), unique=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    users: Mapped[List["User"]] = relationship(back_populates="tenant")


class User(PublicBase):
    __tablename__ = "users"

    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(320), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    name: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(SAEnum("admin", "staff", name="user_role", create_type=True), default="staff")
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    tenant: Mapped["Tenant"] = relationship(back_populates="users")


# ── Structural / Organizational ─────────────────────────────────────────


class University(Base):
    __tablename__ = "universities"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(256), unique=True)
    short_name: Mapped[str] = mapped_column(String(64))
    location: Mapped[Optional[str]] = mapped_column(String(256))

    colleges: Mapped[List["College"]] = relationship(back_populates="university")


class College(Base):
    __tablename__ = "colleges"

    id: Mapped[int] = mapped_column(primary_key=True)
    university_id: Mapped[int] = mapped_column(ForeignKey("universities.id"))
    name: Mapped[str] = mapped_column(String(256))

    university: Mapped["University"] = relationship(back_populates="colleges")
    departments: Mapped[List["Department"]] = relationship(back_populates="college")

    __table_args__ = (
        UniqueConstraint("university_id", "name", name="uq_college_uni_name"),
    )


class Department(Base):
    __tablename__ = "departments"

    id: Mapped[int] = mapped_column(primary_key=True)
    college_id: Mapped[int] = mapped_column(ForeignKey("colleges.id"))
    name: Mapped[str] = mapped_column(String(256))

    college: Mapped["College"] = relationship(back_populates="departments")
    researchers: Mapped[List["Researcher"]] = relationship(back_populates="department")

    __table_args__ = (
        UniqueConstraint("college_id", "name", name="uq_dept_college_name"),
    )


# ── Researcher ───────────────────────────────────────────────────────────


class Researcher(Base):
    __tablename__ = "researchers"

    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(256))
    title: Mapped[Optional[str]] = mapped_column(String(256))
    email: Mapped[Optional[str]] = mapped_column(String(256))
    homepage_url: Mapped[Optional[str]] = mapped_column(Text)
    photo_url: Mapped[Optional[str]] = mapped_column(Text)
    lab_name: Mapped[Optional[str]] = mapped_column(String(256))
    department_id: Mapped[Optional[int]] = mapped_column(ForeignKey("departments.id"))

    research_summary: Mapped[Optional[str]] = mapped_column(Text)
    research_keywords: Mapped[Optional[List[str]]] = mapped_column(ARRAY(String))
    capability_tags: Mapped[Optional[List[str]]] = mapped_column(ARRAY(String))

    summary_embedding = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=True)

    semantic_scholar_id: Mapped[Optional[str]] = mapped_column(String(64))
    dblp_pid: Mapped[Optional[str]] = mapped_column(String(256))

    last_updated: Mapped[Optional[datetime]] = mapped_column(DateTime, default=datetime.utcnow)
    sources: Mapped[Optional[Dict]] = mapped_column(JSONB)

    department: Mapped[Optional["Department"]] = relationship(back_populates="researchers")
    paper_links: Mapped[List["ResearcherPaper"]] = relationship(back_populates="researcher")
    grants: Mapped[List["Grant"]] = relationship(back_populates="researcher")

    __table_args__ = (
        Index("ix_researchers_name", "name"),
    )


# ── Paper ────────────────────────────────────────────────────────────────


class Paper(Base):
    __tablename__ = "papers"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[Optional[str]] = mapped_column(Text)
    year: Mapped[Optional[int]] = mapped_column(Integer)
    venue: Mapped[Optional[str]] = mapped_column(String(512))
    citation_count: Mapped[Optional[int]] = mapped_column(Integer)

    semantic_scholar_id: Mapped[Optional[str]] = mapped_column(String(64), unique=True, index=True)
    arxiv_id: Mapped[Optional[str]] = mapped_column(String(64), index=True)
    doi: Mapped[Optional[str]] = mapped_column(String(256), index=True)
    dblp_key: Mapped[Optional[str]] = mapped_column(String(256), index=True)
    source_urls: Mapped[Optional[Dict]] = mapped_column(JSONB)

    llm_summary: Mapped[Optional[str]] = mapped_column(Text)
    llm_keywords: Mapped[Optional[List[str]]] = mapped_column(ARRAY(String))

    embedding = mapped_column(Vector(EMBEDDING_DIMENSIONS), nullable=True)

    ingested_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)
    source: Mapped[Optional[str]] = mapped_column(String(64))

    researcher_links: Mapped[List["ResearcherPaper"]] = relationship(back_populates="paper")


# ── Researcher <-> Paper (many-to-many) ──────────────────────────────────


class ResearcherPaper(Base):
    __tablename__ = "researcher_papers"

    researcher_id: Mapped[int] = mapped_column(ForeignKey("researchers.id"), primary_key=True)
    paper_id: Mapped[int] = mapped_column(ForeignKey("papers.id"), primary_key=True)
    is_primary_author: Mapped[Optional[bool]] = mapped_column(Boolean)

    researcher: Mapped["Researcher"] = relationship(back_populates="paper_links")
    paper: Mapped["Paper"] = relationship(back_populates="researcher_links")


# ── Grant ────────────────────────────────────────────────────────────────


class Grant(Base):
    __tablename__ = "grants"

    id: Mapped[int] = mapped_column(primary_key=True)
    title: Mapped[str] = mapped_column(Text)
    abstract: Mapped[Optional[str]] = mapped_column(Text)
    funder: Mapped[Optional[str]] = mapped_column(String(256))
    amount: Mapped[Optional[float]] = mapped_column(Float)
    start_date: Mapped[Optional[date]] = mapped_column(Date)
    end_date: Mapped[Optional[date]] = mapped_column(Date)
    source_url: Mapped[Optional[str]] = mapped_column(Text)
    researcher_id: Mapped[int] = mapped_column(ForeignKey("researchers.id"))

    researcher: Mapped["Researcher"] = relationship(back_populates="grants")


# ── Activity Logging (public schema) ─────────────────────────────────────────


class ActivityLog(PublicBase):
    __tablename__ = "activity_logs"

    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[Optional[int]] = mapped_column(
        ForeignKey("users.id", ondelete="SET NULL"), nullable=True
    )
    tenant_id: Mapped[int] = mapped_column(ForeignKey("tenants.id"))
    event_type: Mapped[str] = mapped_column(String(64))
    payload: Mapped[Optional[Dict]] = mapped_column(JSONB, nullable=True)
    error: Mapped[Optional[str]] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_activity_logs_user_id", "user_id"),
        Index("ix_activity_logs_tenant_id", "tenant_id"),
        Index("ix_activity_logs_created_at", "created_at"),
        Index("ix_activity_logs_event_type", "event_type"),
    )
