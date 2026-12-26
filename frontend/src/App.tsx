import { useState, useCallback, useEffect } from "react";
import SearchBar from "./components/SearchBar";
import ResearcherCard from "./components/ResearcherCard";
import ResearcherModal from "./components/ResearcherModal";
import LoginPage from "./components/LoginPage";
import AdminPage from "./components/AdminPage";
import { searchResearchers, fetchMe, trackEvent } from "./lib/api";
import { isLoggedIn, getStoredUser, clearToken, type AuthUser } from "./lib/auth";
import type { SearchMatch, SearchResponse } from "./lib/types";

export default function App() {
  const [user, setUser] = useState<AuthUser | null>(getStoredUser);
  const [authChecked, setAuthChecked] = useState(false);
  const [searchResult, setSearchResult] = useState<SearchResponse | null>(null);
  const [isLoading, setIsLoading] = useState(false);
  const [currentQuery, setCurrentQuery] = useState("");
  const [refineContext, setRefineContext] = useState<string | undefined>();
  const [selectedMatch, setSelectedMatch] = useState<SearchMatch | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [showAdmin, setShowAdmin] = useState(false);

  useEffect(() => {
    if (!isLoggedIn()) {
      setAuthChecked(true);
      return;
    }
    fetchMe()
      .then((u) => setUser(u))
      .catch(() => {
        clearToken();
        setUser(null);
      })
      .finally(() => setAuthChecked(true));
  }, []);

  const handleLogout = () => {
    clearToken();
    setUser(null);
    setSearchResult(null);
  };

  const handleSearch = useCallback(async (query: string) => {
    setIsLoading(true);
    setError(null);
    setRefineContext(undefined);
    setCurrentQuery(query);
    try {
      const result = await searchResearchers(query);
      setSearchResult(result);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Search failed");
    } finally {
      setIsLoading(false);
    }
  }, []);

  const handleRefine = useCallback(
    async (refinement: string) => {
      setIsLoading(true);
      setError(null);
      const ctx = refineContext
        ? `${refineContext}; ${currentQuery}`
        : currentQuery;
      setRefineContext(ctx);
      setCurrentQuery(refinement);
      try {
        const result = await searchResearchers(refinement, ctx);
        setSearchResult(result);
      } catch (e) {
        setError(e instanceof Error ? e.message : "Refinement failed");
      } finally {
        setIsLoading(false);
      }
    },
    [currentQuery, refineContext]
  );

  if (!authChecked) {
    return (
      <div className="min-h-screen bg-gradient-to-b from-enoki-50 via-white to-slate-50 flex items-center justify-center">
        <svg className="w-8 h-8 animate-spin text-enoki-500" viewBox="0 0 24 24">
          <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
          <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
        </svg>
      </div>
    );
  }

  if (!user) {
    return <LoginPage onLogin={(u) => setUser(u)} />;
  }

  return (
    <div className="min-h-screen bg-gradient-to-b from-enoki-50 via-white to-slate-50">
      {/* Header */}
      <header className="pt-12 pb-8 px-6">
        <div className="max-w-7xl mx-auto flex items-start justify-between mb-8">
          <div className="flex-1 text-center">
            <h1 className="text-4xl font-bold text-slate-800 tracking-tight">
              <span className="text-enoki-600">enoki</span>
            </h1>
            <p className="text-slate-500 mt-2 text-lg">
              Find the right researcher for your next breakthrough
            </p>
          </div>
          <div className="flex items-center gap-3 pt-1">
            <span className="text-sm text-slate-500">
              {user.name} <span className="text-slate-300">|</span>{" "}
              <span className="text-enoki-600">{user.tenant_name}</span>
            </span>
            {user.role === "admin" && (
              <button
                onClick={() => setShowAdmin((v) => !v)}
                className={`text-sm px-3 py-1.5 rounded-lg border transition-colors ${
                  showAdmin
                    ? "border-enoki-300 bg-enoki-50 text-enoki-700"
                    : "border-slate-200 text-slate-500 hover:bg-slate-50 hover:text-slate-700"
                }`}
              >
                Activity
              </button>
            )}
            <button
              onClick={handleLogout}
              className="text-sm px-3 py-1.5 rounded-lg border border-slate-200 text-slate-500 hover:bg-slate-50 hover:text-slate-700 transition-colors"
            >
              Logout
            </button>
          </div>
        </div>
        {!showAdmin && (
          <SearchBar
            onSearch={handleSearch}
            onRefine={handleRefine}
            isLoading={isLoading}
            hasResults={!!searchResult}
            currentQuery={currentQuery}
          />
        )}
      </header>

      {showAdmin && <AdminPage />}

      {/* Results */}
      <main className={`max-w-7xl mx-auto px-6 pb-20 ${showAdmin ? "hidden" : ""}`}>
        {error && (
          <div className="mb-6 p-4 bg-red-50 border border-red-100 rounded-xl text-sm text-red-600">
            {error}
          </div>
        )}

        {isLoading && !searchResult && (
          <div className="text-center py-20">
            <svg className="w-8 h-8 animate-spin text-enoki-500 mx-auto" viewBox="0 0 24 24">
              <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
              <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
            </svg>
            <p className="text-slate-500 mt-4">Searching across researchers and publications...</p>
            <p className="text-slate-400 text-sm mt-1">This may take a moment as we expand your query and rank matches</p>
          </div>
        )}

        {searchResult && !isLoading && searchResult.matches.length === 0 && (
          <div className="text-center py-16">
            <p className="text-slate-500 text-lg">No matches found.</p>
            <p className="text-slate-400 text-sm mt-1">Try broadening your search or using different terms.</p>
          </div>
        )}

        {searchResult && searchResult.matches.length > 0 && (
          <div>
            <div className="flex items-center justify-between mb-4">
              <p className="text-sm text-slate-500">
                {searchResult.matches.length} researcher{searchResult.matches.length !== 1 ? "s" : ""} found
              </p>
              {searchResult.expanded_terms.length > 0 && (
                <div className="flex items-center gap-1.5 flex-wrap justify-end">
                  <span className="text-xs text-slate-400">Expanded:</span>
                  {searchResult.expanded_terms.slice(0, 5).map((t, i) => (
                    <span key={i} className="text-xs px-2 py-0.5 bg-slate-100 text-slate-500 rounded-full">
                      {t}
                    </span>
                  ))}
                </div>
              )}
            </div>

            <div className="space-y-3">
              {searchResult.matches.map((match) => (
                <ResearcherCard
                  key={match.researcher_id}
                  match={match}
                  onClick={() => setSelectedMatch(match)}
                />
              ))}
            </div>
          </div>
        )}

        {!searchResult && !isLoading && (
          <div className="text-center py-20">
            <div className="inline-flex items-center justify-center w-16 h-16 rounded-full bg-enoki-100 mb-6">
              <svg className="w-8 h-8 text-enoki-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={1.5} d="M21 21l-6-6m2-5a7 7 0 11-14 0 7 7 0 0114 0z" />
              </svg>
            </div>
            <h2 className="text-xl font-semibold text-slate-700 mb-2">
              Describe your research needs
            </h2>
            <p className="text-slate-400 max-w-md mx-auto">
              Use natural language to describe the technical expertise or
              research area you're looking for. We'll translate your industry
              terms into academic matches.
            </p>
            <div className="mt-8 flex flex-wrap justify-center gap-2">
              {[
                "Machine learning for fraud detection",
                "Cybersecurity threat intelligence",
                "Scalable graph algorithms",
                "Natural language processing",
              ].map((example, i) => (
                <button
                  key={i}
                  onClick={() => {
                    trackEvent("suggestion_click", { suggestion: example, context: "search" });
                    handleSearch(example);
                  }}
                  className="text-sm px-4 py-2 bg-white border border-slate-200 rounded-full text-slate-500 hover:border-enoki-300 hover:text-enoki-600 transition-colors"
                >
                  {example}
                </button>
              ))}
            </div>
          </div>
        )}
      </main>

      {/* Researcher Modal */}
      {selectedMatch && (
        <ResearcherModal
          researcherId={selectedMatch.researcher_id}
          matchRationale={selectedMatch.rationale}
          matchingPoints={selectedMatch.matching_points}
          onClose={() => setSelectedMatch(null)}
        />
      )}
    </div>
  );
}
