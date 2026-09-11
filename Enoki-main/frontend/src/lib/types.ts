export interface SearchMatch {
  researcher_id: number;
  name: string;
  title: string | null;
  department: string | null;
  college: string | null;
  relevance_score: number;
  rationale: string;
  matching_points: string[];
  keywords: string[];
  paper_count: number;
  photo_url: string | null;
}

export interface SearchResponse {
  query: string;
  refine_context: string | null;
  expanded_terms: string[];
  matches: SearchMatch[];
}

export interface ResearcherProfile {
  id: number;
  name: string;
  title: string | null;
  email: string | null;
  department: string | null;
  college: string | null;
  university: string | null;
  research_summary: string | null;
  keywords: string[] | null;
  capability_tags: string[] | null;
  paper_count: number;
  homepage: string | null;
  lab: string | null;
  photo_url: string | null;
}

export interface PaperInfo {
  id: number;
  title: string;
  year: number | null;
  venue: string | null;
  citations: number | null;
  abstract: string | null;
  summary: string | null;
  keywords: string[] | null;
  doi: string | null;
  arxiv_id: string | null;
}

export interface ChatMessage {
  role: "user" | "assistant";
  content: string;
}
