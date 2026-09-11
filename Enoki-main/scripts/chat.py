#!/usr/bin/env python3
"""Interactive CLI chat for the Nexus research matchmaking system.

Supports two modes:
  1. Discovery mode  – find researchers matching a company's needs
  2. Researcher mode – deep-dive into a specific researcher's work

Commands:
  /search             – switch to discovery mode
  /talk <id>          – switch to researcher agent for given researcher ID
  /profile <id>       – show a researcher's full profile
  /papers <id> [kw]   – list a researcher's papers (optional keyword filter)
  /help               – show this help
  /quit               – exit
"""

import sys, os, re

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import logging

from nexus.db.connection import SessionLocal
from nexus.search.indexing import setup_fts_indexes
from nexus.agent.discovery import DiscoveryAgent
from nexus.agent.researcher import ResearcherAgent
from nexus.agent.tools import exec_get_researcher_profile, exec_list_researcher_papers

logging.basicConfig(
    level=logging.WARNING,
    format="%(levelname)s  %(name)s  %(message)s",
)

BLUE = "\033[94m"
GREEN = "\033[92m"
YELLOW = "\033[93m"
CYAN = "\033[96m"
DIM = "\033[2m"
RESET = "\033[0m"
BOLD = "\033[1m"


def print_header():
    print(f"""
{BOLD}{CYAN}╔══════════════════════════════════════════════════════════════╗
║                    NEXUS Research Matchmaker                 ║
║         Connecting Industry Needs to Academic Expertise      ║
╚══════════════════════════════════════════════════════════════╝{RESET}

{DIM}Commands:  /search  /talk <id>  /profile <id>  /papers <id>  /help  /quit{RESET}
""")


def print_help():
    print(f"""
{BOLD}Available commands:{RESET}
  {YELLOW}/search{RESET}            Switch to discovery mode (find researchers)
  {YELLOW}/talk <id>{RESET}         Start a conversation with a researcher's agent
  {YELLOW}/profile <id>{RESET}      View a researcher's full profile
  {YELLOW}/papers <id> [kw]{RESET}  List a researcher's papers (optional keyword)
  {YELLOW}/help{RESET}              Show this help
  {YELLOW}/quit{RESET}              Exit

{DIM}In discovery mode, just type your query naturally.
In researcher mode, ask questions about their work.{RESET}
""")


def show_profile(session, researcher_id):
    import json
    raw = exec_get_researcher_profile(session, researcher_id=researcher_id)
    data = json.loads(raw)
    if "error" in data:
        print(f"  {data['error']}")
        return
    print(f"\n  {BOLD}{data['name']}{RESET}")
    print(f"  {data.get('title', '')}")
    if data.get('department'):
        print(f"  {data['department']}, {data.get('college', '')}, {data.get('university', '')}")
    if data.get('email'):
        print(f"  Email: {data['email']}")
    if data.get('homepage'):
        print(f"  Homepage: {data['homepage']}")
    print(f"  Papers in DB: {data.get('paper_count', 0)}")
    if data.get('keywords'):
        print(f"  Keywords: {', '.join(data['keywords'][:8])}")
    if data.get('capability_tags'):
        print(f"  Capabilities: {', '.join(data['capability_tags'][:8])}")
    if data.get('research_summary'):
        summary = data['research_summary']
        if len(summary) > 400:
            summary = summary[:400] + "..."
        print(f"\n  {DIM}{summary}{RESET}")
    print()


def show_papers(session, researcher_id, keyword=None):
    import json
    raw = exec_list_researcher_papers(session, researcher_id, keyword=keyword, limit=10)
    data = json.loads(raw)
    papers = data.get("papers", [])
    if not papers:
        print("  No papers found.")
        return
    print()
    for p in papers:
        cite = f" ({p['citations']} citations)" if p.get('citations') else ""
        print(f"  {DIM}[{p.get('year', '?')}]{RESET} {p['title']}{cite}")
        print(f"       {DIM}ID: {p['paper_id']}{RESET}")
        if p.get("summary"):
            s = p["summary"]
            if len(s) > 150:
                s = s[:150] + "..."
            print(f"       {DIM}{s}{RESET}")
    print()


def main():
    print_header()

    print(f"{DIM}Initializing full-text search indexes...{RESET}")
    setup_fts_indexes()
    print(f"{DIM}Ready.{RESET}\n")

    session = SessionLocal()
    discovery = DiscoveryAgent(session)
    researcher_agent = None
    mode = "discovery"

    print(f"{GREEN}[Discovery Mode]{RESET} Describe what research expertise you're looking for.\n")

    try:
        while True:
            if mode == "discovery":
                prompt = f"{BLUE}You > {RESET}"
            else:
                name = researcher_agent.researcher_name if researcher_agent else "?"
                prompt = f"{CYAN}You ({name}) > {RESET}"

            try:
                user_input = input(prompt).strip()
            except (EOFError, KeyboardInterrupt):
                print("\nGoodbye!")
                break

            if not user_input:
                continue

            # Handle commands
            if user_input.lower() == "/quit":
                print("Goodbye!")
                break

            if user_input.lower() == "/help":
                print_help()
                continue

            if user_input.lower() == "/search":
                mode = "discovery"
                discovery = DiscoveryAgent(session)
                researcher_agent = None
                print(f"\n{GREEN}[Discovery Mode]{RESET} Describe what you're looking for.\n")
                continue

            talk_match = re.match(r"/talk\s+(\d+)", user_input)
            if talk_match:
                rid = int(talk_match.group(1))
                try:
                    researcher_agent = ResearcherAgent(rid, session)
                    mode = "researcher"
                    print(f"\n{CYAN}[Researcher Mode: {researcher_agent.researcher_name}]{RESET}")
                    print(f"Ask questions about their research. Type /search to go back.\n")
                except ValueError as e:
                    print(f"  Error: {e}")
                continue

            profile_match = re.match(r"/profile\s+(\d+)", user_input)
            if profile_match:
                show_profile(session, int(profile_match.group(1)))
                continue

            papers_match = re.match(r"/papers\s+(\d+)\s*(.*)", user_input)
            if papers_match:
                rid = int(papers_match.group(1))
                kw = papers_match.group(2).strip() or None
                show_papers(session, rid, kw)
                continue

            # Regular chat
            if mode == "discovery":
                print(f"\n{DIM}Searching...{RESET}")
                response = discovery.chat(user_input)

                switch_match = re.search(r"SWITCH_TO_RESEARCHER:(\d+)", response)
                if switch_match:
                    rid = int(switch_match.group(1))
                    response = response.replace(switch_match.group(0), "").strip()
                    if response:
                        print(f"\n{GREEN}Nexus:{RESET} {response}\n")
                    try:
                        researcher_agent = ResearcherAgent(rid, session)
                        mode = "researcher"
                        print(f"{CYAN}[Switched to Researcher Mode: {researcher_agent.researcher_name}]{RESET}\n")
                    except ValueError as e:
                        print(f"  Could not switch: {e}")
                else:
                    print(f"\n{GREEN}Nexus:{RESET} {response}\n")

            elif mode == "researcher" and researcher_agent:
                if "BACK_TO_SEARCH" in user_input.upper():
                    mode = "discovery"
                    discovery = DiscoveryAgent(session)
                    researcher_agent = None
                    print(f"\n{GREEN}[Discovery Mode]{RESET} Describe what you're looking for.\n")
                    continue

                response = researcher_agent.chat(user_input)

                if "BACK_TO_SEARCH" in response:
                    response = response.replace("BACK_TO_SEARCH", "").strip()
                    if response:
                        print(f"\n{CYAN}{researcher_agent.researcher_name} Agent:{RESET} {response}\n")
                    mode = "discovery"
                    discovery = DiscoveryAgent(session)
                    researcher_agent = None
                    print(f"{GREEN}[Switched to Discovery Mode]{RESET}\n")
                else:
                    print(f"\n{CYAN}{researcher_agent.researcher_name} Agent:{RESET} {response}\n")

    finally:
        session.close()


if __name__ == "__main__":
    main()
