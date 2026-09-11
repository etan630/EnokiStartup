import { useState, useRef, useEffect } from "react";

interface Props {
  onSearch: (query: string) => void;
  onRefine: (refinement: string) => void;
  isLoading: boolean;
  hasResults: boolean;
  currentQuery: string;
}

export default function SearchBar({
  onSearch,
  onRefine,
  isLoading,
  hasResults,
  currentQuery,
}: Props) {
  const [query, setQuery] = useState("");
  const [refinement, setRefinement] = useState("");
  const [showRefine, setShowRefine] = useState(false);
  const inputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    inputRef.current?.focus();
  }, []);

  const handleSearch = (e: React.FormEvent) => {
    e.preventDefault();
    if (query.trim()) {
      onSearch(query.trim());
      setShowRefine(false);
      setRefinement("");
    }
  };

  const handleRefine = (e: React.FormEvent) => {
    e.preventDefault();
    if (refinement.trim()) {
      onRefine(refinement.trim());
      setRefinement("");
    }
  };

  return (
    <div className="w-full max-w-4xl mx-auto">
      <form onSubmit={handleSearch} className="relative">
        <div className="flex items-center bg-white rounded-2xl shadow-lg border border-slate-200 overflow-hidden transition-shadow focus-within:shadow-xl focus-within:border-enoki-300">
          <div className="pl-5 text-slate-400">
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
            </svg>
          </div>
          <input
            ref={inputRef}
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="Describe the research expertise you're looking for..."
            className="flex-1 px-4 py-4 text-lg text-slate-800 placeholder-slate-400 outline-none bg-transparent"
          />
          <button
            type="submit"
            disabled={isLoading || !query.trim()}
            className="px-6 py-4 bg-enoki-500 text-white font-medium hover:bg-enoki-600 disabled:bg-slate-300 disabled:cursor-not-allowed transition-colors"
          >
            {isLoading ? (
              <svg className="w-5 h-5 animate-spin" viewBox="0 0 24 24">
                <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
                <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
              </svg>
            ) : (
              "Search"
            )}
          </button>
        </div>
      </form>

      {hasResults && (
        <div className="mt-3 flex items-center gap-2">
          {!showRefine ? (
            <button
              onClick={() => setShowRefine(true)}
              className="text-sm text-enoki-600 hover:text-enoki-700 flex items-center gap-1 px-3 py-1.5 rounded-full border border-enoki-200 hover:border-enoki-300 bg-enoki-50 transition-colors"
            >
              <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 6V4m0 2a2 2 0 100 4m0-4a2 2 0 110 4m-6 8a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4m6 6v10m6-2a2 2 0 100-4m0 4a2 2 0 110-4m0 4v2m0-6V4" />
              </svg>
              Refine search
            </button>
          ) : (
            <form onSubmit={handleRefine} className="flex-1 flex gap-2">
              <div className="flex-1 flex items-center bg-white rounded-xl border border-enoki-200 overflow-hidden">
                <span className="pl-3 text-xs text-slate-400 whitespace-nowrap">
                  Refining "{currentQuery}" →
                </span>
                <input
                  autoFocus
                  type="text"
                  value={refinement}
                  onChange={(e) => setRefinement(e.target.value)}
                  placeholder="e.g., with experience in biotech industry..."
                  className="flex-1 px-2 py-2 text-sm text-slate-800 placeholder-slate-400 outline-none bg-transparent"
                />
              </div>
              <button
                type="submit"
                disabled={isLoading || !refinement.trim()}
                className="px-4 py-2 text-sm bg-enoki-500 text-white rounded-xl hover:bg-enoki-600 disabled:bg-slate-300 disabled:cursor-not-allowed transition-colors"
              >
                Refine
              </button>
              <button
                type="button"
                onClick={() => { setShowRefine(false); setRefinement(""); }}
                className="px-3 py-2 text-sm text-slate-500 hover:text-slate-700 transition-colors"
              >
                Cancel
              </button>
            </form>
          )}
          {currentQuery && (
            <span className="text-xs text-slate-400 ml-auto">
              Searched: "{currentQuery}"
            </span>
          )}
        </div>
      )}
    </div>
  );
}
