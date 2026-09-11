"""Clear all researcher and paper data from the database."""
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from nexus.db.connection import get_session
from nexus.db.models import ResearcherPaper, Paper, Researcher

session = get_session()
rp = session.query(ResearcherPaper).delete()
p = session.query(Paper).delete()
r = session.query(Researcher).delete()
session.commit()
print(f"Deleted {r} researchers, {p} papers, {rp} links.")
session.close()
