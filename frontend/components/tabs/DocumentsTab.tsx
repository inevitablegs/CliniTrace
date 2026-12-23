"use client";

import Link from "next/link";
import { useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { docTitle, docTypeLabel, formatDate, formatTimestamp, percent, plural } from "@/lib/format";
import { useSession } from "@/lib/session";
import { useSource } from "@/lib/source";
import type { DocumentMeta } from "@/lib/types";
import { useToast } from "../Toast";
import { Badge, ConfirmDialog, DocIcon, EmptyState, WarnIcon, btn, cx } from "../ui";

const MIN_CONF = 0.85;

export function isLowConfidence(d: DocumentMeta): boolean {
  return d.source_type === "ocr" && !d.reviewed_by && ((d.ocr_low_lines ?? 0) > 0 || (d.ocr_confidence != null && d.ocr_confidence < MIN_CONF));
}

/** "OCR: local 98%" / "OCR: Vertex AI" / "Reviewed by X". */
export function OcrBadge({ doc }: { doc: DocumentMeta }) {
  if (doc.source_type !== "ocr") return null;
  if (doc.reviewed_by || doc.ocr_engine === "reviewed")
    return <Badge tone="green">Transcript reviewed{doc.reviewed_by ? ` by ${doc.reviewed_by}` : ""}</Badge>;
  const engine = doc.ocr_engine === "vertex" ? "Vertex AI" : "local OCR";
  const low = isLowConfidence(doc);
  return (
    <Badge tone={low ? "amber" : "sky"} title={doc.ocr_model}>
      {low && <WarnIcon className="h-3 w-3" />}
      Read by {engine}
      {doc.ocr_confidence != null && `, ${percent(doc.ocr_confidence)} confidence`}
      {(doc.ocr_low_lines ?? 0) > 0 && `, ${plural(doc.ocr_low_lines!, "unsure line")}`}
    </Badge>
  );
}

function iconKind(d: DocumentMeta): "note" | "lab" | "structured" | "scan" {
  if (d.source_type === "ocr") return "scan";
  if (d.kind === "fhir") return "structured";
  if (d.kind === "csv" || d.kind === "lab_report") return "lab";
  return "note";
}

export function DocumentsTab({
  documents,
  onAdd,
  onChanged,
}: {
  documents: DocumentMeta[];
  onAdd?: () => void;
  onChanged: () => void;
}) {
  const src = useSource();
  const toast = useToast();
  const { can } = useSession();
  const canWrite = can("records:write");
  const [del, setDel] = useState<DocumentMeta | null>(null);
  const [busy, setBusy] = useState(false);

  const sorted = [...documents].sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""));
  const lowCount = documents.filter(isLowConfidence).length;

  const confirmDelete = async () => {
    if (!del) return;
    setBusy(true);
    try {
      await api.deleteDocument(src.patientId, del.doc_id);
      toast(`Removed "${del.original_name || del.title}". The summary was rebuilt.`, "success");
      setDel(null);
      onChanged();
    } catch (e) {
      toast(friendlyError(e), "error");
    } finally {
      setBusy(false);
    }
  };

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-3">
        <p className="min-w-0 flex-1 text-slate-600 dark:text-slate-400">
          Everything this patient&apos;s summary is built from. Open a record to read it with every cited sentence marked.
        </p>
        {canWrite && onAdd && (
          <button className={btn.primary} onClick={onAdd}>
            Add records
          </button>
        )}
      </div>
      {lowCount > 0 && (
        <div className="flex items-start gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
          <WarnIcon className="mt-0.5 shrink-0" />
          {plural(lowCount, "scanned record")} {lowCount === 1 ? "has" : "have"} lines OCR was unsure about. Review the
          transcript so statements citing them can be trusted.
        </div>
      )}
      {sorted.length === 0 ? (
        <EmptyState>No records yet. {canWrite ? "Use Add records to upload notes, prescriptions or lab reports." : ""}</EmptyState>
      ) : (
        <ul className="divide-y divide-slate-200 overflow-hidden rounded-lg border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900">
          {sorted.map((d) => {
            const open = src.doc?.document.doc_id === d.doc_id;
            const low = isLowConfidence(d);
            return (
              <li key={d.doc_id} className={cx("flex flex-wrap items-start gap-3 px-4 py-3", open && "bg-teal-50/60 dark:bg-teal-950/30")}>
                <span
                  className={cx(
                    "mt-0.5 flex h-9 w-9 shrink-0 items-center justify-center rounded-lg",
                    low ? "bg-amber-100 text-amber-700 dark:bg-amber-950 dark:text-amber-300" : "bg-slate-100 text-slate-600 dark:bg-slate-800 dark:text-slate-300",
                  )}
                >
                  <DocIcon kind={iconKind(d)} />
                </span>
                <div className="min-w-0 flex-1">
                  <div className="flex flex-wrap items-baseline gap-x-2">
                    <span className="font-medium">{docTitle(d)}</span>
                    <span className="text-sm text-slate-500">{formatDate(d.date) || "undated"}</span>
                  </div>
                  <div className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
                    {docTypeLabel(d)}
                    {d.original_name && ` · ${d.original_name}`}
                    {d.uploaded
                      ? ` · Uploaded by ${d.uploaded_by || "unknown"}${d.uploaded_at ? `, ${formatTimestamp(d.uploaded_at)}` : ""}`
                      : " · Demo record"}
                  </div>
                  {d.source_type === "ocr" && (
                    <div className="mt-1">
                      <OcrBadge doc={d} />
                    </div>
                  )}
                </div>
                <div className="flex flex-wrap items-center gap-2">
                  <button className={btn.secondary} onClick={() => src.openDocument(d.doc_id)}>
                    View
                  </button>
                  {d.source_type === "ocr" && (
                    <Link
                      prefetch={false}
                      href={`/review?id=${encodeURIComponent(src.patientId)}&doc=${encodeURIComponent(d.doc_id)}`}
                      className={cx(btn.secondary, low && "border-amber-400 text-amber-900 dark:text-amber-200")}
                    >
                      Review transcript
                    </Link>
                  )}
                  {canWrite && d.uploaded && (
                    <button
                      className={cx(btn.secondary, "text-red-700 hover:bg-red-50 dark:text-red-400 dark:hover:bg-red-950")}
                      onClick={() => setDel(d)}
                    >
                      Delete
                    </button>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      )}
      <ConfirmDialog
        open={!!del}
        title="Delete this record?"
        message={
          <>
            <p>
              <strong>{del?.original_name || del?.title}</strong> will be removed and the patient&apos;s summary,
              alerts and timeline rebuilt without it.
            </p>
            <p className="mt-2">This cannot be undone. The deletion is recorded in the audit log.</p>
          </>
        }
        confirmLabel="Delete record"
        busy={busy}
        onConfirm={confirmDelete}
        onCancel={() => setDel(null)}
      />
    </div>
  );
}
