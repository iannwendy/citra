/**
 * API client — v1.2 schema (2-layer: integrity mapping_status + source label).
 *
 * Base URL: import.meta.env.VITE_API_BASE_URL hoặc '/api' (Vite proxy).
 */

const BASE_URL = import.meta.env.VITE_API_BASE_URL || '/api';

// --- Enums / Literal Types ---

export type CitationType =
  | 'in_text'
  | 'numeric'
  | 'reference_list'
  | 'doi'
  | 'url'
  | 'unknown';

export type ValidationLabel =
  | 'verified'
  | 'metadata_error'
  | 'suspected_hallucination'
  | 'unresolved'
  | 'resource';

export type CitationMappingStatus =
  | 'matched'
  | 'missing_reference'
  | 'uncited_reference'
  | 'in_text_mismatch'
  | 'duplicate_reference'
  | 'ambiguous_mapping'
  | 'style_inconsistent'
  | 'unresolved';

// --- Sub-types ---

export interface MappingMethod {
  type: 'doi' | 'numeric_index' | 'author_year' | 'fuzzy' | 'none';
  confidence: number;
}

export interface CitationLink {
  occurrence_id: string;
  reference_id: string;
  method: string;
  confidence: number;
}

export interface HtmlPageMetaPayload {
  page_title?: string | null;
  citation_title?: string | null;
  citation_authors?: string[];
  authors?: string[];
  citation_doi?: string | null;
  doi?: string | null;
  published_year?: number | null;
  year?: number | string | null;
  site_name?: string | null;
  canonical_url?: string | null;
  is_soft_404?: boolean;
}

export interface MatchedSource {
  source: string; // 'crossref' | 'openalex' | 'dblp' | 'arxiv' | 'openlibrary' | 'europepmc' | 'local_db' | 'known_papers' | 'web_html_meta'
  matched_fields: string[];
  checked_at: string;
  url?: string | null;
  doi?: string | null;
  title?: string | null;
  authors?: string[];
  year?: string | null;
  venue?: string | null;
  confidence?: number;
  external_ids?: Record<string, string>;
}

export interface StyleProfile {
  style: 'APA_LIKE' | 'IEEE_LIKE' | 'MIXED' | 'UNKNOWN';
  confidence: number;
  apa_count: number;
  ieee_count: number;
  mixed_count: number;
  features: Record<string, boolean | number>;
  ratios: Record<string, number>;
  explanation: string;
}

export interface MappingStatusSummary {
  matched: number;
  missing_reference: number;
  uncited_reference: number;
  in_text_mismatch: number;
  duplicate_reference: number;
  ambiguous_mapping: number;
  style_inconsistent: number;
  unresolved: number;
}

export interface OverrideRecord {
  overridden_at: string;
  previous_label?: ValidationLabel;
  original_label?: ValidationLabel;
  previous_status?: CitationMappingStatus;
  original_status?: CitationMappingStatus;
  new_label?: ValidationLabel;
  overridden_label?: ValidationLabel;
  new_status?: CitationMappingStatus;
  overridden_status?: CitationMappingStatus;
  reason?: string;
  overridden_by?: string;
}

// --- Verdict (v1.2 — 2-layer) ---

export type UrlValidationStatus =
  | 'alive'
  | 'restricted_alive'
  | 'archived_alive'
  | 'dead_link'
  | 'fake_domain'
  | 'unchecked';

export interface Verdict {
  id?: number;
  citation_id: string;
  citation_raw: string;
  citation_type?: CitationType;
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
  cited_title?: string | null;
  cited_authors?: string[];
  cited_year?: string | number | null;
  cited_venue?: string | null;
  cited_doi?: string | null;
  // NEW v1.5: surrounding sentence/paragraph context (from PDF extraction)
  // Optional — older cached reports may not have this field populated.
  context?: string;
  // Integrity layer (linking/)
  mapping_status: CitationMappingStatus;
  mapping_confidence: number;
  citation_links?: CitationLink[];
  /** First edge only — kept for older consumers; prefer `citation_links`. */
  citation_link?: CitationLink;
  style_penalty?: number;
  domain_exception?: boolean;
  // Source layer (retrieval/)
  label: ValidationLabel;
  confidence: number;
  reasoning: string;
  triggered_rules: string[];
  mismatched_fields: string[];
  /** May be absent for older cached reports — callers should default to []. */
  matched_sources: MatchedSource[];
  url_status?: UrlValidationStatus | null;
  url_status_code?: number | null;
  archive_url?: string | null;
  cited_url?: string | null;
  html_meta?: HtmlPageMetaPayload | null;
  is_retracted?: boolean;
  is_incomplete_metadata?: boolean;
  citation_intent?: string | null;
  stance_label?: string | null;
  remediated_apa?: string | null;
  features?: {
    title_sim_fuzzy?: number;
    title_sim_semantic?: number;
    author_jaccard?: number;
    year_distance?: number;
    doi_exact_match?: boolean;
    doi_linebreak_repaired?: boolean;
    raw_extracted_doi?: string | null;
    source_consensus?: number;
    source_used?: string | null;
    agreed_sources?: string[];
    venue_sim?: number;
    content_alignment_score?: number;
    content_alignment_confidence?: string;
    content_is_aligned?: boolean;
    title_context_sim?: number;
    abstract_context_sim?: number | null;
    best_evidence_sentence?: string | null;
    best_evidence_score?: number | null;
    best_cited_sentence?: string | null;
    citation_intent?: string | null;
    stance_label?: string | null;
    cross_lingual_detected?: boolean;
    bridged_concepts?: string[];
    cross_lingual_title_detected?: boolean;
    cross_lingual_title_sim?: number;
    html_meta_title_sim?: number | null;
    html_meta?: HtmlPageMetaPayload | null;
    has_scholarly_candidate?: boolean;
    numeric_index?: number | null;
    sub_index?: string | null;
    composite_label?: string | null;
    context_source?: string | null;
    occurrence_alignments?: Array<{
      page: number;
      marker: string;
      focal_sentence: string;
      score: number;
      confidence: string;
      is_aligned: boolean;
      intent: string;
      stance: string;
      best_evidence_sentence?: string | null;
      cross_lingual_detected?: boolean;
      bridged_concepts?: string[];
    }>;
    url_status?: UrlValidationStatus | null;
    url_status_code?: number | null;
    archive_url?: string | null;
    is_retracted?: boolean;
    checked_url?: string | null;
    matched_sources?: MatchedSource[];
  };
  // Override / audit
  is_overridden: boolean;
  override_note?: string | null;
  overridden_by?: string | null;
  overridden_at?: string | null;
  override_record?: OverrideRecord;
}

// --- CIS ---

export interface CIS {
  score: number;
  components: Record<string, number>;
  weights_used: Record<string, number>;
  num_citations: number;
  num_unresolved: number;
  disclaimer: string;
  is_unscannable?: boolean;
  risk_level?: string | null;
}

// --- Full Report ---

export interface DocumentDiagnostics {
  is_scanned_pdf: boolean;
  scanned_pages_count: number;
  total_extractable_chars: number;
  avg_chars_per_page: number;
  parser_used?: string | null;
  warning_code?: string | null;
  warning_message?: string | null;
  warning_message_en?: string | null;
  warning_message_vi?: string | null;
  is_unscannable?: boolean;
  parser_warnings?: string[];
  ocr_pages_recovered?: number[];
  legacy_encoding_detected?: string | null;
  legacy_encoding_pages_count?: number;
}

export interface RevisionChangeItem {
  citation_raw: string;
  composite_label?: string | null;
  before_label: string;
  after_label: string;
  transition: string;
}

export interface RevisionDiffData {
  has_previous_revision: boolean;
  is_same_manuscript_family?: boolean;
  previous_essay_id?: number;
  previous_filename?: string;
  previous_uploaded_at?: string | null;
  current_essay_id: number;
  current_filename: string;
  current_uploaded_at?: string | null;
  cis_before?: number;
  cis_after?: number;
  cis_delta?: number;
  counts_before?: {
    total: number;
    verified: number;
    metadata_error: number;
    suspected_hallucination: number;
    unresolved: number;
    resource?: number;
    incomplete_metadata?: number;
  };
  counts_after?: {
    total: number;
    verified: number;
    metadata_error: number;
    suspected_hallucination: number;
    unresolved: number;
    resource?: number;
    incomplete_metadata?: number;
  };
  counts_delta?: {
    total: number;
    verified: number;
    metadata_error: number;
    suspected_hallucination: number;
    unresolved: number;
    resource?: number;
    incomplete_metadata?: number;
  };
  resolved_issues_count?: number;
  persisting_issues_count?: number;
  new_issues_count?: number;
  resolved_issues?: RevisionChangeItem[];
  persisting_issues?: RevisionChangeItem[];
  new_issues?: RevisionChangeItem[];
  citation_changes?: RevisionChangeItem[];
  available_revisions?: Array<{
    essay_id: number;
    filename: string;
    uploaded_at: string | null;
    cis_score: number;
    num_verdicts: number;
    is_same_stem: boolean;
  }>;
}

export interface SandboxAclPaperItem {
  index: number;
  paper_id?: number | null;
  title: string;
  authors: string[];
  authors_text: string;
  year: string;
  venue: string;
  doi: string;
  abstract?: string;
  source?: string;
  cite_in_text: boolean;
  include_in_references: boolean;
  in_text_year_override: string;
  in_text_context: string;
  mutation_preset?: string;
  preview_in_text_apa?: string;
  preview_reference?: string;
  original?: {
    title: string;
    authors_text: string;
    year: string;
    venue: string;
    doi: string;
  };
}

export interface SandboxAclSampleResponse {
  count: number;
  style: string;
  database_total_papers: number;
  items: SandboxAclPaperItem[];
}

export interface SandboxGeneratePdfResponse {
  essay_id: number;
  filename: string;
  num_pages: number;
  in_text_count: number;
  references_count: number;
  in_text_markers_preview: string[];
  references_preview: string[];
  pdf_base64: string;
  status: string;
}

export interface SandboxInstantVerdictItem {
  index: number;
  citation_raw: string;
  cited_title?: string | null;
  cited_authors?: string[];
  cited_year?: number | string | null;
  cited_venue?: string | null;
  cited_doi?: string | null;
  cited_url?: string | null;
  label: string;
  confidence: number;
  mapping_status: string;
  mapping_note: string;
  reasoning: string;
  reasoning_en?: string | null;
  reasoning_vi?: string | null;
  is_invalid_input?: boolean;
  triggered_rules: string[];
  mismatched_fields: string[];
  matched_source?: MatchedSource | null;
  matched_sources?: MatchedSource[];
  url_status?: UrlValidationStatus | null;
  url_status_code?: number | null;
  archive_url?: string | null;
  is_retracted?: boolean;
  html_meta?: HtmlPageMetaPayload | null;
  features?: Verdict['features'];
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
  sources_succeeded?: string[];
  used_local_db?: boolean;
  remediated_apa?: string | null;
}

export interface SandboxInstantVerifyResponse {
  elapsed_seconds: number;
  total: number;
  summary: {
    verified: number;
    metadata_error: number;
    suspected_hallucination: number;
    layer1_linking_issues: number;
    incomplete_metadata?: number;
    resource?: number;
    unresolved?: number;
  };
  results: SandboxInstantVerdictItem[];
  remediation?: RemediatedBibliographyResponse | null;
  remediated_apa?: string | null;
}

export interface AnalysisReport {
  essay_id: number;
  filename: string;
  num_pages: number;
  num_citations: number;
  num_references?: number;
  created_at?: string | null;
  uploaded_at?: string | null;
  class_id?: number | null;
  owner_username?: string | null;
  student_username?: string | null;
  job_status?: string;
  incomplete_metadata_count?: number;
  extracted_citations?: Citation[];
  // v1.2 new fields
  style_profile: StyleProfile;
  linking_summary: MappingStatusSummary;
  // Existing
  verdicts: Verdict[];
  references?: Citation[];
  cis: CIS;
  document_diagnostics?: DocumentDiagnostics;
  revision_diff?: RevisionDiffData | null;
  disclaimer: string;
}

// --- Progress snapshot (returned by GET /essays/{id}/status) ---

export interface EssayStatus {
  status: 'queued' | 'processing' | 'completed' | 'failed';
  step: string;          // one of the 8 step keys
  step_index: number;   // 0..7
  total_steps: number;
  message: string;
  step_label?: string | null;
  citations_found: number;
  references_found: number;
  linked: number;
  /** Per-database status: 'ok' | 'partial' | 'failed:N' | 'pending' */
  sources_queried: Record<string, string>;
  elapsed_seconds: number;
  finished_at: number | null;
  error: string | null;
  queue_position?: number | null;
  document_diagnostics?: DocumentDiagnostics | null;
  quota_charged?: boolean;
  cis_score?: number | null;
  total_citations?: number | null;
  flagged_count?: number | null;
}

// --- Upload ---

export interface UploadResponse {
  essay_id: number;
  filename: string;
  num_pages: number;
  num_citations: number;
  citations: Citation[];
  summary: {
    status?: string;
    queue_position?: number | null;
    cis_score?: number | null;
    num_unresolved?: number;
  };
}

export interface GrobidHealthStatus {
  available?: boolean;
  status?: string;
  url?: string | null;
  latency_ms?: number | null;
}

export interface HealthResponse {
  status: string;
  version: string;
  disclaimer: string;
  demo_mode?: boolean;
  grobid?: GrobidHealthStatus | null;
}

// --- Citation (from extraction) ---

export interface Citation {
  id?: number;
  reference_id?: string;
  raw_text: string;
  citation_type: CitationType;
  style: string;
  authors: string[];
  year?: string | null;
  title?: string | null;
  venue?: string | null;
  doi?: string | null;
  url?: string | null;
  page_num: number;
  confidence: number;
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
  // NEW v1.16 — surrounding PDF text of the citation, shown in the Document
  // Inspector. Optional — older reports have no context.
  context?: string | null;
  // NEW v1.7 — linking layer for Citations tab
  mapping_status?: CitationMappingStatus;
  mapping_confidence?: number;
  /**
   * NEW v1.9 — EVERY reference this occurrence cites. A single occurrence can
   * cite several at once ("[9, 10]" → ref-0009 AND ref-0010), so the scalar
   * ``citation_link`` below is only the first edge. Read this field; fall back
   * to ``[citation_link]`` for reports produced before v1.9.
   */
  citation_links?: CitationLink[];
  /** First edge only — kept for older consumers. Prefer ``citation_links``. */
  citation_link?: CitationLink;
  // NEW v1.8 — References tab: how often this reference entry is cited in
  // the body text (0 = never cited). ``cited_on_pages`` lists the 1-indexed
  // page numbers where those in-text occurrences were found.
  cited_in_text_count?: number;
  cited_on_pages?: number[];
}

// --- Override request ---

export interface OverrideRequest {
  verdict_id: string;
  new_label: ValidationLabel;
  new_mapping_status?: CitationMappingStatus;
  reason?: string;
}

// --- Essay list (matches backend /api/essays response) ---

export interface EssaySummary {
  id: number;
  filename: string;
  num_pages: number;
  uploaded_at: string;
  user_id: number;
  class_id?: number | null;
  class_name?: string | null;
  owner_username?: string | null;
  duplicate_ids?: number[];
  cis_score?: number | null;
  num_citations?: number;
  num_verdicts?: number;
  num_verified?: number;
  incomplete_metadata_count?: number;
  job_status?: 'queued' | 'processing' | 'completed' | 'failed' | string;
  job_error?: string | null;
  job_attempt_count?: number;
  quota_charged?: boolean;
}

// --- Aggregate essay stats (GET /essays/stats, contract C2) ---

export interface EssayStats {
  total_essays: number;
  total_citations: number;
  verified: number;
  metadata_error: number;
  suspected_hallucination: number;
  unresolved: number;
  resource: number;
  incomplete_metadata?: number;
}

// --- Phase 6.1: Cryptographic Shareable Verification Links & Public Audit Receipt ---

export interface EssayShareLinkResponse {
  essay_id: number;
  share_token: string;
  share_url: string;
  verification_url?: string;
  qr_matrix?: number[][];
  receipt_id: string;
  signature_prefix?: string;
  expires_at: string;
}

export interface RevokeShareLinkResponse {
  status: string;
  essay_id: number;
  revoked_count: number;
}

export interface EssayShareStatusResponse {
  essay_id: number;
  has_active_share: boolean;
  active_count: number;
  latest_expires_at: string | null;
}

export interface SharedVerdictItem {
  reference_id: string;
  citation_id?: string;
  raw_text: string;
  citation_raw?: string;
  label: ValidationLabel;
  confidence: number;
  mapping_status?: string;
  explanation: string;
  reasoning?: string;
  triggered_rules: string[];
  mismatched_fields?: string[];
  matched_source?: MatchedSource | null;
  matched_sources?: MatchedSource[];
  url_status?: UrlValidationStatus | null;
  url_status_code?: number | null;
  archive_url?: string | null;
  cited_url?: string | null;
  is_retracted?: boolean;
  html_meta?: HtmlPageMetaPayload | null;
  features?: Verdict['features'];
  numeric_index?: number | null;
  sub_index?: string | null;
  composite_label?: string | null;
}

export interface SharedEssayReport {
  essay_id: number;
  filename: string;
  created_at: string;
  num_pages: number;
  num_citations: number;
  cis: CIS;
  style_profile: StyleProfile;
  receipt_id: string;
  share_token?: string;
  share_url?: string;
  verification_url?: string;
  qr_matrix?: number[][];
  signature_prefix?: string;
  verified_at: string;
  expires_at?: string;
  disclaimer: string;
  verdict_counts: {
    verified: number;
    metadata_error: number;
    suspected_hallucination: number;
    unresolved: number;
    resource: number;
    incomplete_metadata?: number;
  };
  document_diagnostics?: DocumentDiagnostics | null;
  verdicts: SharedVerdictItem[];
}

// --- Cache stats (admin) ---

export interface CacheStats {
  total: number;
  by_source: Record<string, number>;
  total_hits: number;
  avg_hit_count: number;
  max_entries?: number;
  hit_rate_percent?: number;
  persistent_entries?: number;
  expired_entries?: number;
  persistent_hits?: number;
  session_hits?: number;
  session_misses?: number;
  session_hit_rate_percent?: number;
  wave0_entries?: number;
  negative_cache_entries?: number;
  singleflight_coalesced?: number;
  local_papers_count?: number;
  local_queries_count?: number;
  local_hits_count?: number;
  local_hit_rate_percent?: number;
  local_corpus_by_source?: Record<string, number>;
}

export interface CacheClearResponse {
  deleted_count: number;
}

// --- Helpers ---

export interface ApiError extends Error {
  status?: number;
  error_code?: string;
  request_id?: string;
}

const PUBLIC_AUTH_PATH_RE =
  /^(\/auth\/(login|google|register|activate|forgot-password|reset-password|resend-activation|verify-reset-token)|\/essays\/sandbox\/public-verify|\/essays\/shared\/|\/health)(\b|\/|\?|$)/;

const DEACTIVATED_ACCOUNT_RE = /account is deactivated|ACCOUNT_DEACTIVATED/i;

function readStoredToken(): string | null {
  try {
    return localStorage.getItem('token') || sessionStorage.getItem('token');
  } catch {
    return null;
  }
}

function persistRotatedToken(token: string): void {
  try {
    if (sessionStorage.getItem('token') && !localStorage.getItem('token')) {
      sessionStorage.setItem('token', token);
    } else {
      localStorage.setItem('token', token);
    }
  } catch {
    // Ignore storage errors
  }
}

function clearStoredTokens(): void {
  try {
    localStorage.removeItem('token');
  } catch {
    // Ignore storage errors
  }
  try {
    sessionStorage.removeItem('token');
  } catch {
    // Ignore storage errors
  }
}

function parseFastApiValidationArray(items: unknown[]): string {
  return items
    .map((d) => {
      if (typeof d === 'string') return d.trim();
      if (d && typeof d === 'object') {
        const entry = d as { loc?: unknown[]; msg?: string };
        const msg = typeof entry.msg === 'string' ? entry.msg.trim() : '';
        const loc = Array.isArray(entry.loc)
          ? entry.loc
              .filter((part) => part !== 'body' && part !== 'query' && part !== 'path')
              .map(String)
              .join('.')
          : '';
        return loc && msg ? `${loc}: ${msg}` : msg;
      }
      return '';
    })
    .filter(Boolean)
    .join('; ');
}

function parseErrorPayload(
  payload: unknown,
  status: number,
): { detail: string | null; errorCode?: string; requestId?: string } {
  if (!payload || typeof payload !== 'object') {
    return { detail: null };
  }
  const err = payload as Record<string, unknown>;
  let errorCode =
    typeof err.error_code === 'string' && err.error_code.trim()
      ? err.error_code.trim()
      : undefined;
  const requestId =
    typeof err.request_id === 'string' && err.request_id.trim()
      ? err.request_id.trim()
      : undefined;

  let detail: string | null = null;
  if (typeof err.detail === 'string' && err.detail.trim()) {
    detail = err.detail.trim();
  } else if (Array.isArray(err.detail)) {
    const joined = parseFastApiValidationArray(err.detail);
    if (joined) detail = joined;
  } else if (
    err.detail &&
    typeof err.detail === 'object' &&
    typeof (err.detail as Record<string, unknown>).message === 'string'
  ) {
    const dObj = err.detail as Record<string, unknown>;
    const code = typeof dObj.code === 'string' ? dObj.code.trim() : undefined;
    if (code && !errorCode) errorCode = code;
    detail = code
      ? `${code}: ${String(dObj.message).trim()}`
      : String(dObj.message).trim();
  } else if (typeof err.message === 'string' && err.message.trim()) {
    detail = err.message.trim();
  } else if (typeof err.error === 'string' && err.error.trim()) {
    detail = err.error.trim();
  }

  if (!detail && errorCode) {
    detail = `${errorCode} (HTTP ${status})`;
  }
  return { detail, errorCode, requestId };
}

function buildApiError(
  message: string,
  status: number,
  errorCode?: string,
  requestId?: string,
): ApiError {
  const err = new Error(message) as ApiError;
  err.status = status;
  if (errorCode) err.error_code = errorCode;
  if (requestId) err.request_id = requestId;
  return err;
}

function notifyUnauthorizedIfProtected(
  path: string,
  status: number,
  detailText?: string | null,
): void {
  if (PUBLIC_AUTH_PATH_RE.test(path)) return;
  const isDeactivated403 =
    status === 403 && Boolean(detailText && DEACTIVATED_ACCOUNT_RE.test(detailText));
  if (status !== 401 && !isDeactivated403) return;
  clearStoredTokens();
  if (typeof window !== 'undefined') {
    window.dispatchEvent(new CustomEvent('citra:unauthorized'));
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  const token = readStoredToken();
  const headers: Record<string, string> = {
    ...(init?.headers as Record<string, string> | undefined),
  };
  if (token && !headers['Authorization']) {
    headers['Authorization'] = `Bearer ${token}`;
  }
  const resp = await fetch(`${BASE_URL}${path}`, {
    ...init,
    headers,
  });
  if (!resp.ok) {
    const text = await resp.text();
    let parsedDetail: string | null = null;
    let errorCode: string | undefined;
    let requestId: string | undefined;
    try {
      const err = JSON.parse(text);
      const parsed = parseErrorPayload(err, resp.status);
      parsedDetail = parsed.detail;
      errorCode = parsed.errorCode;
      requestId = parsed.requestId;
    } catch {
      // Keep raw text when body is not JSON
    }
    notifyUnauthorizedIfProtected(path, resp.status, parsedDetail ?? text);
    throw buildApiError(
      `API ${resp.status}: ${parsedDetail ?? text}`,
      resp.status,
      errorCode,
      requestId,
    );
  }
  return resp.json();
}

/**
 * Auth-specific request helper that extracts human-readable FastAPI `detail`
 * messages instead of raw JSON strings.
 */
async function authRequest<T>(path: string, init?: RequestInit): Promise<T> {
  const resp = await fetch(`${BASE_URL}${path}`, init);
  if (!resp.ok) {
    let detail = `Request failed (HTTP ${resp.status})`;
    let errorCode: string | undefined;
    let requestId: string | undefined;
    try {
      const contentType = resp.headers.get('content-type') ?? '';
      if (contentType.includes('application/json')) {
        const err = await resp.json();
        const parsed = parseErrorPayload(err, resp.status);
        errorCode = parsed.errorCode;
        requestId = parsed.requestId;
        if (
          err?.detail &&
          typeof err.detail === 'object' &&
          !Array.isArray(err.detail) &&
          typeof err.detail.message === 'string' &&
          typeof err.detail.code === 'string'
        ) {
          detail = `HTTP ${resp.status} (${err.detail.code}): ${err.detail.message}`;
        } else if (parsed.detail) {
          detail = parsed.detail;
        }
      } else {
        const text = (await resp.text()).trim();
        if (text) detail = text;
      }
    } catch {
      // Keep fallback message
    }
    notifyUnauthorizedIfProtected(path, resp.status, detail);
    throw buildApiError(detail, resp.status, errorCode, requestId);
  }
  return resp.json();
}

/**
 * Fetch the analysis report, tolerating HTTP 425 (pipeline still running).
 * Returns null when the backend returns 425 so callers can detect "not ready yet".
 *
 * Accepts an optional `signal` (from AbortController) so polling callers can
 * cancel in-flight fetches on unmount or essayId change.
 */
async function getReportOrNull(
  id: number,
  options?: { signal?: AbortSignal },
): Promise<AnalysisReport | null> {
  const token = readStoredToken();
  const path = `/essays/${id}/report`;
  const resp = await fetch(`${BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
    signal: options?.signal,
  });
  if (resp.status === 425) {
    return null;  // still processing
  }
  if (!resp.ok) {
    const errText = await resp.text();
    let parsedDetail: string | null = null;
    let errorCode: string | undefined;
    let requestId: string | undefined;
    try {
      const parsed = parseErrorPayload(JSON.parse(errText), resp.status);
      parsedDetail = parsed.detail;
      errorCode = parsed.errorCode;
      requestId = parsed.requestId;
    } catch {
      // Keep raw text
    }
    notifyUnauthorizedIfProtected(path, resp.status, parsedDetail ?? errText);
    throw buildApiError(
      `API ${resp.status}: ${parsedDetail ?? errText}`,
      resp.status,
      errorCode,
      requestId,
    );
  }
  return resp.json();
}

// --- Endpoints ---

// --- User types ---

export type PlanTier = 'basic' | 'pro' | 'ultra';
export type BillingCycle = 'monthly' | 'annual';

export interface UserQuota {
  monthly_uploads_used: number;
  monthly_uploads_limit: number;
  monthly_uploads_remaining: number;
  max_file_size_mb: number;
  max_pages_per_pdf: number;
  max_citations_per_essay: number;
  max_batch_files: number;
  allowed_export_formats: Array<'json' | 'csv' | 'pdf' | 'docx'>;
  allow_batch_upload: boolean;
  allow_deep_inspector: boolean;
  allow_serpapi_fallback: boolean;
  quota_reset_at: string;
}

export interface PlanCatalogItem {
  tier: PlanTier;
  name: string;
  tagline_en: string;
  tagline_vi: string;
  badge_en: string | null;
  badge_vi: string | null;
  highlighted: boolean;
  monthly_price_usd: number;
  annual_price_usd: number;
  annual_monthly_equiv_usd: number;
  annual_savings_usd: number;
  annual_discount_pct: number;
  max_uploads_per_month: number;
  max_file_size_mb: number;
  max_pages_per_pdf: number;
  max_citations_per_essay: number;
  max_batch_files: number;
  max_classes: number;
  history_retention_days: number;
  allowed_export_formats: string[];
  allow_batch_upload: boolean;
  allow_deep_inspector: boolean;
  allow_serpapi_fallback: boolean;
  priority_processing: boolean;
  features_en: string[];
  features_vi: string[];
  limitations_en: string[];
  limitations_vi: string[];
}

export interface SubscriptionSummary {
  plan_tier: PlanTier;
  plan_name: string;
  billing_cycle: BillingCycle | null;
  subscription_status: string;
  cancel_at_period_end: boolean;
  current_period_start: string | null;
  current_period_end: string | null;
  quota: UserQuota;
}

export type PaymentMethodType =
  | 'vnpay'
  | 'promo_waiver'
  | 'card'
  | 'apple_pay'
  | 'google_pay';

export interface VNPayBankOption {
  code: string;
  name: string;
  type: 'gateway' | 'qr' | 'atm' | 'intcard';
  logo_label?: string;
}

export interface VNPaySandboxTestCard {
  bank: string;
  card_number: string;
  card_holder: string;
  issue_date: string;
  otp: string;
  scenario: string;
  expected_response_code: string;
}

export type VNPayMode = 'live' | 'sandbox' | 'simulated_sandbox' | 'disabled';

export interface VNPayCheckoutMetadata {
  enabled: boolean;
  mode?: VNPayMode;
  version: string;
  tmn_code: string;
  curr_code: string;
  usd_to_vnd_rate: number;
  amount_vnd: number;
  vnp_amount: number;
  vnp_txn_ref: string | null;
  external_redirect?: boolean;
  supported_banks: VNPayBankOption[];
  sandbox_test_cards: VNPaySandboxTestCard[];
}

export interface VNPayPaymentUrlResponse {
  session_id: string;
  payment_url: string;
  vnp_txn_ref: string;
  vnp_amount: number;
  amount_vnd: number;
  amount_usd: number;
  usd_to_vnd_rate: number;
  bank_code: string | null;
  tmn_code: string;
  create_date: string;
  expire_date: string;
  order_info: string;
  external_redirect: boolean;
  vnp_params: Record<string, string>;
  supported_banks: VNPayBankOption[];
  sandbox_test_cards: VNPaySandboxTestCard[];
}

export interface VNPaySandboxAuthorizeResponse {
  status: string;
  is_verified: boolean;
  is_success: boolean;
  vnp_response_code: string;
  message_vi: string;
  message_en: string;
  vnp_txn_ref: string;
  vnp_transaction_no: string;
  vnp_bank_code: string;
  vnp_card_type: string;
  amount_vnd: number;
  vnp_params: Record<string, string>;
  return_url: string;
  transaction: BillingTransactionItem;
  subscription?: SubscriptionSummary;
  user?: User;
}

export interface BillingTransactionItem {
  id: number;
  user_id: number;
  stripe_session_id: string;
  stripe_payment_intent_id: string | null;
  plan_tier: PlanTier;
  plan_name: string;
  billing_cycle: BillingCycle;
  subtotal_usd?: number;
  discount_usd?: number;
  promo_code?: string | null;
  amount_usd: number;
  amount_vnd?: number;
  subtotal_vnd?: number;
  discount_vnd?: number;
  usd_to_vnd_rate?: number;
  currency: string;
  status: string;
  payment_mode: string;
  payment_method?: PaymentMethodType | string;
  card_brand: string | null;
  card_last4: string | null;
  billing_country?: string | null;
  billing_zip?: string | null;
  vnp_txn_ref?: string | null;
  vnp_transaction_no?: string | null;
  vnp_bank_code?: string | null;
  vnp_card_type?: string | null;
  vnp_response_code?: string | null;
  created_at: string | null;
  paid_at: string | null;
}

export interface CheckoutSessionResponse {
  session_id: string;
  checkout_url: string;
  mode:
    | 'vnpay_pending'
    | 'vnpay_sandbox'
    | 'vnpay_live'
    | 'promo_waiver'
    | 'stripe_live'
    | 'stripe_test'
    | 'stripe_demo';
  vnpay_enabled?: boolean;
  vnpay_mode?: VNPayMode;
  plan_tier: PlanTier;
  plan_name: string;
  billing_cycle: BillingCycle;
  subtotal_usd?: number;
  discount_usd?: number;
  promo_code?: string | null;
  amount_usd: number;
  amount_vnd?: number;
  usd_to_vnd_rate?: number;
  transaction_id: number;
}

export interface AppliedPromoDetails {
  code: string;
  description: string | null;
  discount_type: 'percent' | 'fixed';
  discount_value: number;
  max_discount_usd: number | null;
  discount_usd: number;
}

export interface CheckoutSessionDetails {
  session_id: string;
  transaction_id?: number;
  status: string;
  payment_mode: string;
  payment_method?: PaymentMethodType | string | null;
  card_brand?: string | null;
  card_last4?: string | null;
  invoice_number?: string | null;
  vnp_txn_ref?: string | null;
  vnp_transaction_no?: string | null;
  vnp_bank_code?: string | null;
  vnp_card_type?: string | null;
  vnp_response_code?: string | null;
  completed_at?: string | null;
  paid_at?: string | null;
  created_at?: string | null;
  merchant_name: string;
  customer_email: string;
  customer_name: string;
  plan_tier: PlanTier;
  plan_name: string;
  billing_cycle: BillingCycle;
  subtotal_usd?: number;
  discount_usd?: number;
  promo_code?: string | null;
  promo_details?: AppliedPromoDetails | null;
  amount_usd: number;
  subtotal_vnd?: number;
  discount_vnd?: number;
  amount_vnd?: number;
  usd_to_vnd_rate?: number;
  monthly_equivalent_usd: number;
  annual_savings_usd: number;
  currency: string;
  supported_payment_methods?: string[];
  supported_card_brands?: string[];
  vnpay?: VNPayCheckoutMetadata;
  vnpay_enabled?: boolean;
  vnpay_mode?: VNPayMode;
  features_en: string[];
  features_vi: string[];
}

export interface PromoCodeItem {
  id: number;
  code: string;
  description: string | null;
  discount_type: 'percent' | 'fixed';
  discount_value: number;
  max_discount_usd: number | null;
  min_amount_usd: number;
  applicable_tiers: 'all' | 'pro' | 'ultra';
  applicable_cycles: 'all' | 'monthly' | 'annual';
  max_uses: number | null;
  max_uses_per_user: number;
  used_count: number;
  is_active: boolean;
  is_expired: boolean;
  is_exhausted: boolean;
  effective_status: 'active' | 'inactive' | 'expired' | 'exhausted';
  expires_at: string | null;
  created_by: number | null;
  created_at: string | null;
  updated_at: string | null;
}

export interface PromoSummaryStats {
  total_codes: number;
  active_codes: number;
  total_redemptions: number;
  total_discount_usd: number;
}

export interface PromoCodeCreatePayload {
  code?: string | null;
  description?: string | null;
  discount_type: 'percent' | 'fixed';
  discount_value: number;
  max_discount_usd?: number | null;
  min_amount_usd?: number;
  applicable_tiers?: 'all' | 'pro' | 'ultra';
  applicable_cycles?: 'all' | 'monthly' | 'annual';
  max_uses?: number | null;
  max_uses_per_user?: number;
  is_active?: boolean;
  expires_at?: string | null;
}

export interface PromoCodeUpdatePayload {
  description?: string | null;
  discount_type?: 'percent' | 'fixed';
  discount_value?: number;
  max_discount_usd?: number | null;
  min_amount_usd?: number;
  applicable_tiers?: 'all' | 'pro' | 'ultra';
  applicable_cycles?: 'all' | 'monthly' | 'annual';
  max_uses?: number | null;
  max_uses_per_user?: number;
  is_active?: boolean;
  expires_at?: string | null;
}

export interface User {
  id: number;
  username: string;
  email: string | null;
  full_name: string | null;
  role: 'user' | 'teacher' | 'admin';
  is_active: boolean;
  auth_provider?: string;
  google_linked?: boolean;
  has_password?: boolean;
  can_set_username?: boolean;
  needs_onboarding?: boolean;
  avatar_url: string | null;
  last_login_at: string | null;
  created_at: string | null;
  institution: string | null;
  can_override_verdicts: boolean;
  plan_tier?: PlanTier;
  billing_cycle?: BillingCycle | null;
  subscription_status?: string;
  cancel_at_period_end?: boolean;
  current_period_end?: string | null;
  quota?: UserQuota | null;
  privacy_consented_at?: string | null;
  privacy_policy_version?: string | null;
  is_demo?: boolean;
  demo_mode?: boolean;
}

export interface GoogleConfigResponse {
  enabled: boolean;
  client_id: string | null;
  demo_mode?: boolean;
}

export interface AuthConfigResponse {
  demo_mode?: boolean;
  demo_users_enabled?: boolean;
  google_enabled?: boolean;
  google_client_id?: string | null;
}

export interface GoogleLoginPayload {
  credential?: string;
  access_token?: string;
  code?: string;
  redirect_uri?: string;
  privacy_consent?: boolean;
  privacy_policy_version?: string;
}

export interface UserCreate {
  username: string;
  password: string;
  email?: string | null;
  full_name?: string | null;
  role?: 'user' | 'teacher' | 'admin';
  plan_tier?: PlanTier | null;
  is_active?: boolean;
  institution?: string | null;
  can_override_verdicts?: boolean;
}

export interface UserUpdate {
  username?: string | null;
  password?: string | null;
  email?: string | null;
  full_name?: string | null;
  role?: 'user' | 'teacher' | 'admin' | null;
  plan_tier?: PlanTier | null;
  is_active?: boolean | null;
  institution?: string | null;
  can_override_verdicts?: boolean | null;
}

export interface UserSelfUpdate {
  username?: string | null;
  email?: string | null;
  current_password?: string | null;
  full_name?: string | null;
  complete_onboarding?: boolean | null;
  privacy_consent?: boolean | null;
  privacy_policy_version?: string | null;
}

export interface DeleteMyAccountPayload {
  current_password?: string;
  confirm_username?: string;
}

export interface PasswordChange {
  current_password?: string | null;
  new_password: string;
}

export interface RegisterPayload {
  username: string;
  email: string;
  password: string;
  full_name?: string;
  institution?: string;
  lang?: string;
  privacy_consent?: boolean;
  privacy_policy_version?: string;
}

export interface RegisterResponse {
  message: string;
  username: string;
  email: string;
  requires_activation: boolean;
  email_sent: boolean;
}

export interface ActivateAccountResponse {
  message: string;
  username: string;
  email: string;
  activated: boolean;
  already_active: boolean;
}

export interface VerifyResetTokenResponse {
  valid: boolean;
  username?: string | null;
  email?: string | null;
  reason?: string | null;
  message: string;
}

// --- Class types (v1.15 / Phase 3) ---

export interface Class {
  id: number;
  name: string;
  description: string | null;
  join_code?: string | null;
  teacher_id: number;
  teacher_username: string;
  created_at: string;
  student_count: number;
  essay_count: number;
}

export interface SharedHallucinationItem {
  citation_raw: string;
  label: string;
  student_count: number;
  occurrence_count: number;
  students: string[];
  essay_ids: number[];
  is_shared: boolean;
}

export interface TriggeredRuleStat {
  rule_id: string;
  count: number;
}

export interface ClassAnalytics {
  class_id: number;
  class_name: string;
  join_code?: string | null;
  total_students: number;
  total_essays: number;
  failed_essays?: number;
  queued_essays?: number;
  avg_cis: number;
  recency_5yr_ratio: number;
  cis_distribution: Record<string, number>;
  verdict_breakdown: Record<string, number>;
  top_triggered_rules: TriggeredRuleStat[];
  shared_hallucinations: SharedHallucinationItem[];
}

export interface ClassCreate {
  name: string;
  description?: string;
}

export interface ClassUpdate {
  name?: string;
  description?: string;
}

export interface ClassStudent {
  id: number;
  username: string;
  email: string | null;
  full_name: string | null;
  is_active: boolean;
}

export interface ClassEssay {
  id: number;
  filename: string;
  uploaded_at: string;
  user_id: number | null;
  username: string | null;
  num_pages: number;
  job_status?: 'queued' | 'processing' | 'completed' | 'failed' | string;
  job_error?: string | null;
  job_attempt_count?: number;
  quota_charged?: boolean;
  cis_score?: number | null;
}

export interface TeacherDashboard {
  total_classes: number;
  total_students: number;
  total_essays: number;
  pending_reviews: number;
  classes: Class[];
}

// --- Phase 4: Teacher pending reviews + Admin system health/audit ---

export interface PendingVerdict {
  verdict_id: number;
  essay_id: number;
  filename: string;
  student_username: string | null;
  student_name?: string | null;
  class_id?: number | null;
  class_name?: string | null;
  citation_raw?: string;
  label: ValidationLabel | string;
  confidence: number;
  reasoning: string;
  validated_at: string;
  triggered_rules?: string[];
  mismatched_fields?: string[];
  composite_label?: string | null;
  numeric_index?: number | null;
  sub_index?: string | null;
  url_status?: UrlValidationStatus | null;
  url_status_code?: number | null;
  archive_url?: string | null;
  cited_url?: string | null;
  html_meta?: HtmlPageMetaPayload | null;
  is_retracted?: boolean;
  is_overridden?: boolean;
  override_note?: string | null;
  overridden_by?: string | null;
  overridden_at?: string | null;
  matched_sources?: MatchedSource[];
  features?: Verdict['features'];
}

export type CircuitBreakerState = 'closed' | 'open' | 'half_open';

export interface UpstreamSourceHealth {
  state: CircuitBreakerState;
  consecutive_failures: number;
  total_calls: number;
  success_count: number;
  timeout_count: number;
  http_429_count: number;
  http_5xx_count: number;
  ema_latency_ms: number;
  avg_latency_ms?: number | null;
  p95_latency_ms?: number | null;
  has_latency_sample?: boolean;
  failure_count?: number;
  total_failures?: number;
  open_remaining_seconds: number;
  cooldown_remaining_s?: number;
  last_error?: string | null;
  last_status_code?: number | null;
  last_failure_at?: number | null;
  last_success_at?: number | null;
  circuit_open?: boolean;
}

export interface SystemHealth {
  status: string;
  upstream_status?: 'ok' | 'degraded' | string;
  degraded_sources?: string[];
  checked_at?: string;
  active_jobs?: number;
  queued_jobs?: number;
  totals: {
    users: number;
    admins: number;
    teachers: number;
    students: number;
    essays: number;
    verdicts: number;
    incomplete_metadata?: number;
  };
  verdict_label_counts: Record<string, number>;
  cache_stats: Record<string, unknown>;
  /** Optional per-service status map (e.g. grobid: "ok" | "degraded" | "down"). */
  services?: Record<string, string | { status?: string; detail?: string }>;
  parser_mode?: string;
  grobid_available?: boolean;
  /** Per-provider circuit breaker & upstream API telemetry (Subsystem B4). */
  upstream_sources?: Record<string, UpstreamSourceHealth>;
  sqlite_wal?: {
    app_db?: Record<string, unknown> | null;
    local_papers_db?: Record<string, unknown> | null;
  };
}

export interface AuditLogEntry {
  id: number;
  verdict_id: number | null;
  /** Essay owning the verdict (newer backends); enables deep links to the report. */
  essay_id?: number | null;
  essay_filename?: string | null;
  student_name?: string | null;
  student_username?: string | null;
  original_label: string;
  new_label: string;
  user: string;
  note: string | null;
  logged_at: string | null;
}

export interface AuditLogStats {
  total_events: number;
  unique_actors: number;
}

export interface SecurityAuditEvent {
  id: number;
  action: string;
  event_type: string;
  actor_id: number | null;
  actor_username: string | null;
  actor_role: string | null;
  target_type: string | null;
  target_id: string | null;
  ip_address: string | null;
  request_id: string | null;
  metadata?: Record<string, unknown> | null;
  created_at: string | null;
}

// --- Endpoints ---

export interface RemediatedBibliographyEntry {
  index: number;
  display_index?: string;
  composite_label?: string | null;
  verdict_id: string;
  label: string;
  remediation_status?: 'verified' | 'repaired' | 'hallucination' | 'manual_review' | 'resource';
  triggered_rules?: string[];
  is_error?: boolean;
  is_hallucination?: boolean;
  reasoning?: string;
  source_used: string | null;
  original_raw: string;
  remediated_text: string;
  apa: string;
  ieee: string;
  tdtu: string;
  bibtex: string;
  ris: string;
  diff_fields: string[];
  was_modified: boolean;
  canonical_metadata: {
    title: string;
    authors: string[];
    year: string;
    venue: string;
    doi: string;
    url: string;
  };
}

export interface RemediatedBibliographyResponse {
  essay_id: number;
  style: 'apa' | 'ieee' | 'tdtu' | 'bibtex' | 'ris';
  total_entries: number;
  remediated_count: number;
  hallucination_count?: number;
  error_count?: number;
  entries: RemediatedBibliographyEntry[];
  combined_text: string;
  combined_bibtex: string;
  combined_ris: string;
}

/**
 * Extract download filename from an HTTP Content-Disposition header.
 * Prefers RFC 5987 `filename*=UTF-8''...` (percent-decoded) so Unicode / Vietnamese
 * filenames are preserved cleanly, then falls back to ASCII `filename="..."`.
 */
export function parseContentDispositionFilename(disposition: string): string | null {
  if (!disposition) return null;
  const rfc5987Match = disposition.match(/filename\*\s*=\s*utf-8'[^']*'([^;]+)/i);
  if (rfc5987Match?.[1]) {
    const raw = rfc5987Match[1].trim().replace(/^"|"$/g, '');
    try {
      const decoded = decodeURIComponent(raw).trim();
      if (decoded) return decoded;
    } catch {
      // Malformed percent-encoding — fall through to ASCII filename=
    }
  }
  const asciiMatch = disposition.match(/(?:^|;\s*)filename\s*=\s*"?([^";\r\n]+)"?/i);
  if (asciiMatch?.[1]) {
    const cleaned = asciiMatch[1].trim();
    if (cleaned) return cleaned;
  }
  return null;
}

async function downloadAuthenticatedBlob(
  path: string,
  fallbackFilename: string,
  useContentDisposition: boolean = false,
): Promise<void> {
  const token = readStoredToken();
  const resp = await fetch(`${BASE_URL}${path}`, {
    headers: token ? { Authorization: `Bearer ${token}` } : {},
  });
  if (!resp.ok) {
    const errText = await resp.text();
    notifyUnauthorizedIfProtected(path, resp.status, errText);
    throw buildApiError(`API ${resp.status}: ${errText}`, resp.status);
  }
  const blob = await resp.blob();
  let filename = fallbackFilename;
  if (useContentDisposition) {
    const disposition = resp.headers.get('content-disposition') ?? '';
    const parsed = parseContentDispositionFilename(disposition);
    if (parsed) {
      filename = parsed;
    }
  }
  const url = window.URL.createObjectURL(blob);
  const link = document.createElement('a');
  link.href = url;
  link.download = filename;
  document.body.appendChild(link);
  link.click();
  document.body.removeChild(link);
  window.URL.revokeObjectURL(url);
}

export const api = {
  // Health & public runtime configuration
  getHealth: () => authRequest<HealthResponse>('/health'),
  getAuthConfig: () => authRequest<AuthConfigResponse>('/auth/config'),

  // Public authentication flows (register, activate, forgot/reset password, google oauth)
  getGoogleConfig: () =>
    authRequest<GoogleConfigResponse>('/auth/google/config'),
  googleLogin: (data: GoogleLoginPayload) =>
    authRequest<{ token: string; user: User }>('/auth/google', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  register: (data: RegisterPayload) =>
    authRequest<RegisterResponse>('/auth/register', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  activateAccount: (token: string) =>
    authRequest<ActivateAccountResponse>('/auth/activate', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    }),
  resendActivation: (identifier: string, lang: string = 'vi') =>
    authRequest<{ message: string }>('/auth/resend-activation', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ identifier, lang }),
    }),
  forgotPassword: (email: string, lang: string = 'vi') =>
    authRequest<{ message: string }>('/auth/forgot-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ email, lang }),
    }),
  verifyResetToken: (token: string) =>
    authRequest<VerifyResetTokenResponse>('/auth/verify-reset-token', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ token }),
    }),
  resetPassword: (data: { token: string; new_password: string; lang?: string }) =>
    authRequest<{ message: string }>('/auth/reset-password', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),

  // User management (admin)
  listUsers: (params?: { limit?: number; offset?: number }) => {
    const qs = new URLSearchParams();
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<User[]>(`/users${suffix}`);
  },
  createUser: (data: UserCreate) =>
    request<User>('/users', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  updateUser: (id: number, data: UserUpdate) =>
    request<User>(`/users/${id}`, {
      method: 'PUT',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteUser: (id: number) =>
    request<{ message: string }>(`/users/${id}`, { method: 'DELETE' }),

  // Self-service
  updateMe: (data: UserSelfUpdate) =>
    request<User>('/users/me', {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteMyAccount: (data: DeleteMyAccountPayload) =>
    request<{ message: string }>('/users/me', {
      method: 'DELETE',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  uploadMyAvatar: (file: File) => {
    const fd = new FormData();
    fd.append('file', file);
    return request<User>('/users/me/avatar', { method: 'POST', body: fd });
  },
  deleteMyAvatar: () => request<User>('/users/me/avatar', { method: 'DELETE' }),
  changeMyPassword: async (data: PasswordChange) => {
    const res = await request<{ message: string; token?: string | null }>(
      '/users/me/password',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(data),
      },
    );
    if (res?.token) {
      persistRotatedToken(res.token);
      if (typeof window !== 'undefined') {
        window.dispatchEvent(
          new CustomEvent('citra:token-updated', { detail: { token: res.token } }),
        );
      }
    }
    return res;
  },
  sendPasswordSetupEmail: (lang: string = 'vi') =>
    request<{ message: string }>('/users/me/password-setup-email', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ lang }),
    }),

  // Teacher (v1.15 / Phase 3) — requires teacher or admin role
  listMyClasses: () => request<Class[]>('/teacher/classes'),
  createClass: (data: ClassCreate) =>
    request<Class>('/teacher/classes', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  updateClass: (classId: number, data: ClassUpdate) =>
    request<Class>(`/teacher/classes/${classId}`, {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  deleteClass: (classId: number) =>
    request<{ status: string; id: number }>(`/teacher/classes/${classId}`, {
      method: 'DELETE',
    }),
  leaveClass: (classId: number) =>
    request<{ status: string; class_id: number }>(`/teacher/classes/${classId}/leave`, {
      method: 'DELETE',
    }),
  downloadClassZipExport: (classId: number): Promise<void> =>
    downloadAuthenticatedBlob(
      `/teacher/classes/${classId}/export.zip`,
      `class_${classId}_export.zip`,
      true,
    ),
  downloadClassCsvFile: (classId: number): Promise<void> =>
    downloadAuthenticatedBlob(
      `/teacher/classes/${classId}/export.csv`,
      `class_${classId}.csv`,
      true,
    ),
  regenerateClassCode: (classId: number) =>
    request<Class>(`/teacher/classes/${classId}/regenerate-code`, {
      method: 'POST',
    }),
  listEnrolledClasses: () => request<Class[]>('/teacher/enrolled-classes'),
  joinClassByCode: (joinCode: string) => {
    const token = readStoredToken();
    return authRequest<Class>('/teacher/classes/join', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({ join_code: joinCode }),
    });
  },
  getClassAnalytics: (classId: number) =>
    request<ClassAnalytics>(`/teacher/classes/${classId}/analytics`),
  listStudents: (q?: string, limit?: number) => {
    const params = new URLSearchParams();
    if (q && q.trim()) params.set('q', q.trim());
    if (limit !== undefined) params.set('limit', String(limit));
    const qs = params.toString();
    return request<ClassStudent[]>(`/teacher/students${qs ? `?${qs}` : ''}`);
  },
  listAvailableStudents: (q?: string, limit?: number) =>
    api.listStudents(q, limit),
  listClassStudents: (classId: number) =>
    request<ClassStudent[]>(`/teacher/classes/${classId}/students`),
  addStudentToClass: (classId: number, studentId: number) =>
    request<{ message: string }>(`/teacher/classes/${classId}/students`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ student_id: studentId }),
    }),
  removeStudentFromClass: (classId: number, studentId: number) =>
    request<{ message: string }>(
      `/teacher/classes/${classId}/students/${studentId}`,
      { method: 'DELETE' },
    ),
  listClassEssays: (classId: number) =>
    request<ClassEssay[]>(`/teacher/classes/${classId}/essays`),
  getTeacherDashboard: () => request<TeacherDashboard>('/teacher/dashboard'),
  listPendingReviews: (
    classId: number,
    params?: {
      limit?: number;
      offset?: number;
      status?: 'pending' | 'resolved' | 'all';
    },
  ) => {
    const qs = new URLSearchParams();
    if (params?.status) qs.set('status', params.status);
    if (params?.limit !== undefined) qs.set('limit', String(params.limit));
    if (params?.offset !== undefined) qs.set('offset', String(params.offset));
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<PendingVerdict[]>(`/teacher/classes/${classId}/pending-reviews${suffix}`);
  },
  getSystemHealth: () => request<SystemHealth>('/system/health'),
  resetCircuitBreaker: (source?: string) =>
    request<{ status: string; reset_sources: string[] }>(
      '/system/circuit-breakers/reset',
      {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify(source ? { source } : {}),
      },
    ),
  listAuditLog: (
    params: { limit?: number; offset?: number; user?: string; new_label?: string } = {},
  ) => {
    const qs = new URLSearchParams();
    if (params.limit) qs.set('limit', String(params.limit));
    if (params.offset) qs.set('offset', String(params.offset));
    if (params.user) qs.set('user', params.user);
    if (params.new_label && params.new_label.trim()) {
      qs.set('new_label', params.new_label.trim());
    }
    return request<AuditLogEntry[]>(`/audit/log?${qs.toString()}`);
  },
  getAuditStats: (user?: string) => {
    const qs = user && user.trim() ? `?user=${encodeURIComponent(user.trim())}` : '';
    return request<AuditLogStats>(`/audit/stats${qs}`);
  },
  getSecurityEvents: (
    params: { limit?: number; offset?: number; event_type?: string } = {},
  ) => {
    const qs = new URLSearchParams();
    if (params.limit !== undefined) qs.set('limit', String(params.limit));
    if (params.offset !== undefined) qs.set('offset', String(params.offset));
    if (params.event_type && params.event_type.trim()) {
      qs.set('event_type', params.event_type.trim());
    }
    const suffix = qs.toString() ? `?${qs.toString()}` : '';
    return request<SecurityAuditEvent[]>(`/audit/security-events${suffix}`);
  },


  uploadEssay: (file: File, classId?: number | null) => {
    const fd = new FormData();
    fd.append('file', file);
    if (classId != null) {
      fd.append('class_id', String(classId));
    }
    return request<UploadResponse>('/essays', {
      method: 'POST',
      body: fd,
    });
  },
  reanalyzeEssay: (id: number) =>
    request<{ status: string; essay_id: number; queue_position?: number | null }>(
      `/essays/${id}/reanalyze`,
      {
        method: 'POST',
      },
    ),

  /**
   * Fetch the analysis report. Returns null if the pipeline is still running
   * (HTTP 425) — callers should poll via getEssayStatus until this returns a
   * non-null value, then navigate to the report page.
   */
  getEssay: (id: number, options?: { signal?: AbortSignal }) =>
    getReportOrNull(id, options),

  /**
   * Real-time pipeline progress snapshot. Use this to drive the ProcessingScreen
   * stepper and per-source status tiles while the analysis runs.
   */
  getEssayStatus: (id: number, options?: { signal?: AbortSignal }) =>
    request<EssayStatus>(`/essays/${id}/status`, { signal: options?.signal }),

  // Essay list & delete (used by Dashboard, History)
  listEssays: () => request<EssaySummary[]>('/essays'),
  /** Server-side aggregate over every essay visible to the caller (contract C2). */
  getEssayStats: () => request<EssayStats>('/essays/stats'),
  deleteEssay: (id: number) =>
    request<{ message: string }>(`/essays/${id}`, { method: 'DELETE' }),

  // Cryptographic Shareable Verification Links & Public Digital Receipt (Task 6.1)
  getShareStatus: (essayId: number) =>
    request<EssayShareStatusResponse>(`/essays/${essayId}/share`),
  createEssayShareLink: (essayId: number, expiresDays: number = 30) =>
    request<EssayShareLinkResponse>(
      `/essays/${essayId}/share?expires_days=${encodeURIComponent(String(expiresDays))}`,
      { method: 'POST' },
    ),
  revokeShareLink: (essayId: number) =>
    request<RevokeShareLinkResponse>(`/essays/${essayId}/share`, {
      method: 'DELETE',
    }),
  getSharedEssayReport: (shareToken: string) =>
    authRequest<SharedEssayReport>(
      `/essays/shared/${encodeURIComponent(shareToken)}`,
    ),

  // Cache management (admin)
  clearCache: () =>
    request<CacheClearResponse>('/cache', { method: 'DELETE' }),

  getRemediatedBibliography: (
    id: number,
    style: 'apa' | 'ieee' | 'tdtu' | 'bibtex' | 'ris' = 'apa',
  ) =>
    request<RemediatedBibliographyResponse>(
      `/essays/${id}/remediate?style=${encodeURIComponent(style)}`,
    ),

  fetchEssayPagePreviewUrl: async (
    id: number,
    pageNum: number,
    highlight?: string,
  ): Promise<string> => {
    const token = readStoredToken();
    const qs = highlight ? `?highlight=${encodeURIComponent(highlight)}` : '';
    const path = `/essays/${id}/page-preview/${Math.max(1, pageNum)}${qs}`;
    const resp = await fetch(`${BASE_URL}${path}`, {
      headers: token ? { Authorization: `Bearer ${token}` } : {},
    });
    if (!resp.ok) {
      const errText = await resp.text();
      notifyUnauthorizedIfProtected(path, resp.status, errText);
      throw buildApiError(`API ${resp.status}: ${errText}`, resp.status);
    }
    const blob = await resp.blob();
    return window.URL.createObjectURL(blob);
  },

  downloadReportFile: (
    id: number,
    format: 'json' | 'csv' | 'pdf' | 'docx' = 'json',
    baseFilename?: string,
    options?: { includeShareLink?: boolean },
  ): Promise<void> => {
    const cleanName = (baseFilename || `essay_${id}`).replace(/\.[^/.]+$/, '');
    const uiLang =
      typeof document !== 'undefined' &&
      document.documentElement.lang?.toLowerCase().startsWith('vi')
        ? 'vi'
        : 'en';
    const shareParam = options?.includeShareLink ? '&include_share_link=true' : '';
    return downloadAuthenticatedBlob(
      `/essays/${id}/report?format=${format}&lang=${uiLang}${shareParam}`,
      `${cleanName}_report.${format}`,
      true,
    );
  },

  downloadAutoHealedDocx: (
    id: number,
    style: 'apa' | 'ieee' | 'tdtu' = 'apa',
    baseFilename?: string,
  ): Promise<void> => {
    const cleanName = (baseFilename || `essay_${id}`).replace(/\.[^/.]+$/, '');
    const uiLang =
      typeof document !== 'undefined' &&
      document.documentElement.lang?.toLowerCase().startsWith('vi')
        ? 'vi'
        : 'en';
    return downloadAuthenticatedBlob(
      `/essays/${id}/export-healed-docx?style=${encodeURIComponent(style)}&lang=${uiLang}`,
      `${cleanName}_auto_healed.docx`,
      true,
    );
  },

  getRevisionDiff: (id: number, compareWithId?: number) => {
    const qs = compareWithId ? `?compare_with=${compareWithId}` : '';
    return request<RevisionDiffData>(`/essays/${id}/revision-diff${qs}`);
  },

  sampleSandboxAclPapers: (count: number = 12, style: 'apa' | 'ieee' = 'apa') =>
    request<SandboxAclSampleResponse>(
      `/essays/sandbox/acl-sample?count=${count}&style=${encodeURIComponent(style)}`,
    ),

  generateSandboxPdfManuscript: (payload: {
    title?: string;
    author_name?: string;
    style?: 'apa' | 'ieee';
    items: SandboxAclPaperItem[];
    run_verification?: boolean;
    download_only?: boolean;
    filename?: string;
  }) =>
    request<SandboxGeneratePdfResponse>('/essays/sandbox/generate-pdf', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  downloadSandboxPdfManuscript: async (payload: {
    title?: string;
    author_name?: string;
    style?: 'apa' | 'ieee';
    items: SandboxAclPaperItem[];
    filename?: string;
  }): Promise<void> => {
    const token = readStoredToken();
    const resp = await fetch(`${BASE_URL}/essays/sandbox/generate-pdf`, {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(token ? { Authorization: `Bearer ${token}` } : {}),
      },
      body: JSON.stringify({
        ...payload,
        download_only: true,
        run_verification: false,
      }),
    });
    if (!resp.ok) {
      const errText = await resp.text();
      notifyUnauthorizedIfProtected('/essays/sandbox/generate-pdf', resp.status, errText);
      throw buildApiError(`API ${resp.status}: ${errText}`, resp.status);
    }
    const blob = await resp.blob();
    const url = window.URL.createObjectURL(blob);
    const link = document.createElement('a');
    link.href = url;
    link.download =
      parseContentDispositionFilename(resp.headers.get('content-disposition') ?? '') ||
      payload.filename ||
      `CITRA_ACL_Sandbox_${(payload.style || 'apa').toUpperCase()}_${payload.items.length}refs.pdf`;
    document.body.appendChild(link);
    link.click();
    document.body.removeChild(link);
    window.URL.revokeObjectURL(url);
  },

  verifySandboxCitationsInstant: (payload: {
    style?: 'apa' | 'ieee';
    items?: SandboxAclPaperItem[];
    references_text?: string;
    claim_context?: string;
    lang?: 'vi' | 'en';
  }) =>
    request<SandboxInstantVerifyResponse>('/essays/sandbox/verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  /** Unauthenticated 1-citation quick check (Decision #2 — hybrid public /sandbox). */
  publicVerifySandbox: (payload: {
    references_text: string;
    style?: 'apa' | 'ieee';
    lang?: 'vi' | 'en';
  }) =>
    authRequest<SandboxInstantVerifyResponse>('/essays/sandbox/public-verify', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(payload),
    }),

  overrideVerdict: (id: number, body: OverrideRequest) =>
    request<Verdict>(`/essays/${id}/verdicts/${body.verdict_id}/override`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body),
    }),

  revertVerdict: (essayId: number, verdictId: string | number, reason?: string) =>
    request<Verdict>(`/essays/${essayId}/verdicts/${verdictId}/revert`, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(reason ? { reason } : {}),
    }),

  // Billing & Subscriptions (v2.2 / v2.4 Multi-Payment & Promo Codes)
  getBillingPlans: () =>
    request<{
      plans: PlanCatalogItem[];
      current_subscription: SubscriptionSummary | null;
    }>('/billing/plans'),
  getMySubscription: () =>
    request<{
      subscription: SubscriptionSummary;
      transactions: BillingTransactionItem[];
    }>('/billing/subscription'),
  createCheckoutSession: (data: {
    plan_tier: 'pro' | 'ultra';
    billing_cycle: BillingCycle;
    force_demo?: boolean;
    promo_code?: string | null;
  }) =>
    request<CheckoutSessionResponse>('/billing/create-checkout-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  getCheckoutSessionDetails: (sessionId: string) =>
    request<CheckoutSessionDetails>(
      `/billing/checkout-session/${encodeURIComponent(sessionId)}`,
    ),
  validatePromoCode: (data: {
    code: string;
    plan_tier: 'pro' | 'ultra';
    billing_cycle: BillingCycle;
  }) =>
    authRequest<{
      valid: boolean;
      code: string;
      description: string | null;
      discount_type: 'percent' | 'fixed';
      discount_value: number;
      max_discount_usd: number | null;
      subtotal_usd: number;
      discount_usd: number;
      final_amount_usd: number;
    }>('/billing/promo/validate', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(readStoredToken()
          ? { Authorization: `Bearer ${readStoredToken()}` }
          : {}),
      },
      body: JSON.stringify(data),
    }),
  applyCheckoutSessionPromo: (sessionId: string, code: string | null) =>
    authRequest<CheckoutSessionDetails>(
      `/billing/checkout-session/${encodeURIComponent(sessionId)}/promo`,
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(localStorage.getItem('token')
            ? { Authorization: `Bearer ${localStorage.getItem('token')}` }
            : {}),
        },
        body: JSON.stringify({ code }),
      },
    ),
  verifyCheckoutSession: (data: {
    session_id: string;
    payment_method?: PaymentMethodType;
    card_last4?: string | null;
    card_brand?: string | null;
    billing_country?: string;
    billing_zip?: string;
    promo_code?: string | null;
  }) =>
    request<{
      status: string;
      message: string;
      transaction: BillingTransactionItem;
      subscription: SubscriptionSummary;
      user: User;
    }>('/billing/verify-session', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(data),
    }),
  createVNPayPaymentUrl: (data: {
    session_id: string;
    bank_code?: string | null;
    locale?: 'vn' | 'en';
    return_url?: string | null;
  }) =>
    authRequest<VNPayPaymentUrlResponse>('/billing/vnpay/create-payment-url', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(readStoredToken()
          ? { Authorization: `Bearer ${readStoredToken()}` }
          : {}),
      },
      body: JSON.stringify(data),
    }),
  authorizeVNPaySandbox: (data: {
    session_id: string;
    bank_code?: string;
    payment_channel?: 'gateway' | 'atm' | 'qr' | 'intcard';
    card_number?: string;
    card_holder?: string;
    issue_date?: string;
    otp_code?: string;
    simulate_response_code?: string | null;
  }) =>
    authRequest<VNPaySandboxAuthorizeResponse>(
      '/billing/vnpay/sandbox-authorize',
      {
        method: 'POST',
        headers: {
          'Content-Type': 'application/json',
          ...(localStorage.getItem('token')
            ? { Authorization: `Bearer ${localStorage.getItem('token')}` }
            : {}),
        },
        body: JSON.stringify(data),
      },
    ),
  verifyVNPayReturn: (data: {
    vnp_params: Record<string, string>;
    session_id?: string | null;
  }) =>
    authRequest<{
      status: string;
      is_verified: boolean;
      is_success: boolean;
      vnp_response_code: string;
      message: string;
      message_vi: string;
      message_en: string;
      transaction: BillingTransactionItem;
      subscription: SubscriptionSummary;
      user: User;
    }>('/billing/vnpay/verify-return', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(readStoredToken()
          ? { Authorization: `Bearer ${readStoredToken()}` }
          : {}),
      },
      body: JSON.stringify(data),
    }),
  cancelSubscription: (immediate: boolean = false) =>
    request<{
      message: string;
      subscription: SubscriptionSummary;
      user: User;
    }>('/billing/cancel', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ immediate }),
    }),
  reactivateSubscription: () =>
    request<{
      message: string;
      subscription: SubscriptionSummary;
      user: User;
    }>('/billing/reactivate', {
      method: 'POST',
    }),

  // Admin Promo Code Management
  listAdminPromoCodes: () =>
    request<{
      stats: PromoSummaryStats;
      promos: PromoCodeItem[];
    }>('/billing/admin/promos'),
  generateAdminPromoCode: () =>
    request<{ code: string }>('/billing/admin/promos/generate-code'),
  createAdminPromoCode: (data: PromoCodeCreatePayload) =>
    authRequest<PromoCodeItem>('/billing/admin/promos', {
      method: 'POST',
      headers: {
        'Content-Type': 'application/json',
        ...(readStoredToken()
          ? { Authorization: `Bearer ${readStoredToken()}` }
          : {}),
      },
      body: JSON.stringify(data),
    }),
  updateAdminPromoCode: (id: number, data: PromoCodeUpdatePayload) =>
    authRequest<PromoCodeItem>(`/billing/admin/promos/${id}`, {
      method: 'PATCH',
      headers: {
        'Content-Type': 'application/json',
        ...(readStoredToken()
          ? { Authorization: `Bearer ${readStoredToken()}` }
          : {}),
      },
      body: JSON.stringify(data),
    }),
  deleteAdminPromoCode: (id: number) =>
    request<{ message: string; deleted_id: number; code: string }>(
      `/billing/admin/promos/${id}`,
      { method: 'DELETE' },
    ),

  // Personal Developer API Keys (X-API-Key, Task 6.4)
  listApiKeys: () => request<ApiKeyItem[]>('/users/me/api-keys'),
  createApiKey: (name: string) =>
    request<CreatedApiKeyResponse>('/users/me/api-keys', {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ name }),
    }),
  revokeApiKey: (keyId: number) =>
    request<{ message: string; id: number }>(`/users/me/api-keys/${keyId}`, {
      method: 'DELETE',
    }),
};

export interface ApiKeyItem {
  id: number;
  name: string;
  key_prefix: string;
  created_at: string | null;
  last_used_at: string | null;
  is_active: boolean;
}

export interface CreatedApiKeyResponse extends ApiKeyItem {
  raw_key: string;
}
