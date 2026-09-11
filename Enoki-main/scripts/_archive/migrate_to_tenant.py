#!/usr/bin/env python3
"""One-time migration: copy existing research data from the public schema into
a tenant schema (default: tenant_gt) and set up the admin user.

Usage:
    python scripts/migrate_to_tenant.py \
        --slug gt \
        --name "Georgia Tech" \
        --admin-email admin@gatech.edu \
        --admin-password changeme
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__)))))

from sqlalchemy import text
from nexus.db.connection import (
    engine, ensure_pgvector, ensure_public_tables,
    create_tenant_schema, SessionLocal, get_tenant_session,
)
from nexus.db.models import Tenant, User
from nexus.auth import hash_password
from nexus.search.indexing import setup_fts_indexes

TABLES_TO_COPY = [
    "universities",
    "colleges",
    "departments",
    "researchers",
    "papers",
    "researcher_papers",
    "grants",
]


def main():
    parser = argparse.ArgumentParser(description="Migrate public data into a tenant schema")
    parser.add_argument("--slug", default="gt", help="Tenant slug (default: gt)")
    parser.add_argument("--name", default="Georgia Tech", help="Tenant display name")
    parser.add_argument("--admin-email", default="admin@gatech.edu", help="Admin email")
    parser.add_argument("--admin-password", default="changeme", help="Admin password")
    args = parser.parse_args()

    ensure_pgvector()
    ensure_public_tables()

    session = SessionLocal()
    try:
        tenant = session.query(Tenant).filter(Tenant.slug == args.slug).first()
        if not tenant:
            schema = create_tenant_schema(args.slug)
            tenant = Tenant(slug=args.slug, name=args.name, schema_name=schema)
            session.add(tenant)
            session.commit()
            print(f"Created tenant: {args.slug} -> {schema}")
        else:
            schema = tenant.schema_name
            print(f"Tenant '{args.slug}' already exists -> {schema}")

        with engine.connect() as conn:
            for table in TABLES_TO_COPY:
                count = conn.execute(text(f"SELECT count(*) FROM public.{table}")).scalar()
                if count == 0:
                    print(f"  {table}: 0 rows in public, skipping")
                    continue

                dest_count = conn.execute(text(f"SELECT count(*) FROM {schema}.{table}")).scalar()
                if dest_count > 0:
                    print(f"  {table}: {dest_count} rows already in {schema}, skipping")
                    continue

                dest_cols = conn.execute(text(
                    "SELECT column_name FROM information_schema.columns "
                    "WHERE table_schema = :schema AND table_name = :tbl "
                    "ORDER BY ordinal_position"
                ), {"schema": schema, "tbl": table}).fetchall()
                col_list = ", ".join(r[0] for r in dest_cols)

                conn.execute(text(
                    f"INSERT INTO {schema}.{table} ({col_list}) "
                    f"SELECT {col_list} FROM public.{table}"
                ))
                inserted = conn.execute(text(f"SELECT count(*) FROM {schema}.{table}")).scalar()
                print(f"  {table}: copied {inserted} rows to {schema}")

            conn.commit()

        # Reset sequences in a separate transaction per table
        for table in TABLES_TO_COPY:
            with engine.connect() as conn:
                try:
                    seq = conn.execute(text(
                        f"SELECT pg_get_serial_sequence('{schema}.{table}', 'id')"
                    )).scalar()
                    if seq:
                        max_id = conn.execute(text(
                            f"SELECT COALESCE(MAX(id), 0) FROM {schema}.{table}"
                        )).scalar()
                        if max_id and max_id > 0:
                            conn.execute(text(f"SELECT setval('{seq}', :v)"), {"v": max_id})
                            conn.commit()
                except Exception:
                    pass

        ts = get_tenant_session(schema)
        try:
            setup_fts_indexes(ts)
            print("FTS indexes built in tenant schema.")
        finally:
            ts.close()

        existing_user = session.query(User).filter(User.email == args.admin_email).first()
        if existing_user:
            print(f"Admin user '{args.admin_email}' already exists")
        else:
            user = User(
                email=args.admin_email,
                password_hash=hash_password(args.admin_password),
                name="Admin",
                role="admin",
                tenant_id=tenant.id,
            )
            session.add(user)
            session.commit()
            print(f"Created admin user: {args.admin_email}")

    finally:
        session.close()

    print("Migration complete!")


if __name__ == "__main__":
    main()
