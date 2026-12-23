import type {
  AskResponse,
  AuditResponse,
  DemoUser,
  DocumentResponse,
  EvidenceResponse,
  FactsResponse,
  Health,
  Me,
  OcrInfo,
  PatientDetail,
  PatientListItem,
  SummaryMode,
  SummaryResponse,
  SummaryView,
  TimelineEvent,
  Transcript,
  UploadResponse,
} from "./types";

// Empty string = same origin (FastAPI serves the built UI). For `next dev` set
// NEXT_PUBLIC_API_BASE=http://localhost:8000.
export const API_BASE = (process.env.NEXT_PUBLIC_API_BASE ?? "").replace(/\/$/, "");

let currentUser: string | null = null;

/** Called by the user provider so every request carries the X-User header. */
export function setApiUser(user: string | null) {
  currentUser = user;
}

/** URL of an uploaded original (image/PDF). <img>/<iframe> cannot send headers, so the user goes in the query. */
export function originalUrl(url: string): string {
  const sep = url.includes("?") ? "&" : "?";
  return `${API_BASE}${url}${currentUser ? `${sep}user=${encodeURIComponent(currentUser)}` : ""}`;
}

/**
 * Multipart POST with upload progress (fetch cannot report upload progress).
 * onProgress gets 0..1 while bytes are sent; the promise resolves after the server has finished OCR.
 */
function upload<T>(path: string, form: FormData, onProgress?: (fraction: number) => void): Promise<T> {
  return new Promise((resolve, reject) => {
    const xhr = new XMLHttpRequest();
    xhr.open("POST", `${API_BASE}${path}`);
    if (currentUser) xhr.setRequestHeader("X-User", currentUser);
    xhr.upload.onprogress = (e) => {
      if (e.lengthComputable && onProgress) onProgress(e.loaded / e.total);
    };
    xhr.upload.onload = () => onProgress?.(1);
    xhr.onerror = () => reject(new ApiError(0, "Cannot reach the CliniTrace API. Is the backend running?"));
    xhr.onload = () => {
      let body: unknown = null;
      try {
        body = JSON.parse(xhr.responseText);
      } catch {
        /* non-JSON */
      }
      if (xhr.status >= 200 && xhr.status < 300) resolve(body as T);
      else {
        const d = (body as { detail?: unknown } | null)?.detail;
        reject(new ApiError(xhr.status, typeof d === "string" ? d : d ? JSON.stringify(d) : xhr.statusText));
      }
    };
    xhr.send(form);
  });
}

export class ApiError extends Error {
  status: number;
  detail: string;
  constructor(status: number, detail: string) {
    super(detail);
    this.status = status;
    this.detail = detail;
  }
}

/** Plain-words message for an error from the API, for display to clinicians. */
export function friendlyError(err: unknown): string {
  if (err instanceof ApiError) {
    if (err.status === 401) return "Unknown user. Choose a demo user again.";
    if (err.status === 403) return `Your role does not have access to this. (${err.detail})`;
    if (err.status === 404) return err.detail || "Not found.";
    if (err.status === 503) return err.detail || "Service temporarily unavailable.";
    if (err.status === 429) return err.detail || "Too many requests. Please wait and try again.";
    if (err.status === 0) return err.detail;
    return `The server returned an error (${err.status}). ${err.detail}`;
  }
  if (err instanceof Error) return err.message;
  return "Something went wrong.";
}

async function request<T>(path: string, init: RequestInit = {}): Promise<T> {
  const headers = new Headers(init.headers);
  if (currentUser) headers.set("X-User", currentUser);
  if (init.body) headers.set("Content-Type", "application/json");
  let res: Response;
  try {
    res = await fetch(`${API_BASE}${path}`, { ...init, headers });
  } catch {
    throw new ApiError(0, `Cannot reach the CliniTrace API${API_BASE ? ` at ${API_BASE}` : ""}. Is the backend running?`);
  }
  if (!res.ok) {
    let detail = res.statusText;
    try {
      const body = await res.json();
      if (typeof body?.detail === "string") detail = body.detail;
      else if (body?.detail) detail = JSON.stringify(body.detail);
    } catch {
      /* non-JSON error body */
    }
    throw new ApiError(res.status, detail);
  }
  return (await res.json()) as T;
}

const enc = encodeURIComponent;

export const api = {
  health: () => request<Health>("/api/health"),
  users: () => request<DemoUser[]>("/api/users"),
  me: () => request<Me>("/api/me"),
  patients: () => request<PatientListItem[]>("/api/patients"),
  patient: (pid: string) => request<PatientDetail>(`/api/patients/${enc(pid)}`),
  document: (pid: string, docId: string) =>
    request<DocumentResponse>(`/api/patients/${enc(pid)}/documents/${enc(docId)}`),
  evidence: (pid: string, eid: string) => request<EvidenceResponse>(`/api/patients/${enc(pid)}/evidence/${enc(eid)}`),
  facts: (pid: string) => request<FactsResponse>(`/api/patients/${enc(pid)}/facts`),
  timeline: (pid: string) => request<{ events: TimelineEvent[] }>(`/api/patients/${enc(pid)}/timeline`),
  summary: (pid: string, view: SummaryView, mode: SummaryMode, refresh = false) =>
    request<SummaryResponse>(
      `/api/patients/${enc(pid)}/summary?view=${view}&mode=${mode}${refresh ? "&refresh=true" : ""}`,
    ),
  ask: (pid: string, question: string) =>
    request<AskResponse>(`/api/patients/${enc(pid)}/ask`, { method: "POST", body: JSON.stringify({ question }) }),
  evalReport: () => request<Record<string, unknown>>("/api/eval"),
  ocr: () => request<OcrInfo>("/api/ocr"),
  createPatient: (form: FormData, onProgress?: (f: number) => void) =>
    upload<UploadResponse>("/api/patients", form, onProgress),
  addDocuments: (pid: string, form: FormData, onProgress?: (f: number) => void) =>
    upload<UploadResponse>(`/api/patients/${enc(pid)}/documents`, form, onProgress),
  deleteDocument: (pid: string, docId: string) =>
    request<{ deleted: string; documents: number }>(`/api/patients/${enc(pid)}/documents/${enc(docId)}`, {
      method: "DELETE",
    }),
  transcript: (pid: string, docId: string) =>
    request<Transcript>(`/api/patients/${enc(pid)}/documents/${enc(docId)}/transcript`),
  saveTranscript: (pid: string, docId: string, text: string) =>
    request<{ saved: boolean; new_alerts: import("./types").Alert[] }>(
      `/api/patients/${enc(pid)}/documents/${enc(docId)}/transcript`,
      { method: "PUT", body: JSON.stringify({ text }) },
    ),
  audit: (patientId?: string) =>
    request<AuditResponse>(`/api/audit${patientId ? `?patient_id=${enc(patientId)}` : ""}`),
};
