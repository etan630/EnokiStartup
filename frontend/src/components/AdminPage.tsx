import { useEffect, useState, useCallback } from "react";
import { fetchActivityLogs, type ActivityEvent } from "../lib/api";

const PAGE_SIZE = 50;

const EVENT_TYPE_COLORS: Record<string, string> = {
  search: "bg-blue-100 text-blue-700",
  chat_message: "bg-purple-100 text-purple-700",
  researcher_view: "bg-slate-100 text-slate-600",
  paper_link_click: "bg-amber-100 text-amber-700",
  contact_click: "bg-green-100 text-green-700",
  contact_copy: "bg-teal-100 text-teal-700",
  suggestion_click: "bg-orange-100 text-orange-700",
};

const ALL_EVENT_TYPES = Object.keys(EVENT_TYPE_COLORS);

function payloadSummary(event: ActivityEvent): string {
  const p = event.payload;
  if (!p) return "—";
  switch (event.event_type) {
    case "search":
      return String(p.query ?? "");
    case "chat_message":
      return String(p.message ?? "").slice(0, 120);
    case "researcher_view":
      return `researcher #${p.researcher_id}`;
    case "paper_link_click":
      return `paper #${p.paper_id} (${p.link_type})`;
    case "contact_click":
    case "contact_copy":
      return `${p.contact_type} — researcher #${p.researcher_id}`;
    case "suggestion_click":
      return `"${String(p.suggestion ?? "").slice(0, 80)}" (${p.context})`;
    default:
      return JSON.stringify(p).slice(0, 120);
  }
}

function formatTime(iso: string): string {
  return new Date(iso).toLocaleString(undefined, {
    month: "short", day: "numeric",
    hour: "2-digit", minute: "2-digit", second: "2-digit",
  });
}

export default function AdminPage() {
  const [events, setEvents] = useState<ActivityEvent[]>([]);
  const [total, setTotal] = useState(0);
  const [offset, setOffset] = useState(0);
  const [eventTypeFilter, setEventTypeFilter] = useState("");
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [expandedId, setExpandedId] = useState<number | null>(null);

  const load = useCallback(async (off: number, evType: string) => {
    setLoading(true);
    setError(null);
    try {
      const data = await fetchActivityLogs({
        event_type: evType || undefined,
        limit: PAGE_SIZE,
        offset: off,
      });
      setEvents(data.events);
      setTotal(data.total);
    } catch (e) {
      setError(e instanceof Error ? e.message : "Failed to load");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    load(offset, eventTypeFilter);
  }, [load, offset, eventTypeFilter]);

  const handleFilterChange = (val: string) => {
    setEventTypeFilter(val);
    setOffset(0);
    setExpandedId(null);
  };

  const totalPages = Math.ceil(total / PAGE_SIZE);
  const currentPage = Math.floor(offset / PAGE_SIZE) + 1;

  return (
    <div className="min-h-screen bg-gradient-to-b from-enoki-50 via-white to-slate-50">
      <div className="max-w-7xl mx-auto px-6 py-10">
        <div className="flex items-center justify-between mb-6">
          <div>
            <h1 className="text-2xl font-bold text-slate-800">Activity Log</h1>
            <p className="text-sm text-slate-500 mt-0.5">{total.toLocaleString()} events total</p>
          </div>
          <select
            value={eventTypeFilter}
            onChange={(e) => handleFilterChange(e.target.value)}
            className="text-sm px-3 py-2 border border-slate-200 rounded-xl bg-white text-slate-700 outline-none focus:border-enoki-300 transition-colors"
          >
            <option value="">All event types</option>
            {ALL_EVENT_TYPES.map((t) => (
              <option key={t} value={t}>{t}</option>
            ))}
          </select>
        </div>

        {error && (
          <div className="mb-4 p-3 bg-red-50 border border-red-100 rounded-xl text-sm text-red-600">{error}</div>
        )}

        <div className="bg-white rounded-2xl border border-slate-200 shadow-sm overflow-hidden">
          <table className="w-full text-sm">
            <thead>
              <tr className="border-b border-slate-100 bg-slate-50/60">
                <th className="text-left px-4 py-3 font-medium text-slate-500 w-40">Time</th>
                <th className="text-left px-4 py-3 font-medium text-slate-500 w-44">User</th>
                <th className="text-left px-4 py-3 font-medium text-slate-500 w-36">Event</th>
                <th className="text-left px-4 py-3 font-medium text-slate-500">Summary</th>
                <th className="text-left px-4 py-3 font-medium text-slate-500 w-20">Status</th>
              </tr>
            </thead>
            <tbody>
              {loading && (
                <tr>
                  <td colSpan={5} className="text-center py-12 text-slate-400">Loading…</td>
                </tr>
              )}
              {!loading && events.length === 0 && (
                <tr>
                  <td colSpan={5} className="text-center py-12 text-slate-400">No events found.</td>
                </tr>
              )}
              {!loading && events.map((ev) => (
                <>
                  <tr
                    key={ev.id}
                    onClick={() => setExpandedId(expandedId === ev.id ? null : ev.id)}
                    className={`border-b border-slate-50 cursor-pointer transition-colors ${
                      ev.error ? "bg-red-50/40 hover:bg-red-50" : "hover:bg-slate-50"
                    } ${expandedId === ev.id ? "bg-slate-50" : ""}`}
                  >
                    <td className="px-4 py-2.5 text-slate-500 whitespace-nowrap font-mono text-xs">
                      {formatTime(ev.created_at)}
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 truncate max-w-0">
                      <span title={ev.user_email ?? ""}>{ev.user_email ?? <span className="text-slate-300">—</span>}</span>
                    </td>
                    <td className="px-4 py-2.5">
                      <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium ${EVENT_TYPE_COLORS[ev.event_type] ?? "bg-slate-100 text-slate-600"}`}>
                        {ev.event_type}
                      </span>
                    </td>
                    <td className="px-4 py-2.5 text-slate-600 truncate max-w-xs">
                      {payloadSummary(ev)}
                    </td>
                    <td className="px-4 py-2.5">
                      {ev.error
                        ? <span className="text-xs text-red-500 font-medium">error</span>
                        : <span className="text-xs text-green-500">ok</span>
                      }
                    </td>
                  </tr>
                  {expandedId === ev.id && (
                    <tr key={`${ev.id}-expanded`} className="bg-slate-50 border-b border-slate-100">
                      <td colSpan={5} className="px-4 py-3">
                        {ev.error && (
                          <div className="mb-2 text-xs text-red-600 font-medium">{ev.error}</div>
                        )}
                        <pre className="text-xs text-slate-600 bg-white border border-slate-100 rounded-lg p-3 overflow-x-auto whitespace-pre-wrap break-all">
                          {JSON.stringify(ev.payload, null, 2)}
                        </pre>
                      </td>
                    </tr>
                  )}
                </>
              ))}
            </tbody>
          </table>
        </div>

        {totalPages > 1 && (
          <div className="flex items-center justify-between mt-4">
            <span className="text-sm text-slate-500">
              Page {currentPage} of {totalPages}
            </span>
            <div className="flex gap-2">
              <button
                onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}
                disabled={offset === 0}
                className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg text-slate-600 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Previous
              </button>
              <button
                onClick={() => setOffset(offset + PAGE_SIZE)}
                disabled={offset + PAGE_SIZE >= total}
                className="px-3 py-1.5 text-sm border border-slate-200 rounded-lg text-slate-600 hover:bg-slate-50 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
              >
                Next
              </button>
            </div>
          </div>
        )}
      </div>
    </div>
  );
}
