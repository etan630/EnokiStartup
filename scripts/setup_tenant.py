#!/usr/bin/env python3
"""Provision a new tenant (schema + admin user).

Usage:
    python scripts/setup_tenant.py \
        --slug gt \
        --name "Georgia Tech" \
        --admin-email admin@gatech.edu \
        --admin-password changeme
"""

import argparse
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexus.db.connection import (
    ensure_pgvector, ensure_public_tables, create_tenant_schema, SessionLocal,
    get_tenant_session,
)
from nexus.db.models import Tenant, User
from nexus.auth import hash_password
from nexus.search.indexing import setup_fts_indexes


def main():
    parser = argparse.ArgumentParser(description="Provision a new Enoki tenant")
    parser.add_argument("--slug", required=True, help="Short identifier (e.g. gt, mit)")
    parser.add_argument("--name", required=True, help="Display name (e.g. Georgia Tech)")
    parser.add_argument("--admin-email", required=True, help="Admin user email")
    parser.add_argument("--admin-password", required=True, help="Admin user password")
    args = parser.parse_args()

    ensure_pgvector()
    ensure_public_tables()

    session = SessionLocal()
    try:
        existing = session.query(Tenant).filter(Tenant.slug == args.slug).first()
        if existing:
            print(f"Tenant '{args.slug}' already exists (schema={existing.schema_name})")
        else:
            schema = create_tenant_schema(args.slug)
            tenant = Tenant(slug=args.slug, name=args.name, schema_name=schema)
            session.add(tenant)
            session.commit()
            print(f"Created tenant: {args.slug} -> schema {schema}")

            ts = get_tenant_session(schema)
            try:
                setup_fts_indexes(ts)
            finally:
                ts.close()

        tenant = session.query(Tenant).filter(Tenant.slug == args.slug).first()

        existing_user = session.query(User).filter(User.email == args.admin_email).first()
        if existing_user:
            print(f"User '{args.admin_email}' already exists")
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

    print("Done!")


if __name__ == "__main__":
    main()
