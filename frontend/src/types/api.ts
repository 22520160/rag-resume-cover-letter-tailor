export type SectionType =
  | "summary"
  | "experience"
  | "project"
  | "education"
  | "skill"
  | "certification"
  | "other";

export type ReqType = "must_have" | "nice_to_have" | "responsibility";
export type CoverageStatus = "matched" | "adjacent" | "missing";
export type UserDecision = "pending" | "accepted" | "rejected";
export type BlockType = "opening" | "body_match" | "body_adjacent" | "closing";
export type IssueSeverity = "error" | "warning";
export type OutputLanguage = "auto" | "en" | "vi";

export interface CvFact {
  fact_id: string;
  section: SectionType;
  role: string | null;
  period: string | null;
  content: string;
  metrics: string[];
  entities: string[];
  raw_span: string | null;
}

export interface JdReq {
  req_id: string;
  type: ReqType;
  content: string;
  keywords: string[];
}

export interface CoverageItem {
  req_id: string;
  status: CoverageStatus;
  matched_fact_ids: string[];
  rationale: string;
  gap_question: string | null;
}

export interface DiffItem {
  diff_id: string;
  section: string;
  original_fact_id: string;
  original_text: string;
  tailored_text: string;
  source_fact_ids: string[];
  req_ids: string[];
  coverage_basis: "matched" | "adjacent";
  change_reason: string;
  user_decision: UserDecision;
}

export interface CoverLetterBlock {
  block_id: string;
  block_type: BlockType;
  text: string;
  source_fact_ids: string[];
  req_ids: string[];
  user_decision: UserDecision;
}

export interface VerificationIssue {
  target_type: "cv_diff" | "cover_letter";
  target_id: string;
  severity: IssueSeverity;
  category:
    | "invalid_fact_id"
    | "ungrounded_metric"
    | "ungrounded_skill_or_tool"
    | "timeline_mismatch"
    | "missing_req_leakage"
    | "overclaim_adjacent";
  flagged_span: string;
  evidence_checked: string[];
  message: string;
}

export interface VerificationReport {
  passed: boolean;
  citation_validity_rate: number;
  total_items_checked: number;
  error_count: number;
  warning_count: number;
  issues: VerificationIssue[];
}

export interface SessionState {
  session_id: string;
  candidate_name: string;
  target_role: string;
  company_name: string;
  raw_cv: string;
  raw_jd: string;
  warnings: string[];
  cv_facts: CvFact[];
  jd_reqs: JdReq[];
  coverage: CoverageItem[];
  diffs: DiffItem[];
  cover_letter_blocks: CoverLetterBlock[];
  verification_report: VerificationReport | null;
  judge_reports?: JudgeReportsStore;
  edited_documents?: EditedDocumentsStore;
  previous_snapshots?: PreviousSnapshotsStore;
  output_language?: OutputLanguage;
  translations?: TranslationsCacheStore;
}

export interface SessionSummary {
  session_id: string;
  candidate_name: string;
  target_role: string;
  company_name: string;
  updated_at: string;
  jd_reqs_count: number;
  diffs_count: number;
  accepted_diffs_count: number;
  blocks_count: number;
  accepted_blocks_count: number;
  verified_passed: boolean | null;
}

export interface HealthStatus {
  status: string;
  llm_provider: string;
  embedding_provider: string;
  storage_backend: string;
  use_mock_llm: boolean;
}

export interface CandidateContact {
  full_name: string;
  email: string | null;
  phone: string | null;
  links: string[];
  location: string | null;
}

export interface AssembledBullet {
  fact_id: string;
  role: string | null;
  period: string | null;
  text: string;
  is_tailored: boolean;
  diff_id: string | null;
}

export interface AssembledSection {
  section: string;
  title: string;
  bullets: AssembledBullet[];
}

export interface AssembledCv {
  contact: CandidateContact;
  sections: AssembledSection[];
  markdown: string;
}

export interface AssembledCoverLetterBlock {
  block_id: string;
  block_type: string;
  text: string;
  source_fact_ids: string[];
}

export interface AssembledCoverLetter {
  contact: CandidateContact;
  subject: string;
  target_role: string;
  company_name: string;
  blocks: AssembledCoverLetterBlock[];
  markdown: string;
}

export interface OriginalCvStyle {
  source_format: "pdf" | "docx" | "md" | "text";
  primary_font: string;
  body_font_size_pt: number;
  heading_font_size_pt: number;
  name_font_size_pt: number;
  primary_color: string;
  accent_color: string;
  layout_columns: 1 | 2;
  left_column_ratio: number;
  section_order: string[];
  left_sections: string[];
  right_sections: string[];
  preserves_original_docx: boolean;
}

export interface AssembledDocumentsResponse {
  session_id: string;
  accepted_diffs_count: number;
  total_diffs_count: number;
  accepted_blocks_count: number;
  total_blocks_count: number;
  cover_letter_is_draft_preview?: boolean;
  cv: AssembledCv;
  cover_letter: AssembledCoverLetter;
  cv_html: string;
  cover_letter_html: string;
  original_style?: OriginalCvStyle | null;
  has_original_file?: boolean;
  original_file_ext?: string | null;
  previous_snapshots?: PreviousSnapshotsStore | null;
  output_language?: OutputLanguage;
  translations?: TranslationsCacheStore | null;
}

export type JudgeIssueStatus = "open" | "ignored" | "fixed";

export interface JudgeIssue {
  id: string;
  target: "cv" | "cover_letter";
  severity: "critical" | "warning";
  status: JudgeIssueStatus;
  excerpt: string;
  reason: string;
  suggestion: string;
}

export interface JudgeReport {
  target: "cv" | "cover_letter";
  groundedness_score: number;
  jd_alignment_score: number;
  ats_readability_score: number;
  tone_naturalness_score: number;
  overall_score: number;
  verdict: "PASS" | "NEEDS_REVIEW";
  summary: string;
  model_used: string;
  judged_at: string;
  stale: boolean;
  issues: JudgeIssue[];
}

export interface JudgeReportsStore {
  cv: JudgeReport | null;
  cover_letter: JudgeReport | null;
}

export interface EditedDocumentsStore {
  cv: AssembledCv | null;
  cover_letter: AssembledCoverLetter | null;
}

export interface CvSnapshot {
  content: AssembledCv;
  judge_report: JudgeReport | null;
  created_at: string;
}

export interface CoverLetterSnapshot {
  content: AssembledCoverLetter;
  judge_report: JudgeReport | null;
  created_at: string;
}

export interface PreviousSnapshotsStore {
  cv: CvSnapshot | null;
  cover_letter: CoverLetterSnapshot | null;
}

export interface TranslationCacheEntry {
  cv: AssembledCv;
  cover_letter: AssembledCoverLetter;
  updated_at: string;
}

export interface TranslationsCacheStore {
  vi: TranslationCacheEntry | null;
  en: TranslationCacheEntry | null;
}

export interface UserPublic {
  id: string;
  email: string;
  name: string;
  avatar_url: string | null;
  auth_provider: "google" | "email";
  role: "user" | "admin";
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
}

export interface AuthResponse {
  user: UserPublic;
  access_token: string;
}

export interface AuthConfig {
  google_enabled: boolean;
  google_client_id: string | null;
}

export interface ApiUsageLog {
  id: string;
  user_id: string | null;
  user_name: string | null;
  user_email: string | null;
  session_id: string | null;
  endpoint: string;
  provider: string;
  model: string;
  prompt_tokens: number;
  completion_tokens: number;
  total_tokens: number;
  estimated_cost_usd: number;
  latency_ms: number;
  status: "success" | "error";
  error_message: string | null;
  created_at: string;
}

export interface AdminUserItem {
  id: string;
  email: string;
  name: string;
  avatar_url: string | null;
  auth_provider: "google" | "email";
  role: "user" | "admin";
  is_active: boolean;
  created_at: string;
  last_login_at: string | null;
  sessions_count: number;
  total_tokens: number;
  total_cost_usd: number;
}

export interface AdminSessionItem {
  session_id: string;
  user_id: string | null;
  owner_name: string;
  owner_email: string;
  candidate_name: string;
  target_role: string;
  company_name: string;
  updated_at: string;
  jd_reqs_count: number;
  diffs_count: number;
  accepted_diffs_count: number;
  cv_judge_score: number | null;
  cl_judge_score: number | null;
  verified_passed: boolean | null;
}

export interface DailyUsagePoint {
  date: string;
  requests: number;
  tokens: number;
  cost_usd: number;
}

export interface BreakdownItem {
  key: string;
  subkey: string;
  requests: number;
  tokens: number;
  cost_usd: number;
}

export interface TopUserUsage {
  user_id: string | null;
  name: string;
  email: string;
  requests: number;
  tokens: number;
  cost_usd: number;
}

export interface AdminUsageResponse {
  range: string;
  total_requests: number;
  total_prompt_tokens: number;
  total_completion_tokens: number;
  total_tokens: number;
  total_cost_usd: number;
  error_rate: number;
  avg_latency_ms: number;
  daily_series: DailyUsagePoint[];
  by_model: BreakdownItem[];
  by_endpoint: BreakdownItem[];
  top_users: TopUserUsage[];
  logs: ApiUsageLog[];
  total_logs: number;
  page: number;
  page_size: number;
  available_models: string[];
}

export interface AdminOverviewResponse {
  total_users: number;
  active_users: number;
  total_sessions: number;
  total_judge_runs: number;
  total_api_requests: number;
  total_tokens: number;
  total_cost_usd: number;
  recent_sessions: AdminSessionItem[];
  recent_logs: ApiUsageLog[];
}
