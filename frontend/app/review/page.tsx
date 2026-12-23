"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useMemo, useRef, useState } from "react";
import { SeverityBadge } from "@/components/tabs/AlertsTab";
import { useToast } from "@/components/Toast";
import { Badge, Card, ErrorBox, Notice, SegmentedControl, Skeleton, WarnIcon, btn, cx } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";
import { ApiError, api, friendlyError, originalUrl } from "@/lib/api";
import { docTitle, docTypeLabel, formatDate, formatTimestamp, percent, plural, readableDates } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { Alert, DocumentResponse, Transcript } from "@/lib/types";

type Line = { key: number; text: string; conf: number | null; edited: boolean };
let k = 1;

const UNSURE = /\[\?\]|\[illegible\]/i;

function flagOf(l: Line, min: number): string | null {
  if (UNSURE.test(l.text)) return "Unsure word";
  if (!l.edited && l.conf !== null && l.conf < min) return `Low confidence ${percent(l.conf)}`;
  return null;
}

function OriginalPane({ doc }: { doc: DocumentResponse }) {
  const [zoom, setZoom] = useState(1);
  const o = doc.original;
  if (!o) {
    return (
      <div className="flex h-full items-center justify-center p-6 text-sm text-slate-500">
        The original file is not available for this document.
      </div>
    );
  }
  const url = originalUrl(o.url);
  if (o.mime === "application/pdf") {
    return (
      <div className="flex h-full flex-col">
        <div className="flex items-center justify-end gap-2 border-b border-slate-200 px-3 py-1.5 text-xs dark:border-slate-800">
          <a href={url} target="_blank" rel="noreferrer" className={btn.link}>
            Open PDF in a new tab
          </a>
        </div>
        <iframe title="Original PDF" src={url} className="min-h-[60vh] w-full flex-1 bg-white" />
      </div>
    );
  }
  return (
    <div className="flex h-full flex-col">
      <div className="flex items-center gap-1 border-b border-slate-200 px-3 py-1.5 text-xs dark:border-slate-800">
        <span className="mr-auto text-slate-500">Zoom {Math.round(zoom * 100)}%</span>
        <button className={btn.secondary} onClick={() => setZoom((z) => Math.max(0.5, z - 0.25))} aria-label="Zoom out">
          -
        </button>
        <button className={btn.secondary} onClick={() => setZoom(1)}>
          Fit
        </button>
        <button className={btn.secondary} onClick={() => setZoom((z) => Math.min(4, z + 0.25))} aria-label="Zoom in">
          +
        </button>
      </div>
      <div className="min-h-0 flex-1 overflow-auto bg-slate-100 p-2 dark:bg-slate-950">
        {/* eslint-disable-next-line @next/next/no-img-element */}
        <img src={url} alt={`Original of ${doc.document.title}`} style={{ width: `${zoom * 100}%` }} className="max-w-none bg-white shadow" />
      </div>
    </div>
  );
}

function Review({ pid, docId }: { pid: string; docId: string }) {
  const { can, me } = useSession();
  const toast = useToast();
  const canEdit = can("records:write");
  const [doc, setDoc] = useState<DocumentResponse | null>(null);
  const [tr, setTr] = useState<Transcript | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [noTranscript, setNoTranscript] = useState(false);
  const [lines, setLines] = useState<Line[]>([]);
  const [mode, setMode] = useState<"lines" | "text">("lines");
  const [plain, setPlain] = useState("");
  const [dirty, setDirty] = useState(false);
  const [saving, setSaving] = useState(false);
  const [saved, setSaved] = useState<{ alerts: Alert[] } | null>(null);
  const inputs = useRef(new Map<number, HTMLInputElement>());
  const focusKey = useRef<{ key: number; pos: number } | null>(null);

  const load = useCallback(() => {
    setError(null);
    Promise.all([api.document(pid, docId), api.transcript(pid, docId).catch((e) => e)])
      .then(([d, t]) => {
        setDoc(d);
        if (t instanceof ApiError && t.status === 404) {
          setNoTranscript(true);
          return;
        }
        if (t instanceof Error) throw t;
        setTr(t);
        setLines(t.lines.map((l: { text: string; conf: number | null }) => ({ key: k++, text: l.text, conf: l.conf, edited: false })));
        setDirty(false);
      })
      .catch((e) => setError(friendlyError(e)));
  }, [pid, docId]);
  useEffect(load, [load]);

  // warn before leaving with unsaved edits
  useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => {
      e.preventDefault();
    };
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  useEffect(() => {
    const f = focusKey.current;
    if (!f) return;
    const el = inputs.current.get(f.key);
    if (el) {
      el.focus();
      el.setSelectionRange(f.pos, f.pos);
    }
    focusKey.current = null;
  });

  const min = tr?.min_confidence ?? 0.85;
  const flagged = useMemo(() => lines.filter((l) => flagOf(l, min)), [lines, min]);

  const edit = (key: number, text: string) => {
    setDirty(true);
    setSaved(null);
    setLines((ls) => ls.map((l) => (l.key === key ? { ...l, text, edited: true } : l)));
  };

  const onKey = (e: React.KeyboardEvent<HTMLInputElement>, idx: number) => {
    const el = e.currentTarget;
    const line = lines[idx];
    if (e.key === "Enter") {
      e.preventDefault();
      const pos = el.selectionStart ?? line.text.length;
      const nl: Line = { key: k++, text: line.text.slice(pos), conf: null, edited: true };
      setLines((ls) => [...ls.slice(0, idx), { ...line, text: line.text.slice(0, pos), edited: true }, nl, ...ls.slice(idx + 1)]);
      focusKey.current = { key: nl.key, pos: 0 };
      setDirty(true);
    } else if (e.key === "Backspace" && el.selectionStart === 0 && el.selectionEnd === 0 && idx > 0) {
      e.preventDefault();
      const prev = lines[idx - 1];
      setLines((ls) => [...ls.slice(0, idx - 1), { ...prev, text: prev.text + line.text, edited: true }, ...ls.slice(idx + 1)]);
      focusKey.current = { key: prev.key, pos: prev.text.length };
      setDirty(true);
    } else if (e.key === "ArrowDown" && idx < lines.length - 1) {
      focusKey.current = { key: lines[idx + 1].key, pos: el.selectionStart ?? 0 };
      setLines((ls) => [...ls]);
    } else if (e.key === "ArrowUp" && idx > 0) {
      focusKey.current = { key: lines[idx - 1].key, pos: el.selectionStart ?? 0 };
      setLines((ls) => [...ls]);
    }
  };

  const switchMode = (m: "lines" | "text") => {
    if (m === mode) return;
    if (m === "text") setPlain(lines.map((l) => l.text).join("\n"));
    else {
      const old = new Map(lines.map((l) => [l.text, l]));
      setLines(
        plain.split("\n").map((t) => {
          const same = old.get(t);
          return same ? { ...same, key: k++ } : { key: k++, text: t, conf: null, edited: true };
        }),
      );
    }
    setMode(m);
  };

  const jumpNext = () => {
    if (mode !== "lines" || flagged.length === 0) return;
    const active = document.activeElement;
    const idx = flagged.findIndex((l) => inputs.current.get(l.key) === active);
    const next = flagged[(idx + 1) % flagged.length];
    const el = inputs.current.get(next.key);
    el?.scrollIntoView({ block: "center", behavior: "smooth" });
    el?.focus();
  };

  const save = async () => {
    const text = mode === "text" ? plain : lines.map((l) => l.text).join("\n");
    if (!text.trim()) {
      toast("The transcript is empty. Nothing was saved.", "error");
      return;
    }
    setSaving(true);
    try {
      const r = await api.saveTranscript(pid, docId, text);
      setSaved({ alerts: r.new_alerts });
      setDirty(false);
      toast("Transcript saved. The summary has been rebuilt from your corrections.", "success");
      const [d, t] = await Promise.all([api.document(pid, docId), api.transcript(pid, docId)]);
      setDoc(d);
      setTr(t);
      setLines(t.lines.map((l) => ({ key: k++, text: l.text, conf: l.conf, edited: false })));
      if (mode === "text") setPlain(t.lines.map((l) => l.text).join("\n"));
    } catch (e) {
      toast(friendlyError(e), "error");
    } finally {
      setSaving(false);
    }
  };

  if (error) return <div className="mx-auto max-w-3xl p-6"><ErrorBox message={error} onRetry={load} /></div>;
  if (!doc) return <div className="mx-auto max-w-6xl p-6"><Skeleton lines={8} /></div>;

  const d = doc.document;
  const reviewedBy = tr?.reviewed_by || d.reviewed_by;
  const engineName = tr?.engine === "vertex" ? "Google Vertex AI" : tr?.engine === "local" ? "Local OCR (this computer)" : tr?.engine === "reviewed" ? "Clinician-reviewed text" : tr?.engine;

  return (
    <div className="mx-auto max-w-[96rem] px-4 py-5">
      <Link prefetch={false} href={`/patient?id=${encodeURIComponent(pid)}&tab=documents`} className={btn.link}>
        &larr; Back to patient documents
      </Link>
      <div className="mt-1 flex flex-wrap items-end gap-x-4 gap-y-2">
        <div className="min-w-0 flex-1">
          <h1 className="text-2xl font-semibold">Review transcript</h1>
          <p className="text-slate-600 dark:text-slate-400">
            {docTypeLabel(d)}: {docTitle(d)}
            {d.date && ` · ${formatDate(d.date)}`}
            {d.original_name && <span className="text-slate-500"> · {d.original_name}</span>}
          </p>
        </div>
        {reviewedBy && (
          <Badge tone="green">
            Reviewed by {reviewedBy}
            {tr?.reviewed_at ? `, ${formatTimestamp(tr.reviewed_at)}` : ""}
          </Badge>
        )}
      </div>

      {noTranscript ? (
        <div className="mt-4">
          <Notice>This document was read directly from text, not by OCR, so there is no transcript to review.</Notice>
        </div>
      ) : (
        <>
          <div className="mt-3">
            <Notice tone="warn">
              Compare every drug name, dose and number with the original. OCR can be confidently wrong: in testing,
              local OCR read &ldquo;Glycomet&rdquo; as &ldquo;Glycome+&rdquo; with 100% confidence. Your corrected text replaces the OCR text
              and the summary is rebuilt from it.
            </Notice>
          </div>
          <div className="mt-4 grid gap-4 lg:grid-cols-2">
            <Card className="flex h-[70vh] flex-col overflow-hidden">
              <div className="border-b border-slate-200 px-4 py-2 text-sm font-semibold dark:border-slate-800">Original</div>
              <div className="min-h-0 flex-1">
                <OriginalPane doc={doc} />
              </div>
            </Card>
            <Card className="flex h-[70vh] flex-col overflow-hidden">
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-200 px-4 py-2 dark:border-slate-800">
                <span className="text-sm font-semibold">Transcript</span>
                <span className="text-xs text-slate-500">
                  {engineName}
                  {tr?.model ? ` · model ${tr.model.replace(/^(google )?vertex ai /i, "")}` : ""}
                </span>
                <span className="ml-auto">
                  <SegmentedControl
                    label="Editing mode"
                    value={mode}
                    onChange={switchMode}
                    options={[
                      { value: "lines", label: "Line by line" },
                      { value: "text", label: "Plain text" },
                    ]}
                  />
                </span>
              </div>
              <div className="flex flex-wrap items-center gap-2 border-b border-slate-100 px-4 py-1.5 text-xs dark:border-slate-800">
                {flagged.length > 0 ? (
                  <>
                    <WarnIcon className="h-3.5 w-3.5 text-amber-500" />
                    <span>{plural(flagged.length, "line")} to check (low confidence or an unsure word)</span>
                    {mode === "lines" && (
                      <button className={cx(btn.link, "text-xs")} onClick={jumpNext}>
                        Go to next
                      </button>
                    )}
                  </>
                ) : (
                  <span className="text-slate-500">
                    {tr?.engine === "vertex"
                      ? "Vertex AI gives no confidence scores; it marks unsure words with [?]. Check every line."
                      : "No line was flagged. Still compare drug names and doses with the original."}
                  </span>
                )}
              </div>
              <div className="min-h-0 flex-1 overflow-auto">
                {mode === "text" ? (
                  <textarea
                    value={plain}
                    readOnly={!canEdit}
                    onChange={(e) => {
                      setPlain(e.target.value);
                      setDirty(true);
                      setSaved(null);
                    }}
                    aria-label="Transcript text"
                    className="h-full min-h-[50vh] w-full resize-none bg-transparent p-4 font-mono text-sm leading-6 focus:outline-none"
                  />
                ) : (
                  <ol className="py-1">
                    {lines.map((l, i) => {
                      const flag = flagOf(l, min);
                      return (
                        <li
                          key={l.key}
                          className={cx(
                            "flex items-center gap-2 border-l-4 px-3 py-0.5",
                            flag ? "border-l-amber-400 bg-amber-50 dark:bg-amber-950/30" : "border-l-transparent",
                          )}
                        >
                          <span className="w-6 shrink-0 text-right font-mono text-[11px] text-slate-400">{i + 1}</span>
                          <input
                            ref={(el) => {
                              if (el) inputs.current.set(l.key, el);
                              else inputs.current.delete(l.key);
                            }}
                            value={l.text}
                            readOnly={!canEdit}
                            onChange={(e) => edit(l.key, e.target.value)}
                            onKeyDown={(e) => onKey(e, i)}
                            aria-label={`Line ${i + 1}${flag ? `, ${flag}` : ""}`}
                            className="min-w-0 flex-1 rounded border border-transparent bg-transparent px-1.5 py-1 font-mono text-sm hover:border-slate-200 focus:border-teal-500 focus:bg-white focus:outline-none dark:hover:border-slate-700 dark:focus:bg-slate-900"
                          />
                          <span
                            className={cx(
                              "w-24 shrink-0 text-right text-[11px]",
                              flag ? "font-semibold text-amber-700 dark:text-amber-300" : "text-slate-400",
                            )}
                          >
                            {flag ?? (l.edited ? "edited" : l.conf !== null ? percent(l.conf) : "")}
                          </span>
                        </li>
                      );
                    })}
                  </ol>
                )}
              </div>
              <div className="flex flex-wrap items-center gap-3 border-t border-slate-200 px-4 py-3 dark:border-slate-800">
                {canEdit ? (
                  <>
                    <button className={btn.primary} onClick={save} disabled={saving || !dirty}>
                      {saving ? "Saving and rebuilding..." : "Save corrections"}
                    </button>
                    {!dirty && !saved && (
                      <button className={btn.secondary} onClick={save} disabled={saving} title="Confirms the transcript as checked, without changes">
                        Mark as reviewed
                      </button>
                    )}
                    {dirty && (
                      <button className={btn.secondary} onClick={load} disabled={saving}>
                        Discard changes
                      </button>
                    )}
                    <span className="text-xs text-slate-500">
                      Saved as reviewed by {me?.name ?? "you"}. Enter splits a line; Backspace at the start joins lines.
                    </span>
                  </>
                ) : (
                  <span className="text-sm text-slate-500">Your role can view but not edit transcripts.</span>
                )}
              </div>
            </Card>
          </div>
          {saved && (
            <Card className="mt-4 p-4">
              <p className="font-semibold text-emerald-800 dark:text-emerald-300">Saved. The patient summary now uses your corrected text.</p>
              {saved.alerts.length > 0 ? (
                <ul className="mt-2 space-y-1 text-sm">
                  <li className="font-medium">New alerts from the corrected text:</li>
                  {saved.alerts.map((a) => (
                    <li key={a.alert_id}>
                      <SeverityBadge severity={a.severity} /> {readableDates(a.message)}
                    </li>
                  ))}
                </ul>
              ) : (
                <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">No new alerts.</p>
              )}
              <Link prefetch={false} href={`/patient?id=${encodeURIComponent(pid)}`} className={cx(btn.primary, "mt-3")}>
                Open the updated summary
              </Link>
            </Card>
          )}
        </>
      )}
    </div>
  );
}

function ReviewPage() {
  const p = useSearchParams();
  const id = p.get("id");
  const doc = p.get("doc");
  if (!id || !doc) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <ErrorBox message="No document selected." />
      </div>
    );
  }
  return <Review key={`${id}/${doc}`} pid={id} docId={doc} />;
}

export default function Page() {
  return (
    <RequireUser>
      <Suspense fallback={<div className="p-6"><Skeleton /></div>}>
        <ReviewPage />
      </Suspense>
    </RequireUser>
  );
}
