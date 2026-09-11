import { useEffect, useState, useRef, useCallback } from "react";
import type { ResearcherProfile, PaperInfo, ChatMessage } from "../lib/types";
import {
  getResearcher,
  getResearcherPapers,
  chatWithResearcher,
  resetResearcherChat,
  trackEvent,
} from "../lib/api";

interface Props {
  researcherId: number;
  matchRationale?: string;
  matchingPoints?: string[];
  onClose: () => void;
}

function initials(name: string): string {
  return name
    .split(" ")
    .map((w) => w[0])
    .filter(Boolean)
    .slice(0, 2)
    .join("")
    .toUpperCase();
}

export default function ResearcherModal({
  researcherId,
  matchRationale,
  matchingPoints,
  onClose,
}: Props) {
  const [profile, setProfile] = useState<ResearcherProfile | null>(null);
  const [papers, setPapers] = useState<PaperInfo[]>([]);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [chatInput, setChatInput] = useState("");
  const [chatLoading, setChatLoading] = useState(false);
  const [loading, setLoading] = useState(true);
  const [copiedField, setCopiedField] = useState<string | null>(null);
  const chatEndRef = useRef<HTMLDivElement>(null);
  const chatInputRef = useRef<HTMLInputElement>(null);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      try {
        const [prof, papersRes] = await Promise.all([
          getResearcher(researcherId),
          getResearcherPapers(researcherId),
        ]);
        if (!cancelled) {
          setProfile(prof);
          setPapers(papersRes.papers);
          setLoading(false);
          trackEvent("researcher_view", { researcher_id: researcherId });
        }
      } catch (e) {
        console.error(e);
        if (!cancelled) setLoading(false);
      }
    })();
    resetResearcherChat(researcherId);
    return () => { cancelled = true; };
  }, [researcherId]);

  useEffect(() => {
    chatEndRef.current?.scrollIntoView({ behavior: "smooth" });
  }, [messages]);

  useEffect(() => {
    const handler = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handler);
    return () => window.removeEventListener("keydown", handler);
  }, [onClose]);

  const sendMessage = useCallback(async () => {
    const text = chatInput.trim();
    if (!text || chatLoading) return;
    setChatInput("");
    setMessages((prev) => [...prev, { role: "user", content: text }]);
    setChatLoading(true);
    try {
      const response = await chatWithResearcher(researcherId, text);
      setMessages((prev) => [...prev, { role: "assistant", content: response }]);
    } catch {
      setMessages((prev) => [
        ...prev,
        { role: "assistant", content: "Sorry, something went wrong. Please try again." },
      ]);
    } finally {
      setChatLoading(false);
      chatInputRef.current?.focus();
    }
  }, [chatInput, chatLoading, researcherId]);

  const copyToClipboard = useCallback((value: string, field: string, contactType: string) => {
    navigator.clipboard.writeText(value).then(() => {
      setCopiedField(field);
      setTimeout(() => setCopiedField(null), 2000);
    }).catch(() => {});
    trackEvent("contact_copy", { researcher_id: researcherId, contact_type: contactType });
  }, [researcherId]);

  if (loading) {
    return (
      <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
        <div className="bg-white rounded-2xl p-12 shadow-2xl">
          <svg className="w-8 h-8 animate-spin text-enoki-500 mx-auto" viewBox="0 0 24 24">
            <circle className="opacity-25" cx="12" cy="12" r="10" stroke="currentColor" strokeWidth="4" fill="none" />
            <path className="opacity-75" fill="currentColor" d="M4 12a8 8 0 018-8V0C5.373 0 0 5.373 0 12h4z" />
          </svg>
          <p className="text-slate-500 mt-4">Loading researcher profile...</p>
        </div>
      </div>
    );
  }

  if (!profile) return null;

  return (
    <div
      className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm p-4"
      onClick={(e) => { if (e.target === e.currentTarget) onClose(); }}
    >
      <div className="bg-white rounded-2xl shadow-2xl w-full max-w-7xl h-[85vh] flex flex-col overflow-hidden">
        {/* Header */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-slate-100 bg-slate-50/50">
          <h2 className="text-lg font-semibold text-slate-800">{profile.name}</h2>
          <button
            onClick={onClose}
            className="p-2 text-slate-400 hover:text-slate-600 hover:bg-slate-100 rounded-lg transition-colors"
          >
            <svg className="w-5 h-5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
              <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M6 18L18 6M6 6l12 12" />
            </svg>
          </button>
        </div>

        {/* 3-panel body */}
        <div className="flex-1 flex overflow-hidden">
          {/* Left panel: Bio */}
          <div className="w-72 shrink-0 border-r border-slate-100 overflow-y-auto p-6 bg-slate-50/30">
            <div className="flex flex-col items-center text-center mb-6">
              <div className="w-full rounded-xl overflow-hidden mb-4">
                {profile.photo_url ? (
                  <img
                    src={profile.photo_url}
                    alt={profile.name}
                    className="w-full object-cover"
                  />
                ) : (
                  <div className="w-full aspect-square bg-gradient-to-br from-enoki-400 to-enoki-600 flex items-center justify-center text-white font-bold text-3xl">
                    {initials(profile.name)}
                  </div>
                )}
              </div>
              <h3 className="font-bold text-xl text-slate-800">{profile.name}</h3>
              {profile.title && (
                <p className="text-sm text-slate-500 mt-1">{profile.title}</p>
              )}
            </div>

            <div className="space-y-4 text-sm">
              {profile.department && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Department</label>
                  <p className="text-slate-700 mt-0.5">{profile.department}</p>
                </div>
              )}
              {profile.college && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">College</label>
                  <p className="text-slate-700 mt-0.5">{profile.college}</p>
                </div>
              )}
              {profile.university && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">University</label>
                  <p className="text-slate-700 mt-0.5">{profile.university}</p>
                </div>
              )}
              {profile.email && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Email</label>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <a
                      href={`mailto:${profile.email}`}
                      className="text-enoki-600 hover:underline text-sm truncate"
                      onClick={() => trackEvent("contact_click", { researcher_id: researcherId, contact_type: "email" })}
                    >
                      {profile.email}
                    </a>
                    <button
                      onClick={() => copyToClipboard(profile.email!, "email", "email")}
                      className="shrink-0 p-0.5 text-slate-400 hover:text-slate-600 transition-colors cursor-pointer"
                      title="Copy email"
                    >
                      {copiedField === "email" ? (
                        <svg className="w-3.5 h-3.5 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                        </svg>
                      ) : (
                        <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                        </svg>
                      )}
                    </button>
                  </div>
                </div>
              )}
              {profile.homepage && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Homepage</label>
                  <div className="flex items-center gap-1.5 mt-0.5">
                    <a
                      href={profile.homepage}
                      target="_blank"
                      rel="noreferrer"
                      className="text-enoki-600 hover:underline text-xs break-all"
                      onClick={() => trackEvent("contact_click", { researcher_id: researcherId, contact_type: "homepage" })}
                    >
                      {profile.homepage}
                    </a>
                    <button
                      onClick={() => copyToClipboard(profile.homepage!, "homepage", "homepage")}
                      className="shrink-0 p-0.5 text-slate-400 hover:text-slate-600 transition-colors cursor-pointer"
                      title="Copy URL"
                    >
                      {copiedField === "homepage" ? (
                        <svg className="w-3.5 h-3.5 text-green-500" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M5 13l4 4L19 7" />
                        </svg>
                      ) : (
                        <svg className="w-3.5 h-3.5" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                          <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M8 16H6a2 2 0 01-2-2V6a2 2 0 012-2h8a2 2 0 012 2v2m-6 12h8a2 2 0 002-2v-8a2 2 0 00-2-2h-8a2 2 0 00-2 2v8a2 2 0 002 2z" />
                        </svg>
                      )}
                    </button>
                  </div>
                </div>
              )}
              {profile.lab && (
                <div>
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Lab</label>
                  <p className="text-slate-700 mt-0.5">{profile.lab}</p>
                </div>
              )}

              <div className="pt-2 border-t border-slate-100">
                <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Papers in DB</label>
                <p className="text-2xl font-bold text-enoki-600 mt-1">{profile.paper_count}</p>
              </div>

              {profile.capability_tags && profile.capability_tags.length > 0 && (
                <div className="pt-2 border-t border-slate-100">
                  <label className="text-xs font-medium text-slate-400 uppercase tracking-wider">Capabilities</label>
                  <div className="flex flex-wrap gap-1 mt-2">
                    {profile.capability_tags.map((tag, i) => (
                      <span key={i} className="text-xs px-2 py-0.5 bg-enoki-50 text-enoki-700 rounded-md border border-enoki-100">
                        {tag}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          </div>

          {/* Middle panel: Synopsis + Papers */}
          <div className="flex-1 overflow-y-auto p-6 min-w-0">
            {matchRationale && (
              <div className="mb-6 p-4 bg-sky-50 border border-sky-100 rounded-xl">
                <h4 className="text-sm font-semibold text-sky-800 mb-1">Why this researcher matches</h4>
                <p className="text-sm text-sky-700">{matchRationale}</p>
                {matchingPoints && matchingPoints.length > 0 && (
                  <ul className="mt-2 space-y-1">
                    {matchingPoints.map((pt, i) => (
                      <li key={i} className="text-sm text-sky-600 flex items-start gap-1.5">
                        <span className="text-sky-400 mt-0.5">•</span>
                        {pt}
                      </li>
                    ))}
                  </ul>
                )}
              </div>
            )}

            {profile.research_summary && (
              <div className="mb-6">
                <h4 className="text-sm font-semibold text-slate-800 mb-2">Research Synopsis</h4>
                <p className="text-sm text-slate-600 leading-relaxed whitespace-pre-line">
                  {profile.research_summary}
                </p>
              </div>
            )}

            {profile.keywords && profile.keywords.length > 0 && (
              <div className="mb-6">
                <h4 className="text-sm font-semibold text-slate-800 mb-2">Research Keywords</h4>
                <div className="flex flex-wrap gap-1.5">
                  {profile.keywords.map((kw, i) => (
                    <span key={i} className="text-xs px-2.5 py-1 bg-slate-100 text-slate-600 rounded-full">
                      {kw}
                    </span>
                  ))}
                </div>
              </div>
            )}

            <div>
              <h4 className="text-sm font-semibold text-slate-800 mb-3">
                Publications ({papers.length})
              </h4>
              <div className="space-y-3">
                {papers.map((p) => (
                  <div key={p.id} className="p-3 border border-slate-100 rounded-xl hover:bg-slate-50 transition-colors">
                    <div className="flex items-start justify-between gap-2">
                      <h5 className="text-sm font-medium text-slate-800 leading-snug">
                        {p.title}
                      </h5>
                      {p.citations != null && p.citations > 0 && (
                        <span className="shrink-0 text-xs text-slate-400">
                          {p.citations} cites
                        </span>
                      )}
                    </div>
                    <div className="flex items-center gap-2 mt-1 text-xs text-slate-400">
                      {p.year && <span>{p.year}</span>}
                      {p.venue && <span>· {p.venue}</span>}
                      {p.doi && (
                        <a
                          href={`https://doi.org/${p.doi}`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-enoki-500 hover:underline"
                          onClick={() => trackEvent("paper_link_click", { paper_id: p.id, researcher_id: researcherId, link_type: "doi" })}
                        >
                          DOI
                        </a>
                      )}
                      {p.arxiv_id && (
                        <a
                          href={`https://arxiv.org/abs/${p.arxiv_id}`}
                          target="_blank"
                          rel="noreferrer"
                          className="text-enoki-500 hover:underline"
                          onClick={() => trackEvent("paper_link_click", { paper_id: p.id, researcher_id: researcherId, link_type: "arxiv" })}
                        >
                          arXiv
                        </a>
                      )}
                    </div>
                    {p.summary && (
                      <p className="text-xs text-slate-500 mt-1.5 line-clamp-2">
                        {p.summary}
                      </p>
                    )}
                  </div>
                ))}
              </div>
            </div>
          </div>

          {/* Right panel: Agent Chat */}
          <div className="w-96 shrink-0 border-l border-slate-100 flex flex-col bg-slate-50/30">
            <div className="px-4 py-3 border-b border-slate-100 bg-enoki-50">
              <h4 className="text-sm font-semibold text-enoki-800">
                Chat with {profile.name.split(" ")[0]}'s AI Agent
              </h4>
              <p className="text-xs text-enoki-600 mt-0.5">
                Ask about their research, potential collaborations, or specific papers
              </p>
            </div>

            <div className="flex-1 overflow-y-auto p-4 space-y-3">
              {messages.length === 0 && (
                <div className="text-center text-sm text-slate-400 mt-8">
                  <p className="mb-3">Start a conversation with this researcher's AI agent.</p>
                  <div className="space-y-1.5">
                    {[
                      "How could your research help with fraud detection?",
                      "Tell me about your most impactful recent work",
                      "What collaboration formats do you prefer?",
                    ].map((suggestion, i) => (
                      <button
                        key={i}
                        onClick={() => {
                          trackEvent("suggestion_click", { suggestion, context: "agent_chat", researcher_id: researcherId });
                          setChatInput(suggestion);
                          chatInputRef.current?.focus();
                        }}
                        className="block w-full text-left text-xs px-3 py-2 bg-white rounded-lg border border-slate-200 text-slate-500 hover:border-enoki-300 hover:text-enoki-600 transition-colors"
                      >
                        "{suggestion}"
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {messages.map((msg, i) => (
                <div
                  key={i}
                  className={`flex ${msg.role === "user" ? "justify-end" : "justify-start"}`}
                >
                  <div
                    className={`max-w-[85%] px-3.5 py-2.5 rounded-2xl text-sm leading-relaxed ${
                      msg.role === "user"
                        ? "bg-enoki-500 text-white rounded-br-md"
                        : "bg-white border border-slate-200 text-slate-700 rounded-bl-md"
                    }`}
                  >
                    {msg.content}
                  </div>
                </div>
              ))}

              {chatLoading && (
                <div className="flex justify-start">
                  <div className="bg-white border border-slate-200 rounded-2xl rounded-bl-md px-4 py-3">
                    <div className="flex gap-1">
                      <span className="w-2 h-2 bg-slate-300 rounded-full animate-bounce" style={{ animationDelay: "0ms" }} />
                      <span className="w-2 h-2 bg-slate-300 rounded-full animate-bounce" style={{ animationDelay: "150ms" }} />
                      <span className="w-2 h-2 bg-slate-300 rounded-full animate-bounce" style={{ animationDelay: "300ms" }} />
                    </div>
                  </div>
                </div>
              )}
              <div ref={chatEndRef} />
            </div>

            <form
              onSubmit={(e) => { e.preventDefault(); sendMessage(); }}
              className="p-3 border-t border-slate-100"
            >
              <div className="flex gap-2">
                <input
                  ref={chatInputRef}
                  type="text"
                  value={chatInput}
                  onChange={(e) => setChatInput(e.target.value)}
                  placeholder="Ask a question..."
                  className="flex-1 px-3 py-2 text-sm bg-white border border-slate-200 rounded-xl outline-none focus:border-enoki-300 transition-colors"
                />
                <button
                  type="submit"
                  disabled={chatLoading || !chatInput.trim()}
                  className="px-3 py-2 bg-enoki-500 text-white rounded-xl hover:bg-enoki-600 disabled:bg-slate-300 disabled:cursor-not-allowed transition-colors"
                >
                  <svg className="w-4 h-4" fill="none" stroke="currentColor" viewBox="0 0 24 24">
                    <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M12 19l9 2-9-18-9 18 9-2zm0 0v-8" />
                  </svg>
                </button>
              </div>
            </form>
          </div>
        </div>
      </div>
    </div>
  );
}
