"""Initialize the database: create tables and seed the GT structural hierarchy."""

import sys
import os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexus.db.connection import engine, ensure_pgvector, get_session
from nexus.db.models import Base, University, College, Department


def create_tables():
    ensure_pgvector()
    Base.metadata.create_all(engine)
    print("Tables created.")


def seed_gt_structure():
    """Seed Georgia Tech > College of Computing > departments."""
    session = get_session()
    try:
        existing = session.query(University).filter_by(short_name="Georgia Tech").first()
        if existing:
            print("GT structure already seeded.")
            return

        gt = University(
            name="Georgia Institute of Technology",
            short_name="Georgia Tech",
            location="Atlanta, GA",
        )
        session.add(gt)
        session.flush()

        coc = College(name="College of Computing", university_id=gt.id)
        session.add(coc)
        session.flush()

        dept_names = [
            "School of Computer Science",
            "School of Computational Science and Engineering",
            "School of Cybersecurity and Privacy",
            "School of Interactive Computing",
        ]
        for name in dept_names:
            session.add(Department(name=name, college_id=coc.id))

        session.commit()
        print(f"Seeded GT with {len(dept_names)} departments under CoC.")
    except Exception:
        session.rollback()
        raise
    finally:
        session.close()


if __name__ == "__main__":
    create_tables()
    seed_gt_structure()
