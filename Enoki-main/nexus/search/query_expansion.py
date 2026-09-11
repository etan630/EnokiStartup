"""LLM-based query expansion: translate industry language to academic terms."""

from __future__ import annotations

import json
import logging
import time

from openai import OpenAI
from tenacity import retry, stop_after_attempt, wait_exponential

from nexus.config import OPENAI_API_KEY, LLM_MODEL_FAST, EMBEDDING_MODEL, TRACE

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)

EXPANSION_PROMPT = """You are an expert at translating between industry and academic terminology.

Given an industry query describing a company's research needs, produce a JSON object with:
- "expanded_query": A rewritten version of the query using academic/research terminology
  that would appear in CS publications. Include both the original terms and academic equivalents.
- "search_terms": A list of 8-12 individual search terms mixing industry and academic
  vocabulary that would help find relevant researchers and papers.

Example:
  Input: "We need someone who can help us build faster battery charging systems"
  Output: {
    "expanded_query": "fast charging battery systems electrochemical optimization solid-state electrolyte rapid charge protocols battery management systems power electronics",
    "search_terms": ["fast charging", "battery management systems", "electrochemical optimization", "solid-state electrolyte", "rapid charge protocols", "power electronics", "energy storage", "lithium-ion"]
  }

Return ONLY valid JSON, no markdown fences."""


@retry(stop=stop_after_attempt(3), wait=wait_exponential(min=2, max=15))
def expand_query(query: str, search_id: str = "") -> dict:
    """Expand an industry query into academic search terms."""
    t0 = time.perf_counter()
    resp = client.chat.completions.create(
        model=LLM_MODEL_FAST,
        messages=[
            {"role": "system", "content": EXPANSION_PROMPT},
            {"role": "user", "content": query},
        ],
        temperature=0.3,
        max_tokens=400,
    )
    logger.log(TRACE, f"[{search_id}] [expand_query] LLM call: {time.perf_counter() - t0:.2f}s")
    raw = resp.choices[0].message.content.strip()
    raw = raw.removeprefix("```json").removesuffix("```").strip()
    return json.loads(raw)


def get_query_embedding(text: str, search_id: str = "") -> list[float]:
    """Compute an embedding vector for a query string."""
    t0 = time.perf_counter()
    resp = client.embeddings.create(model=EMBEDDING_MODEL, input=[text])
    logger.log(TRACE, f"[{search_id}] [get_query_embedding] embed call: {time.perf_counter() - t0:.2f}s")
    return resp.data[0].embedding
