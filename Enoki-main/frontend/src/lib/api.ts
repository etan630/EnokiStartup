import type { SearchResponse, ResearcherProfile, PaperInfo } from "./types";
import type { AuthUser } from "./auth";
import { getToken, clearToken } from "./auth";

declare global {
  interface Window {
    __ENOKI_API_URL__?: string;
  }
}

const API_BASE = window.__ENOKI_API_URL__ || "";
const BASE = `${API_BASE}/api`;

function authHeaders(): Record<string, string> {
  const token = getToken();
  const headers: Record<string, string> = { "Content-Type": "application/json" };
  if (token) headers["Authorization"] = `Bearer ${token}`;
  return headers;
}

async function handleResponse(res: Response): Promise<Response> {
  if (res.status === 401) {
    clearToken();
    window.location.reload();
    throw new Error("Session expired");
  }
  return res;
}

export async function login(
  email: string,
  password: string
): Promise<{ token: string; user: AuthUser }> {
  const res = await fetch(`${API_BASE}/auth/login`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!res.ok) {
    const body = await res.json().catch(() => ({}));
    throw new Error(body.detail || "Login failed");
  }
  return res.json();
}

export async function fetchMe(): Promise<AuthUser> {
  const res = await fetch(`${API_BASE}/auth/me`, { headers: authHeaders() });
  await handleResponse(res);
  if (!res.ok) throw new Error("Failed to fetch user info");
  return res.json();
}

export async function searchResearchers(
  query: string,
  refineContext?: string,
  departmentFilter?: string,
  numResults = 8
): Promise<SearchResponse> {
  const res = await fetch(`${BASE}/search`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({
      query,
      refine_context: refineContext || null,
      department_filter: departmentFilter || null,
      num_results: numResults,
    }),
  });
  await handleResponse(res);
  if (!res.ok) throw new Error(`Search failed: ${res.status}`);
  return res.json();
}

export async function getResearcher(id: number): Promise<ResearcherProfile> {
  const res = await fetch(`${BASE}/researchers/${id}`, { headers: authHeaders() });
  await handleResponse(res);
  if (!res.ok) throw new Error(`Fetch researcher failed: ${res.status}`);
  return res.json();
}

export async function getResearcherPapers(
  id: number,
  keyword?: string
): Promise<{ papers: PaperInfo[] }> {
  const params = new URLSearchParams();
  if (keyword) params.set("keyword", keyword);
  const res = await fetch(`${BASE}/researchers/${id}/papers?${params}`, {
    headers: authHeaders(),
  });
  await handleResponse(res);
  if (!res.ok) throw new Error(`Fetch papers failed: ${res.status}`);
  return res.json();
}

export async function chatWithResearcher(
  id: number,
  message: string
): Promise<string> {
  const res = await fetch(`${BASE}/researchers/${id}/chat`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ message }),
  });
  await handleResponse(res);
  if (!res.ok) throw new Error(`Chat failed: ${res.status}`);
  const data = await res.json();
  return data.response;
}

export async function resetResearcherChat(id: number): Promise<void> {
  const res = await fetch(`${BASE}/researchers/${id}/chat/reset`, {
    method: "POST",
    headers: authHeaders(),
  });
  await handleResponse(res);
}

export interface ActivityEvent {
  id: number;
  user_email: string | null;
  tenant_slug: string;
  event_type: string;
  payload: Record<string, unknown> | null;
  error: string | null;
  created_at: string;
}

export interface ActivityLogResponse {
  total: number;
  offset: number;
  limit: number;
  events: ActivityEvent[];
}

export async function fetchActivityLogs(params: {
  event_type?: string;
  tenant_id?: number;
  user_id?: number;
  limit?: number;
  offset?: number;
}): Promise<ActivityLogResponse> {
  const q = new URLSearchParams();
  if (params.event_type) q.set("event_type", params.event_type);
  if (params.tenant_id != null) q.set("tenant_id", String(params.tenant_id));
  if (params.user_id != null) q.set("user_id", String(params.user_id));
  if (params.limit != null) q.set("limit", String(params.limit));
  if (params.offset != null) q.set("offset", String(params.offset));
  const res = await fetch(`${API_BASE}/admin/activity?${q}`, { headers: authHeaders() });
  await handleResponse(res);
  if (!res.ok) throw new Error(`Failed to fetch activity logs: ${res.status}`);
  return res.json();
}

/**
 * Fire-and-forget client-side event tracking. Never throws.
 * Uses keepalive so the request completes even when navigating away (e.g. clicking an external link).
 * Add calls here for any new interactive element worth measuring.
 */
export function trackEvent(eventType: string, payload?: Record<string, unknown>): void {
  fetch(`${BASE}/events`, {
    method: "POST",
    headers: authHeaders(),
    body: JSON.stringify({ event_type: eventType, payload }),
    keepalive: true,
  }).catch(() => {});
}
