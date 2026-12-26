"""Test improved disambiguation on previously problematic names."""
import asyncio
import logging
import sys
import os

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)-8s %(name)s: %(message)s")

import httpx
from nexus.scrapers import semantic_scholar as s2
from nexus.scrapers import dblp


TEST_NAMES = [
    "Polo Chau",      # Should resolve to "Duen Horng Chau" via DBLP alias
    "Ling Liu",        # Should match GT-affiliated CS prof, not dermatologist
    "Jacob Abernethy", # Control: should still work
    "Mark Riedl",      # Control: should still work
]


async def main():
    async with httpx.AsyncClient(timeout=30) as client:
        for name in TEST_NAMES:
            print(f"\n{'='*60}")
            print(f"Resolving: {name}")

            # DBLP step
            alt_names = []
            try:
                dblp_results = await dblp.search_author(name, client)
                dblp_match = dblp.disambiguate_author(dblp_results, name)
                if dblp_match:
                    all_names = dblp.get_all_names(dblp_match)
                    alt_names = [n for n in all_names if n.lower() != name.lower()]
                    print(f"  DBLP: {dblp_match.name} (pid={dblp_match.pid})")
                    if alt_names:
                        print(f"  DBLP alt names: {alt_names}")
                else:
                    print(f"  DBLP: no match")
            except Exception as e:
                print(f"  DBLP: error - {e}")

            await asyncio.sleep(0.5)

            # S2 multi-query step
            candidates = await s2.search_author_multi(name, client, alt_names=alt_names or None)
            print(f"  S2 candidates ({len(candidates)} total):")
            for c in candidates[:5]:
                affil_str = c.affiliations[0] if c.affiliations else "no affil"
                print(f"    {c.name} | papers={c.paper_count} h={c.h_index} | {affil_str}")

            # Disambiguate
            match = s2.disambiguate_author(candidates, name, affiliation_hint="Georgia")
            if not match and alt_names:
                for alt in alt_names:
                    match = s2.disambiguate_author(candidates, alt, affiliation_hint="Georgia")
                    if match:
                        break

            if match:
                affil_str = match.affiliations[0] if match.affiliations else "no affil"
                print(f"  RESULT: {match.name} | S2={match.author_id} | papers={match.paper_count} | {affil_str}")
            else:
                print(f"  RESULT: NO MATCH")

            await asyncio.sleep(1)


if __name__ == "__main__":
    asyncio.run(main())
