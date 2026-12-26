# frontend — UI Architecture

React + TypeScript + Vite. The Vite dev server proxies `/api/*` to `http://localhost:8000`, so frontend and backend run on separate ports in development.

## Key Files

- `src/App.tsx` — Root component; owns search state, selected researcher, and loading state
- `src/lib/api.ts` — All API calls to the backend
- `src/lib/types.ts` — Shared TypeScript types
- `src/components/` — `SearchBar`, `ResearcherCard`, `ResearcherModal` (includes the chat UI)
