import type { SearchMatch } from "../lib/types";

interface Props {
  match: SearchMatch;
  onClick: () => void;
}

function scoreColor(score: number): string {
  if (score >= 8) return "bg-emerald-100 text-emerald-700 border-emerald-200";
  if (score >= 6) return "bg-sky-100 text-sky-700 border-sky-200";
  if (score >= 4) return "bg-amber-100 text-amber-700 border-amber-200";
  return "bg-slate-100 text-slate-600 border-slate-200";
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

export default function ResearcherCard({ match, onClick }: Props) {
  return (
    <button
      onClick={onClick}
      className="w-full text-left bg-white rounded-2xl border border-slate-200 overflow-hidden hover:shadow-lg hover:border-enoki-300 transition-all duration-200 group cursor-pointer flex"
    >
      {/* LEFT: Square photo/placeholder */}
      <div className="shrink-0 w-36 flex items-center justify-center">
        <div className="m-4 w-[calc(100%-2rem)] rounded-xl overflow-hidden">
          {match.photo_url ? (
            <img
              src={match.photo_url}
              alt={match.name}
              className="w-full object-cover"
            />
          ) : (
            <div className="w-full h-full aspect-square bg-gradient-to-br from-enoki-400 to-enoki-600 flex items-center justify-center">
              <span className="text-white font-bold text-2xl">
                {initials(match.name)}
              </span>
            </div>
          )}
        </div>
      </div>

      {/* RIGHT: Content */}
      <div className="flex flex-col flex-1 min-w-0 p-4 gap-1">
        {/* Header row */}
        <div className="flex items-start justify-between gap-2">
          <h3 className="font-semibold text-slate-800 text-base group-hover:text-enoki-700 transition-colors leading-tight">
            {match.name}
          </h3>
          <span
            className={`shrink-0 px-2 py-0.5 text-xs font-semibold rounded-full border ${scoreColor(match.relevance_score)}`}
          >
            {match.relevance_score}/10
          </span>
        </div>

        {/* Title + department */}
        {(match.title || match.department) && (
          <p className="text-xs text-slate-400">
            {[match.title, match.department].filter(Boolean).join(" · ")}
          </p>
        )}

        {/* Bullet points — primary visual element */}
        {match.matching_points.length > 0 && (
          <ul className="mt-1.5 space-y-1">
            {match.matching_points.slice(0, 3).map((pt, i) => (
              <li key={i} className="flex items-start gap-1.5 text-[15px] text-slate-600">
                <span className="text-slate-400 mt-0.5 shrink-0">–</span>
                <span>{pt}</span>
              </li>
            ))}
          </ul>
        )}

        {/* Footer */}
        <div className="pt-2 flex items-center justify-between text-xs text-slate-400">
          {match.paper_count > 0 && <span>{match.paper_count} papers</span>}
          <svg className="w-4 h-4 text-slate-300 group-hover:text-enoki-400 transition-colors ml-auto" fill="none" stroke="currentColor" viewBox="0 0 24 24">
            <path strokeLinecap="round" strokeLinejoin="round" strokeWidth={2} d="M9 5l7 7-7 7" />
          </svg>
        </div>
      </div>
    </button>
  );
}
