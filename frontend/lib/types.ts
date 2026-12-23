// Types for the CliniTrace FastAPI backend, written from frontend_api_samples/*.json.
// Fields the UI does not rely on are optional so a backend change does not break rendering.

export type Permission =
  | "patient:read"
  | "summary:read"
  | "summary:llm"
  | "qa:ask"
  | "eval:read"
  | "audit:read"
  | "rebuild"
  | string;

export interface Health {
  ok: boolean;
  llm: string | null;
  nli: boolean;
  ocr?: { local: boolean; vertex: boolean };
  disclaimer: string;
}

export interface DemoUser {
  user: string;
  name: string;
  role: string;
}

export interface Me extends DemoUser {
  permissions: Permission[];
}

export interface Check {
  name: string;
  passed: boolean;
  detail?: string;
}

export type OcrEngine = "local" | "vertex";

export interface DocumentMeta {
  doc_id: string;
  patient_id?: string;
  kind: string;
  title: string;
  date?: string | null;
  author?: string;
  source_file?: string;
  file?: string;
  source_type?: "text" | "ocr" | "structured" | string;
  ocr_engine?: OcrEngine | "reviewed" | string;
  ocr_model?: string;
  ocr_confidence?: number | null;
  ocr_low_lines?: number;
  reviewed_by?: string;
  uploaded?: boolean;
  uploaded_by?: string;
  uploaded_at?: string;
  original_name?: string;
}

export interface PatientListItem {
  patient_id: string;
  name: string;
  age?: number;
  sex?: string;
  uhid?: string;
  archetype?: string;
  synthetic?: boolean;
  documents?: DocumentMeta[];
  as_of?: string | null;
  n_documents?: number;
  n_facts?: number;
  n_alerts?: number;
  high_alerts?: number;
  n_uploaded?: number;
  n_ocr?: number;
  source?: string;
  created_by?: string;
  created_at?: string;
}

export interface Cited {
  fact_ids?: string[];
  evidence_ids?: string[];
}

export interface MedHistoryEntry extends Cited {
  date?: string | null;
  action?: string;
  dose?: string;
  unit?: string;
  frequency?: string;
  fact_id?: string;
  reason?: string;
  course_end?: string | null;
}

export interface MedState extends Cited {
  name: string;
  surface?: string;
  status: string;
  dose?: string;
  frequency?: string;
  route?: string;
  since?: string | null;
  last_seen?: string | null;
  stopped_on?: string | null;
  reason?: string;
  history?: MedHistoryEntry[];
}

export interface ProblemState extends Cited {
  name: string;
  icd10?: string;
  status: string;
  first_seen?: string | null;
  last_seen?: string | null;
}

export interface SeriesPoint {
  date?: string | null;
  value: string;
  unit?: string;
  flag?: string;
  fact_id?: string;
  evidence_ids?: string[];
}

export interface Series {
  name: string;
  series: SeriesPoint[];
  latest?: SeriesPoint;
}

export interface AllergyEntry extends Cited {
  substance: string;
  surface?: string;
  reaction?: string;
  recorded?: string | null;
}

export interface PatientState {
  as_of?: string | null;
  latest_note?: string | null;
  medications?: MedState[];
  problems?: ProblemState[];
  allergies?: {
    status: string;
    allergies: AllergyEntry[];
    nkda: { date?: string | null; fact_id?: string; evidence_ids?: string[] }[];
    conflict?: boolean;
  };
  labs?: Record<string, Series>;
  results?: Record<string, Series>;
  vitals?: Record<string, Series>;
  pending_tests?: { test: string; ordered_on?: string | null; fact_id?: string; evidence_ids?: string[] }[];
  social?: Record<string, { value?: string; date?: string | null; fact_id?: string; evidence_ids?: string[] } | null>;
}

export interface Alert extends Cited {
  alert_id: string;
  rule: string;
  severity: "high" | "medium" | "low" | string;
  subject?: string;
  message: string;
}

export interface PatientDetail {
  meta: PatientListItem;
  state: PatientState;
  alerts: Alert[];
  documents: DocumentMeta[];
  counts?: { evidence?: number; facts?: number; rejected_facts?: number };
  disclaimer?: string;
}

export interface Evidence {
  evidence_id: string;
  doc_id: string;
  patient_id?: string;
  start: number;
  end: number;
  text: string;
  section?: string;
  date?: string | null;
  ocr?: boolean;
  ocr_conf?: number | null;
}

export interface SourceDocument extends DocumentMeta {
  text: string;
}

export interface DocumentResponse {
  document: SourceDocument;
  evidence: Evidence[];
  original?: { url: string; mime: string } | null;
  deletable?: boolean;
}

export interface Fact {
  fact_id: string;
  patient_id?: string;
  type: string;
  name: string;
  surface?: string;
  attrs?: Record<string, unknown>;
  assertion?: string;
  date?: string | null;
  doc_id?: string;
  evidence_ids: string[];
  extractor?: string;
  confidence?: number;
  verified?: boolean;
  checks?: Check[];
}

export interface EvidenceResponse {
  evidence: Evidence;
  document: DocumentMeta;
  facts: Fact[];
}

export interface FactsResponse {
  facts: Fact[];
  rejected: Fact[];
}

export interface TimelineEvent extends Cited {
  date: string | null;
  kind: string;
  label: string;
  doc_id?: string;
}

export interface Claim {
  claim_id: string;
  section: string;
  text: string;
  fact_ids: string[];
  evidence_ids: string[];
  kind: "fact" | "not_documented" | "abstain" | string;
  status: "verified" | "needs_review" | "rejected" | "unchecked" | string;
  checks: Check[];
}

export interface Coverage {
  required: number;
  covered: number;
  missing: ({ type?: string; item?: string } | string)[];
  omission_rate?: number;
}

export type SummaryView = "30s" | "2min" | "full";
export type SummaryMode = "template" | "llm";

export interface SummaryResponse {
  patient_id?: string;
  mode: SummaryMode;
  view: SummaryView;
  claims: Claim[];
  rejected: Claim[];
  coverage: Coverage | null;
  model?: string;
  generated_at?: string;
  disclaimer?: string;
}

export interface AskResponse {
  question: string;
  intent: string;
  mode: string;
  abstained: boolean;
  claims: Claim[];
  held_for_review: Claim[];
  retrieved?: { fact_id: string; score: number }[];
  disclaimer?: string;
}

export interface AuditEntry {
  seq: number;
  ts: string;
  user: string;
  role: string;
  action: string;
  patient_id?: string | null;
  detail?: Record<string, unknown> | null;
  prev_hash?: string;
  hash: string;
}

export interface AuditResponse {
  chain: { valid: boolean; entries: number; broken_at_seq?: number | null };
  entries: AuditEntry[];
}

export interface OcrEngineInfo {
  available: boolean;
  name: string;
  note: string;
  limits?: { per_visitor_hour: number; per_day: number; max_pages: number };
}

export interface OcrInfo {
  default: OcrEngine;
  local: OcrEngineInfo;
  vertex: OcrEngineInfo;
  min_confidence: number;
  accepted: string[];
  max_mb: number;
  public_demo?: boolean;
  samples?: { name: string; label: string; url: string }[];
}

export interface FileOcrResult {
  engine: string;
  model: string;
  pages?: number;
  mean_conf: number | null;
  low_conf_lines: number;
  seconds?: number;
  handwritten?: boolean | null;
  chars: number;
}

export type UploadFileResult =
  | { status: "ok"; doc_id: string; file: string; kind: string; info?: string; ocr: FileOcrResult | null }
  | { status: "error"; file: string; message: string };

export interface UploadResponse {
  patient: PatientListItem;
  files: UploadFileResult[];
  new_alerts: Alert[];
  ok: number;
  failed: number;
}

export interface TranscriptLine {
  text: string;
  conf: number | null;
  raw?: string;
}

export interface Transcript {
  lines: TranscriptLine[];
  engine: string;
  model: string;
  reviewed_by?: string;
  reviewed_at?: string;
  min_confidence: number;
}
