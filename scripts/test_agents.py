#!/usr/bin/env python3
"""End-to-end test of the agent layer (non-interactive).

Tests:
1. Discovery agent: search for researchers, get profile, list papers
2. Researcher agent: ask questions about a researcher's work
"""

import sys, os
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging
from nexus.db.connection import SessionLocal
from nexus.search.indexing import setup_fts_indexes
from nexus.agent.discovery import DiscoveryAgent
from nexus.agent.researcher import ResearcherAgent

logging.basicConfig(level=logging.INFO, format="%(levelname)s  %(name)s  %(message)s")

SEPARATOR = "=" * 70


def test_discovery(session):
    print(f"\n{SEPARATOR}")
    print("TEST 1: Discovery Agent")
    print(SEPARATOR)

    agent = DiscoveryAgent(session)

    print("\n--- Turn 1: Initial search ---")
    resp = agent.chat(
        "We're a fintech company looking for researchers who work on "
        "cybersecurity, specifically detecting fraud and phishing attacks "
        "using machine learning."
    )
    print(f"\nNexus: {resp}")

    print("\n--- Turn 2: Follow-up ---")
    resp = agent.chat(
        "Can you tell me more about the top match? What specific papers "
        "do they have related to threat detection?"
    )
    print(f"\nNexus: {resp}")

    return agent


def test_researcher(session):
    print(f"\n{SEPARATOR}")
    print("TEST 2: Researcher Agent")
    print(SEPARATOR)

    from sqlalchemy import text
    row = session.execute(
        text("SELECT id, name FROM researchers WHERE research_summary IS NOT NULL LIMIT 1")
    ).fetchone()
    if not row:
        print("No researchers with summaries found. Skipping.")
        return

    rid, name = row[0], row[1]
    print(f"\nSpawning researcher agent for: {name} (ID {rid})")

    agent = ResearcherAgent(rid, session)

    print("\n--- Turn 1: General question ---")
    resp = agent.chat(
        "Hi, I'm from a tech company working on real-time data processing. "
        "Can you tell me about this researcher's main areas of expertise "
        "and how they might be relevant to our work?"
    )
    print(f"\n{name} Agent: {resp}")

    print("\n--- Turn 2: Specific question ---")
    resp = agent.chat(
        "Do they have any recent papers on machine learning or optimization "
        "that could apply to fraud detection systems?"
    )
    print(f"\n{name} Agent: {resp}")


def main():
    print(SEPARATOR)
    print("Phase 3 – Agent Layer End-to-End Test")
    print(SEPARATOR)

    print("\nSetting up FTS indexes...")
    setup_fts_indexes()

    session = SessionLocal()
    try:
        test_discovery(session)
        test_researcher(session)
    finally:
        session.close()

    print(f"\n{SEPARATOR}")
    print("All agent tests complete.")
    print(SEPARATOR)


if __name__ == "__main__":
    main()
