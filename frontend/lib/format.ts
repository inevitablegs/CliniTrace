const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** "2026-06-02" -> "2 Jun 2026". Anything else is returned unchanged. */
export function formatDate(d?: string | null): string {
  if (!d) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (!m) return d;
  const month = MONTHS[Number(m[2]) - 1];
  if (!month) return d;
  return `${Number(m[3])} ${month} ${m[1]}`;
}

/** ISO timestamp -> "23 Dec 2026, 11:04". */
export function formatTimestamp(ts?: string | null): string {
  if (!ts) return "";
  const t = new Date(ts);
  if (Number.isNaN(t.getTime())) return ts;
  const hh = String(t.getHours()).padStart(2, "0");
  const mm = String(t.getMinutes()).padStart(2, "0");
  return `${t.getDate()} ${MONTHS[t.getMonth()]} ${t.getFullYear()}, ${hh}:${mm}`;
}

export function sexLabel(sex?: string): string {
  if (!sex) return "";
  const s = sex.toUpperCase();
  return s === "M" ? "Male" : s === "F" ? "Female" : sex;
}

const ACRONYMS = new Set(["llm", "nli", "qa", "ci", "ci95", "tp", "fp", "fn", "f1", "icd10", "fhir", "csv", "nkda", "ldl", "tsh", "hba1c", "sbar", "ckd", "cad", "htn", "oa", "id"]);

/** "allergy_drug_conflict" -> "Allergy Drug Conflict"; known abbreviations stay upper case ("llm" -> "LLM"). */
export function titleCase(s: string): string {
  return s
    .replace(/[_-]+/g, " ")
    .trim()
    .split(/\s+/)
    .map((w) => (ACRONYMS.has(w.toLowerCase()) ? w.toUpperCase() : w.charAt(0).toUpperCase() + w.slice(1)))
    .join(" ");
}

const ARCHETYPES: Record<string, string> = {
  diabetes_htn: "Diabetes and hypertension",
  cad: "Coronary artery disease",
  thyroid_oa: "Hypothyroidism and osteoarthritis",
  asthma: "Asthma",
  ckd: "Chronic kidney disease",
};

/** Synthetic-cohort label of a patient, in plain words. */
export function archetypeLabel(a?: string): string {
  if (!a) return "";
  return ARCHETYPES[a] ?? titleCase(a);
}

export function capitalize(s: string): string {
  return s ? s[0].toUpperCase() + s.slice(1) : s;
}

export const SUMMARY_SECTIONS: { key: string; title: string }[] = [
  { key: "snapshot", title: "Snapshot" },
  { key: "allergies", title: "Allergies" },
  { key: "problems", title: "Problems" },
  { key: "medications", title: "Current medications" },
  { key: "changes", title: "Recent medication changes" },
  { key: "labs", title: "Key results" },
  { key: "pending", title: "Pending tests" },
  { key: "social", title: "Social history" },
  { key: "history", title: "Past and resolved" },
];

export function sectionTitle(key: string): string {
  return SUMMARY_SECTIONS.find((s) => s.key === key)?.title ?? titleCase(key);
}

export function severityRank(sev: string): number {
  return sev === "high" ? 0 : sev === "medium" ? 1 : sev === "low" ? 2 : 3;
}

/** Remove duplicates while keeping order. */
export function uniq<T>(xs: T[]): T[] {
  return Array.from(new Set(xs));
}

/** "2026-06-02" -> "2 Jun" (adds the year when it differs from refYear). */
export function shortDate(d?: string | null, refYear?: string): string {
  if (!d) return "";
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(d);
  if (!m) return d;
  const month = MONTHS[Number(m[2]) - 1];
  if (!month) return d;
  return refYear && refYear !== m[1] ? `${Number(m[3])} ${month} ${m[1]}` : `${Number(m[3])} ${month}`;
}

/** Plain name for a kind of document, e.g. "OPD note", "Lab report". */
export function docTypeLabel(doc: { kind?: string; title?: string; source_type?: string }): string {
  const t = (doc.title ?? "").toLowerCase();
  const k = (doc.kind ?? "").toLowerCase();
  if (k === "discharge_summary" || t.includes("discharge")) return "Discharge summary";
  if (k === "csv" || k === "lab_report" || t.includes("lab")) return "Lab report";
  if (k === "fhir") return "Hospital record";
  if (t.includes("opd") || t.includes("consultation") || t.includes("follow")) return "OPD note";
  if (t.includes("prescription") || t.startsWith("rx")) return "Prescription";
  if (doc.source_type === "ocr") return "Scanned note";
  return "Clinical note";
}

/** Display title; falls back to the document type when the stored title is empty or only a date line ("Date: 18/12/2026"). */
export function docTitle(doc: { kind?: string; title?: string; source_type?: string }): string {
  const t = (doc.title ?? "").trim();
  if (!t || /^(date\b|dt\b)[\s:.\-]*[\d/.\- ]*$/i.test(t) || /^[\d/.\- ]+$/.test(t)) return docTypeLabel(doc);
  return t;
}

/** Short label for a citation chip: "OPD note · 11 Aug". */
export function docChipLabel(doc: { kind?: string; title?: string; source_type?: string; date?: string | null }, refYear?: string): string {
  const d = shortDate(doc.date, refYear);
  return d ? `${docTypeLabel(doc)} · ${d}` : docTypeLabel(doc);
}

export function plural(n: number, one: string, many = `${one}s`): string {
  return `${n} ${n === 1 ? one : many}`;
}

export function percent(x?: number | null, digits = 0): string {
  return x === null || x === undefined ? "" : `${(x * 100).toFixed(digits)}%`;
}

export function fileSize(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(0)} KB`;
  return `${(bytes / 1024 / 1024).toFixed(1)} MB`;
}

/** Rewrites ISO dates inside free text ("prescribed on 2026-06-20") as "20 Jun 2026". */
export function readableDates(text: string): string {
  return text.replace(/\b(\d{4}-\d{2}-\d{2})\b/g, (iso) => formatDate(iso) || iso);
}
