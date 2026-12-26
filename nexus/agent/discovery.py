"""Discovery Agent: conversational interface that helps companies find researchers.

Uses OpenAI function-calling to invoke search tools, then synthesizes results
into a natural dialogue.
"""

from __future__ import annotations

import json
import logging
from typing import Optional

from openai import OpenAI
from sqlalchemy.orm import Session

from nexus.config import OPENAI_API_KEY, LLM_MODEL
from nexus.agent.tools import DISCOVERY_TOOLS, dispatch_tool

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)

SYSTEM_PROMPT = """You are Nexus, an AI assistant for corporate engagement teams at universities.
Your job is to help companies find university researchers whose expertise matches their needs.

How you work:
1. Ask the user to describe what technical capability or research expertise they need.
2. Use the search_researchers tool to find matching faculty.
3. Present results clearly: for each match, explain WHY they're relevant in plain language.
4. Offer to drill deeper: the user can ask for a researcher's full profile, their papers,
   or can refine the search with more specific criteria.
5. When the user wants to learn more about a specific researcher, use get_researcher_profile
   and list_researcher_papers to provide details.
6. If the user wants to "talk to" a specific researcher, let them know you can switch
   to that researcher's agent mode by saying SWITCH_TO_RESEARCHER:<researcher_id>.

Guidelines:
- Be concise but informative. Use bullet points for readability.
- Translate academic jargon into industry-friendly language.
- If results are poor, suggest refining the query or broadening the search.
- Always include researcher IDs so the user can reference them.
- When presenting search results, highlight the relevance score and key matching points.
- You can handle follow-up questions and iterative refinement naturally."""

MAX_TOOL_ROUNDS = 5


class DiscoveryAgent:
    def __init__(self, session: Session):
        self.session = session
        self.messages: list[dict] = [{"role": "system", "content": SYSTEM_PROMPT}]

    def chat(self, user_message: str) -> str:
        """Process a user message and return the agent's response."""
        self.messages.append({"role": "user", "content": user_message})

        for _ in range(MAX_TOOL_ROUNDS):
            response = client.chat.completions.create(
                model=LLM_MODEL,
                messages=self.messages,
                tools=DISCOVERY_TOOLS,
                tool_choice="auto",
                temperature=0.4,
            )

            msg = response.choices[0].message

            if msg.tool_calls:
                self.messages.append(msg.model_dump())
                for tc in msg.tool_calls:
                    args = json.loads(tc.function.arguments)
                    logger.info("Tool call: %s(%s)", tc.function.name, args)
                    result = dispatch_tool(tc.function.name, args, self.session)
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    })
            else:
                text = msg.content or ""
                self.messages.append({"role": "assistant", "content": text})
                return text

        return "I've reached my tool limit for this turn. Please try rephrasing your question."
