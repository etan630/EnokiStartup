# agent — Agents

Two agents with distinct roles:

- **Discovery agent** (`discovery.py`) — Multi-turn conversational search; maintains context across turns to refine results
- **Researcher agent** (`researcher.py`) — Per-researcher Q&A; answers questions about a specific faculty member using their indexed data; instances are cached in-memory in the API process

## Files

- `discovery.py` — Discovery agent implementation
- `researcher.py` — Researcher agent implementation
- `tools.py` — Shared tool definitions available to both agents
