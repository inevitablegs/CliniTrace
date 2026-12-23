"use client";

import Link from "next/link";
import { useEffect, useMemo, useRef } from "react";
import { originalUrl } from "@/lib/api";
import { docTitle, docTypeLabel, formatDate, percent, titleCase } from "@/lib/format";
import { factsForEvidence, useSource } from "@/lib/source";
import type { Evidence } from "@/lib/types";
import { CheckList, FactLine } from "./FactBits";
import { OcrBadge } from "./tabs/DocumentsTab";
import { Badge, ErrorBox, SegmentedControl, Spinner, WarnIcon, btn, cx } from "./ui";

const MIN_CONF = 0.85;

type Segment = { text: string; ev?: Evidence };

function segments(text: string, evidence: Evidence[]): Segment[] {
  const out: Segment[] = [];
  let cursor = 0;
  const sorted = [...evidence].sort((a, b) => a.start - b.start || a.end - b.end);
  for (const ev of sorted) {
    if (ev.start < cursor || ev.end > text.length || ev.end <= ev.start) continue; // overlap or bad offsets
    if (ev.start > cursor) out.push({ text: text.slice(cursor, ev.start) });
    out.push({ text: text.slice(ev.start, ev.end), ev });
    cursor = ev.end;
  }
  if (cursor < text.length) out.push({ text: text.slice(cursor) });
  return out;
}

export function SourceViewer() {
  const src = useSource();
  const { doc, active, related, loading, error, nonce, open, view } = src;
  const showOriginal = view === "original" && !!doc?.original;
  const scrollBox = useRef<HTMLDivElement>(null);
  const activeEl = useRef<HTMLSpanElement | null>(null);

  const segs = useMemo(() => (doc ? segments(doc.document.text, doc.evidence) : []), [doc]);
  const activeEv = doc?.evidence.find((e) => e.evidence_id === active) ?? null;
  const relatedHere = related.filter((r) => doc?.evidence.some((e) => e.evidence_id === r));
  const activeFacts = active ? factsForEvidence(src, active) : undefined;

  // Scroll the cited span into the middle of the text pane (without scrolling the whole page) and flash it.
  useEffect(() => {
    const box = scrollBox.current;
    if (!box) return;
    const el = activeEl.current;
    if (!el || !active) {
      box.scrollTo({ top: 0 });
      return;
    }
    const top = el.offsetTop - box.clientHeight / 2 + el.offsetHeight / 2;
    box.scrollTo({ top: Math.max(0, top), behavior: "smooth" });
    el.classList.remove("cite-flash");
    void el.offsetWidth; // restart the animation
    el.classList.add("cite-flash");
  }, [nonce, doc, active]);

  return (
    <>
      {/* backdrop for the drawer on narrow screens */}
      <div
        className={cx("fixed inset-0 z-40 bg-slate-900/40 lg:hidden", open ? "block" : "hidden")}
        onClick={src.close}
        aria-hidden="true"
      />
      <aside
        aria-label="Source viewer"
        className={cx(
          "fixed inset-y-0 right-0 z-50 w-full max-w-lg flex-col border-l border-slate-200 bg-white shadow-xl sm:w-[32rem]",
          "dark:border-slate-800 dark:bg-slate-900",
          "lg:sticky lg:top-24 lg:z-auto lg:h-[calc(100vh-7rem)] lg:w-auto lg:max-w-none lg:rounded-lg lg:border lg:shadow-sm",
          open ? "flex" : "hidden lg:flex",
        )}
      >
        <div className="flex items-start gap-2 border-b border-slate-200 px-4 py-3 dark:border-slate-800">
          <div className="min-w-0 flex-1">
            <div className="text-xs font-semibold uppercase tracking-wide text-teal-700 dark:text-teal-400">
              Source viewer
            </div>
            {doc ? (
              <>
                <div className="truncate font-semibold">{docTitle(doc.document)}</div>
                <div className="text-xs text-slate-500 dark:text-slate-400">
                  {[docTypeLabel(doc.document), formatDate(doc.document.date), doc.document.author]
                    .filter(Boolean)
                    .join(" · ")}
                </div>
                {(doc.document.source_type === "ocr" || doc.original) && (
                  <div className="mt-1.5 flex flex-wrap items-center gap-2">
                    <OcrBadge doc={doc.document} />
                    {doc.original && (
                      <SegmentedControl
                        label="Show"
                        value={view}
                        onChange={src.setView}
                        options={[
                          { value: "text", label: "Text" },
                          { value: "original", label: "Original" },
                        ]}
                      />
                    )}
                    {doc.document.source_type === "ocr" && (
                      <Link
                        prefetch={false}
                        href={`/review?id=${encodeURIComponent(src.patientId)}&doc=${encodeURIComponent(doc.document.doc_id)}`}
                        className={cx(btn.link, "text-xs")}
                      >
                        Review transcript
                      </Link>
                    )}
                  </div>
                )}
              </>
            ) : (
              <div className="text-sm text-slate-500 dark:text-slate-400">No source open</div>
            )}
          </div>
          {loading && <Spinner label="" />}
          <button
            onClick={src.close}
            className="rounded px-2 py-1 text-sm text-slate-600 hover:bg-slate-100 lg:hidden dark:text-slate-300 dark:hover:bg-slate-800"
          >
            Close
          </button>
        </div>

        {error && (
          <div className="p-3">
            <ErrorBox message={error} />
          </div>
        )}

        {!doc && !loading && !error && (
          <div className="p-6 text-sm text-slate-600 dark:text-slate-400">
            <p className="font-medium text-slate-800 dark:text-slate-200">Every statement links to its source.</p>
            <p className="mt-2">
              Click a source link such as{" "}
              <span className="rounded-full border border-teal-200 bg-teal-50 px-2 py-px text-xs font-medium text-teal-800 dark:border-teal-800 dark:bg-teal-950 dark:text-teal-200">
                OPD note · 11 Aug
              </span>{" "}
              next to any statement. The original record opens here with the exact sentence highlighted, and the
              medicines, problems or results extracted from it.
            </p>
          </div>
        )}

        {doc && active && (
          <div className="max-h-[40%] shrink-0 overflow-auto border-b border-slate-200 bg-yellow-50/60 px-4 py-3 dark:border-slate-800 dark:bg-yellow-950/20">
            <div className="flex flex-wrap items-center gap-2 text-xs">
              <span className="rounded bg-yellow-300 px-1.5 font-semibold text-yellow-950" title={`Evidence ${active}`}>
                Cited sentence
              </span>
              <span className="font-mono text-slate-400">{active}</span>
              {activeEv?.section && <Badge>{titleCase(activeEv.section)}</Badge>}
              {activeEv?.date && <span className="text-slate-500">{formatDate(activeEv.date)}</span>}
              {relatedHere.length > 0 && (
                <span className="text-slate-500">Also cited by this statement: {relatedHere.join(", ")}</span>
              )}
            </div>
            {activeEv?.ocr && (
              <p
                className={cx(
                  "mt-1.5 flex items-center gap-1 text-xs",
                  activeEv.ocr_conf != null && activeEv.ocr_conf < MIN_CONF
                    ? "font-medium text-amber-800 dark:text-amber-300"
                    : "text-slate-500",
                )}
              >
                {activeEv.ocr_conf != null && activeEv.ocr_conf < MIN_CONF && <WarnIcon className="h-3.5 w-3.5" />}
                Read by OCR
                {activeEv.ocr_conf != null
                  ? `, line confidence ${percent(activeEv.ocr_conf)}${activeEv.ocr_conf < MIN_CONF ? ": check against the original" : ""}`
                  : ": no confidence score, compare with the original"}
              </p>
            )}
            {showOriginal && activeEv && (
              <p className="mt-1.5 rounded bg-white/70 px-2 py-1 font-mono text-xs dark:bg-slate-900/60">&ldquo;{activeEv.text}&rdquo;</p>
            )}
            {!activeEv && !loading && (
              <p className="mt-2 text-sm text-slate-500">This evidence is not part of the open document.</p>
            )}
            <div className="mt-2 text-xs font-semibold uppercase tracking-wide text-slate-500">
              Facts extracted from this sentence
            </div>
            {activeFacts === undefined ? (
              <Spinner className="mt-1" />
            ) : activeFacts.length === 0 ? (
              <p className="mt-1 text-sm text-slate-500">No verified fact was extracted from this sentence.</p>
            ) : (
              <ul className="mt-1 space-y-2">
                {activeFacts.map((f) => (
                  <li key={f.fact_id}>
                    <FactLine fact={f} />
                    {f.checks && f.checks.length > 0 && (
                      <details className="mt-0.5">
                        <summary className="cursor-pointer text-xs text-slate-500">
                          Verifier checks ({f.checks.filter((c) => c.passed).length}/{f.checks.length} passed)
                        </summary>
                        <CheckList checks={f.checks} />
                      </details>
                    )}
                  </li>
                ))}
              </ul>
            )}
          </div>
        )}

        {showOriginal && doc?.original && (
          <div className="min-h-0 flex-1 overflow-auto bg-slate-100 p-2 dark:bg-slate-950">
            {doc.original.mime === "application/pdf" ? (
              <iframe title="Original document" src={originalUrl(doc.original.url)} className="h-full min-h-[60vh] w-full bg-white" />
            ) : (
              /* eslint-disable-next-line @next/next/no-img-element */
              <img src={originalUrl(doc.original.url)} alt={`Original of ${doc.document.title}`} className="w-full bg-white shadow" />
            )}
          </div>
        )}
        <div ref={scrollBox} className={cx("relative min-h-0 flex-1 overflow-auto px-4 py-3", showOriginal && "hidden")}>
          {doc && (
            <pre className="whitespace-pre-wrap break-words font-mono text-[13px] leading-6 text-slate-800 dark:text-slate-200">
              {segs.map((s, i) => {
                if (!s.ev) return <span key={i}>{s.text}</span>;
                const eid = s.ev.evidence_id;
                const isActive = eid === active;
                const isRelated = !isActive && relatedHere.includes(eid);
                return (
                  <span
                    key={i}
                    role="button"
                    tabIndex={0}
                    ref={isActive ? activeEl : undefined}
                    onClick={() => src.selectSpan(eid)}
                    onKeyDown={(e) => {
                      if (e.key === "Enter" || e.key === " ") {
                        e.preventDefault();
                        src.selectSpan(eid);
                      }
                    }}
                    title={`${eid}${s.ev.section ? ` · ${s.ev.section}` : ""}${s.ev.ocr && s.ev.ocr_conf != null ? ` · OCR confidence ${percent(s.ev.ocr_conf)}` : ""}: click to see extracted facts`}
                    className={cx(
                      "cursor-pointer rounded-sm transition-colors [box-decoration-break:clone]",
                      isActive
                        ? "bg-yellow-300 text-yellow-950 ring-2 ring-yellow-500"
                        : isRelated
                          ? "bg-yellow-100 text-yellow-950 ring-1 ring-yellow-300 dark:bg-yellow-900/50 dark:text-yellow-50"
                          : s.ev.ocr && s.ev.ocr_conf != null && s.ev.ocr_conf < MIN_CONF
                            ? "underline decoration-amber-500 decoration-wavy underline-offset-4 hover:bg-amber-50 dark:hover:bg-amber-950"
                            : "underline decoration-slate-300 decoration-dotted underline-offset-4 hover:bg-teal-50 dark:decoration-slate-600 dark:hover:bg-teal-950",
                    )}
                  >
                    {s.text}
                  </span>
                );
              })}
            </pre>
          )}
        </div>
        {doc && !showOriginal && (
          <div className="border-t border-slate-200 px-4 py-2 text-[11px] text-slate-500 dark:border-slate-800 dark:text-slate-400">
            Underlined text can be cited. Click any part to see what was extracted from it.
          </div>
        )}
      </aside>
    </>
  );
}
