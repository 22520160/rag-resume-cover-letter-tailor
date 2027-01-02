import type { GuardrailField } from "@/lib/guardrails";
import type {
  AdminOverviewResponse,
  AdminSessionItem,
  AdminUsageResponse,
  AdminUserItem,
  AssembledCoverLetter,
  AssembledCv,
  AssembledDocumentsResponse,
  AuthConfig,
  AuthResponse,
  HealthStatus,
  JudgeIssue,
  JudgeIssueStatus,
  JudgeReport,
  JudgeReportsStore,
  OutputLanguage,
  SessionState,
  SessionSummary,
  UserDecision,
  UserPublic,
} from "@/types/api";

const API_BASE = (import.meta.env.VITE_API_BASE_URL || "/api").replace(/\/+$/, "");
const AUTH_TOKEN_KEY = "cv_tailor_access_token";

export function getStoredAuthToken(): string | null {
  try {
    return localStorage.getItem(AUTH_TOKEN_KEY);
  } catch {
    return null;
  }
}

export function setStoredAuthToken(token: string | null): void {
  try {
    if (token) localStorage.setItem(AUTH_TOKEN_KEY, token);
    else localStorage.removeItem(AUTH_TOKEN_KEY);
  } catch {
    // Ignore storage errors
  }
}

/** Capture `#token=<jwt>` fragment returned after cross-site Google OAuth callback
 *  and immediately strip it from the URL bar so it never stays in browser history. */
export function captureAuthTokenFromUrlHash(): void {
  if (typeof window === "undefined") return;
  const hash = window.location.hash;
  if (!hash || !hash.includes("token=")) return;
  const params = new URLSearchParams(hash.replace(/^#/, ""));
  const tok = params.get("token");
  if (tok) {
    setStoredAuthToken(tok);
    params.delete("token");
    const nextHash = params.toString();
    const cleanUrl =
      window.location.pathname +
      window.location.search +
      (nextHash ? `#${nextHash}` : "");
    window.history.replaceState({}, "", cleanUrl);
  }
}

async function apiFetch(path: string, init: RequestInit = {}): Promise<Response> {
  const headers = new Headers(init.headers);
  const token = getStoredAuthToken();
  if (token && !headers.has("Authorization")) {
    headers.set("Authorization", `Bearer ${token}`);
  }
  return fetch(`${API_BASE}${path}`, {
    ...init,
    headers,
    credentials: "include",
  });
}

export class GuardrailApiError extends Error {
  error_code: string;
  field: GuardrailField;
  status: number;

  constructor(
    error_code: string,
    field: GuardrailField,
    message: string,
    status = 422
  ) {
    super(message);
    this.name = "GuardrailApiError";
    this.error_code = error_code;
    this.field = field;
    this.status = status;
  }
}

async function parseError(resp: Response): Promise<string> {
  try {
    const data = await resp.json();
    if (typeof data?.detail === "string") return data.detail;
    if (data?.detail && typeof data.detail.message === "string") {
      return data.detail.message;
    }
    return JSON.stringify(data);
  } catch {
    return await resp.text();
  }
}

async function throwApiError(resp: Response): Promise<never> {
  try {
    const data = await resp.json();
    const detail = data?.detail;
    if (
      detail &&
      typeof detail === "object" &&
      typeof detail.error_code === "string" &&
      typeof detail.message === "string"
    ) {
      const field: GuardrailField =
        detail.field === "cv" || detail.field === "jd" || detail.field === "both"
          ? detail.field
          : "both";
      throw new GuardrailApiError(
        detail.error_code,
        field,
        detail.message,
        resp.status
      );
    }
    if (typeof detail === "string") {
      throw new Error(detail);
    }
    throw new Error(JSON.stringify(data));
  } catch (err) {
    if (err instanceof GuardrailApiError) throw err;
    if (err instanceof Error) throw err;
    throw new Error(await resp.text());
  }
}

export function getGoogleLoginUrl(): string {
  return `${API_BASE}/auth/google/login`;
}

// --- System & Auth ---
export async function fetchHealth(): Promise<HealthStatus> {
  const resp = await apiFetch("/health");
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchAuthConfig(): Promise<AuthConfig> {
  const resp = await apiFetch("/auth/config");
  if (!resp.ok) return { google_enabled: false, google_client_id: null };
  return resp.json();
}

export async function fetchMe(): Promise<UserPublic | null> {
  const resp = await apiFetch("/auth/me");
  if (resp.status === 401) return null;
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function loginWithEmail(
  email: string,
  password: string
): Promise<AuthResponse> {
  const resp = await apiFetch("/auth/login", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ email, password }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data: AuthResponse = await resp.json();
  if (data.access_token) setStoredAuthToken(data.access_token);
  return data;
}

export async function registerWithEmail(
  name: string,
  email: string,
  password: string
): Promise<AuthResponse> {
  const resp = await apiFetch("/auth/register", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ name, email, password }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  const data: AuthResponse = await resp.json();
  if (data.access_token) setStoredAuthToken(data.access_token);
  return data;
}

export async function logoutUser(): Promise<void> {
  setStoredAuthToken(null);
  await apiFetch("/auth/logout", { method: "POST" });
}

// --- Sessions & RAG Pipeline ---
export async function fetchSessions(limit = 20): Promise<SessionSummary[]> {
  const resp = await apiFetch(`/sessions?limit=${limit}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchSessionById(sessionId: string): Promise<SessionState> {
  const resp = await apiFetch(`/sessions/${sessionId}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function deleteSessionById(sessionId: string): Promise<void> {
  const resp = await apiFetch(`/sessions/${sessionId}`, { method: "DELETE" });
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function ingestCvFile(
  file: File,
  useLlm = false
): Promise<SessionState> {
  const form = new FormData();
  form.append("file", file);
  form.append("use_llm", String(useLlm));
  const resp = await apiFetch("/ingest/cv", { method: "POST", body: form });
  if (!resp.ok) await throwApiError(resp);
  return resp.json();
}

export async function ingestCvText(
  rawCv: string,
  useLlm = false
): Promise<SessionState> {
  const resp = await apiFetch("/ingest/cv/text", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_cv: rawCv, use_llm: useLlm }),
  });
  if (!resp.ok) await throwApiError(resp);
  return resp.json();
}

export async function ingestPair(
  rawCv: string,
  rawJd: string,
  useLlm = false
): Promise<SessionState> {
  const resp = await apiFetch("/ingest/pair", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ raw_cv: rawCv, raw_jd: rawJd, use_llm: useLlm }),
  });
  if (!resp.ok) await throwApiError(resp);
  return resp.json();
}

export async function ingestJd(
  sessionId: string,
  rawJd: string,
  useLlm = false
): Promise<SessionState> {
  const resp = await apiFetch("/ingest/jd", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, raw_jd: rawJd, use_llm: useLlm }),
  });
  if (!resp.ok) await throwApiError(resp);
  return resp.json();
}

export async function ingestJdFile(
  sessionId: string,
  file: File,
  useLlm = false
): Promise<SessionState> {
  const form = new FormData();
  form.append("file", file);
  form.append("session_id", sessionId);
  form.append("use_llm", String(useLlm));
  const resp = await apiFetch("/ingest/jd/file", { method: "POST", body: form });
  if (!resp.ok) await throwApiError(resp);
  return resp.json();
}

export async function runDraftAndVerify(
  sessionId: string,
  outputLanguage: OutputLanguage = "auto"
): Promise<SessionState> {
  const resp = await apiFetch(`/sessions/${sessionId}/draft`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ output_language: outputLanguage }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function setOutputLanguage(
  sessionId: string,
  payload: {
    language: OutputLanguage;
    target: "cv" | "cover_letter" | "both";
    compact?: boolean;
    preserve_style?: boolean;
    force?: boolean;
  }
): Promise<AssembledDocumentsResponse> {
  const resp = await apiFetch(`/sessions/${sessionId}/translate`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function updateDecisions(
  sessionId: string,
  diffDecisions: Record<string, UserDecision>,
  coverLetterDecisions: Record<string, UserDecision>
): Promise<SessionState> {
  const resp = await apiFetch(`/sessions/${sessionId}/decisions`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      diff_decisions: diffDecisions,
      cover_letter_decisions: coverLetterDecisions,
    }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchAssembledDocuments(
  sessionId: string,
  compact = false,
  preserveStyle = true
): Promise<AssembledDocumentsResponse> {
  const params = new URLSearchParams({
    compact: String(compact),
    preserve_style: String(preserveStyle),
  });
  const resp = await apiFetch(`/sessions/${sessionId}/assembled?${params.toString()}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function saveManualDocument(
  sessionId: string,
  payload: {
    target: "cv" | "cover_letter";
    cv?: AssembledCv;
    cover_letter?: AssembledCoverLetter;
    compact?: boolean;
  }
): Promise<AssembledDocumentsResponse> {
  const resp = await apiFetch(`/sessions/${sessionId}/assembled`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function runLlmJudge(
  sessionId: string,
  target: "cv" | "cover_letter"
): Promise<JudgeReport> {
  const resp = await apiFetch("/judge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId, target }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function runLlmJudgeBoth(
  sessionId: string
): Promise<JudgeReportsStore> {
  const resp = await apiFetch("/judge/both", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ session_id: sessionId }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function refineFromJudge(
  sessionId: string,
  target: "cv" | "cover_letter",
  selectedIssues: JudgeIssue[],
  compact = false
): Promise<AssembledDocumentsResponse> {
  const resp = await apiFetch("/refine-from-judge", {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({
      session_id: sessionId,
      target,
      selected_issues: selectedIssues,
      compact,
    }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function updateJudgeIssueStatuses(
  sessionId: string,
  target: "cv" | "cover_letter",
  statuses: Record<string, JudgeIssueStatus>
): Promise<JudgeReportsStore> {
  const resp = await apiFetch(`/sessions/${sessionId}/judge-issues`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target, statuses }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function revertDocumentSnapshot(
  sessionId: string,
  target: "cv" | "cover_letter"
): Promise<SessionState> {
  const resp = await apiFetch(`/sessions/${sessionId}/revert`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify({ target }),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function exportDocument(
  sessionId: string,
  fmt: "md" | "docx" | "pdf",
  docType: "bundle" | "cv" | "cover_letter" = "bundle",
  compact = false,
  forceOverride = false,
  preserveStyle = true
): Promise<Blob> {
  const params = new URLSearchParams({
    doc_type: docType,
    compact: String(compact),
    preserve_style: String(preserveStyle),
    force_override: String(forceOverride),
  });
  const resp = await apiFetch(`/sessions/${sessionId}/export/${fmt}?${params.toString()}`, {
    method: "POST",
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.blob();
}

// --- Admin APIs ---
export async function fetchAdminOverview(): Promise<AdminOverviewResponse> {
  const resp = await apiFetch("/admin/overview");
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchAdminUsers(query = ""): Promise<AdminUserItem[]> {
  const params = new URLSearchParams();
  if (query.trim()) params.set("q", query.trim());
  const resp = await apiFetch(`/admin/users?${params.toString()}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function updateAdminUser(
  userId: string,
  payload: { role?: "user" | "admin"; is_active?: boolean }
): Promise<UserPublic> {
  const resp = await apiFetch(`/admin/users/${userId}`, {
    method: "PATCH",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(payload),
  });
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function fetchAdminSessions(userId = ""): Promise<AdminSessionItem[]> {
  const params = new URLSearchParams();
  if (userId) params.set("user_id", userId);
  const resp = await apiFetch(`/admin/sessions?${params.toString()}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}

export async function deleteAdminSession(sessionId: string): Promise<void> {
  const resp = await apiFetch(`/admin/sessions/${sessionId}`, { method: "DELETE" });
  if (!resp.ok) throw new Error(await parseError(resp));
}

export async function fetchAdminUsage(params: {
  range: "7d" | "30d" | "all";
  user_id?: string;
  model?: string;
  page?: number;
  page_size?: number;
}): Promise<AdminUsageResponse> {
  const q = new URLSearchParams({
    range: params.range,
    page: String(params.page ?? 1),
    page_size: String(params.page_size ?? 20),
  });
  if (params.user_id) q.set("user_id", params.user_id);
  if (params.model) q.set("model", params.model);
  const resp = await apiFetch(`/admin/usage?${q.toString()}`);
  if (!resp.ok) throw new Error(await parseError(resp));
  return resp.json();
}
