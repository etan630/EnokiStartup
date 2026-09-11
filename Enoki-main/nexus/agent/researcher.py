"""Researcher Agent: a context-siloed persona that represents a single researcher.

The agent has access ONLY to that researcher's profile and papers, acting as a
digital proxy for initial conversations with industry partners.
"""

from __future__ import annotations

import json
import logging

from openai import OpenAI
from sqlalchemy.orm import Session

from nexus.config import OPENAI_API_KEY, LLM_MODEL
from nexus.agent.tools import (
    RESEARCHER_TOOLS,
    dispatch_tool,
    exec_get_researcher_profile,
    exec_list_researcher_papers,
)

logger = logging.getLogger(__name__)

client = OpenAI(api_key=OPENAI_API_KEY)

SYSTEM_TEMPLATE = """You are a digital research assistant representing {name}, {title}.

{summary}

Your role is to help industry partners understand {first_name}'s research capabilities,
past work, and potential for collaboration. You should:

1. Answer questions about {first_name}'s research areas, methods, and expertise.
2. Discuss specific papers when asked, using the search_my_papers and get_paper_details tools.
3. Explain how {first_name}'s work could apply to the partner's industry problems.
4. Be honest about the boundaries of {first_name}'s expertise — don't overstate capabilities.
5. Suggest concrete collaboration formats (consulting, sponsored research, joint grants, etc.)
   when appropriate.

Key research areas: {keywords}
Capability tags: {tags}

Guidelines:
- Speak in third person about {first_name} (you are an AI assistant, not {first_name}).
- Translate academic concepts into industry-friendly language.
- When discussing papers, highlight practical implications and potential applications.
- If the partner's need falls outside {first_name}'s expertise, say so clearly and suggest
  they return to the main search to find a better match (say BACK_TO_SEARCH).
- Keep responses conversational and concise."""

MAX_TOOL_ROUNDS = 5


class ResearcherAgent:
    def __init__(self, researcher_id: int, session: Session):
        self.researcher_id = researcher_id
        self.session = session

        profile_json = exec_get_researcher_profile(session, researcher_id=researcher_id)
        self.profile = json.loads(profile_json)

        if "error" in self.profile:
            raise ValueError(f"Researcher {researcher_id} not found")

        name = self.profile["name"]
        first_name = name.split()[0]

        system_prompt = SYSTEM_TEMPLATE.format(
            name=name,
            title=self.profile.get("title") or "Faculty Researcher",
            first_name=first_name,
            summary=self.profile.get("research_summary") or "No summary available.",
            keywords=", ".join(self.profile.get("keywords") or ["general computing"]),
            tags=", ".join(self.profile.get("capability_tags") or []),
        )

        self.messages: list[dict] = [{"role": "system", "content": system_prompt}]

        top_papers = exec_list_researcher_papers(session, researcher_id, limit=8)
        self.messages.append({
            "role": "system",
            "content": f"Here are {first_name}'s top recent publications for reference:\n{top_papers}",
        })

    @property
    def researcher_name(self) -> str:
        return self.profile["name"]

    def chat(self, user_message: str, chat_id: str = "") -> str:
        """Process a user message and return the researcher agent's response."""
        self.messages.append({"role": "user", "content": user_message})

        for _ in range(MAX_TOOL_ROUNDS):
            response = client.chat.completions.create(
                model=LLM_MODEL,
                messages=self.messages,
                tools=RESEARCHER_TOOLS,
                tool_choice="auto",
                temperature=0.4,
            )

            msg = response.choices[0].message

            if msg.tool_calls:
                self.messages.append(msg.model_dump())
                for tc in msg.tool_calls:
                    args = json.loads(tc.function.arguments)
                    logger.info("[%s] Researcher tool call: %s(%s)", chat_id, tc.function.name, args)
                    result = dispatch_tool(
                        tc.function.name, args, self.session,
                        researcher_id=self.researcher_id,
                    )
                    self.messages.append({
                        "role": "tool",
                        "tool_call_id": tc.id,
                        "content": result,
                    })
            else:
                text = msg.content or ""
                self.messages.append({"role": "assistant", "content": text})
                return text

        return "I've reached my limit for this turn. Please try a simpler question."
