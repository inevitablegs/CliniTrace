"use client";

import { useEffect, useMemo, useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { formatDate, titleCase } from "@/lib/format";
import { useSource } from "@/lib/source";
import type { TimelineEvent } from "@/lib/types";
import { EvidenceChips } from "../Chips";
import { EmptyState, ErrorBox, Skeleton, cx } from "../ui";
import { Icon } from "../icons";

const KIND_STYLE: Record<string, { dot: string; chip: string; label: string }> = {
  encounter: { dot: "bg-slate-500", chip: "border-slate-400 text-slate-700 dark:text-slate-300", label: "Encounters" },
  medication: { dot: "bg-violet-600", chip: "border-violet-400 text-violet-800 dark:text-violet-300", label: "Medications" },
  problem: { dot: "bg-rose-600", chip: "border-rose-400 text-rose-800 dark:text-rose-300", label: "Problems" },
  lab: { dot: "bg-sky-600", chip: "border-sky-400 text-sky-800 dark:text-sky-300", label: "Labs" },
  result: { dot: "bg-teal-600", chip: "border-teal-400 text-teal-800 dark:text-teal-300", label: "Results" },
  order: { dot: "bg-amber-500", chip: "border-amber-400 text-amber-800 dark:text-amber-300", label: "Orders" },
  allergy: { dot: "bg-red-600", chip: "border-red-400 text-red-800 dark:text-red-300", label: "Allergies" },
};
const FALLBACK = { dot: "bg-slate-400", chip: "border-slate-300 text-slate-700 dark:text-slate-300", label: "" };

function KindIcon({ kind }: { kind: string }) {
  // small glyph inside the timeline dot; shapes differ so colour is not the only cue
  const common = { className: "h-3 w-3 text-white", viewBox: "0 0 16 16", fill: "currentColor", "aria-hidden": true } as const;
  switch (kind) {
    case "medication":
      return (
        <svg {...common}>
          <rect x="2" y="5.5" width="12" height="5" rx="2.5" />
        </svg>
      );
    case "lab":
    case "result":
      return (
        <svg {...common}>
          <path d="M6 2h4v1H9.5v4l3.5 6.5A1 1 0 0 1 12 15H4a1 1 0 0 1-.9-1.5L6.5 7V3H6z" />
        </svg>
      );
    case "allergy":
      return (
        <svg {...common}>
          <path d="M8 1.5 15 14H1z" />
        </svg>
      );
    case "problem":
      return (
        <svg {...common}>
          <path d="M6.5 2h3v4.5H14v3H9.5V14h-3V9.5H2v-3h4.5z" />
        </svg>
      );
    case "order":
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="5" fill="none" stroke="currentColor" strokeWidth="2" />
        </svg>
      );
    default:
      return (
        <svg {...common}>
          <circle cx="8" cy="8" r="3.5" />
        </svg>
      );
  }
}

export function TimelineTab({ patientId }: { patientId: string }) {
  const src = useSource();
  const [events, setEvents] = useState<TimelineEvent[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(new Set());
  const [newestFirst, setNewestFirst] = useState(false);

  const load = () => {
    setError(null);
    api
      .timeline(patientId)
      .then((r) => setEvents(r.events ?? []))
      .catch((e) => setError(friendlyError(e)));
  };
  useEffect(load, [patientId]); // eslint-disable-line react-hooks/exhaustive-deps

  const kinds = useMemo(() => Array.from(new Set((events ?? []).map((e) => e.kind))), [events]);

  const groups = useMemo(() => {
    const shown = (events ?? []).filter((e) => !hidden.has(e.kind));
    const byDate = new Map<string, TimelineEvent[]>();
    for (const e of shown) {
      const d = e.date ?? "";
      const list = byDate.get(d);
      if (list) list.push(e);
      else byDate.set(d, [e]);
    }
    const dates = Array.from(byDate.keys()).sort((a, b) => (a === "" ? 1 : b === "" ? -1 : a.localeCompare(b)));
    if (newestFirst) dates.reverse();
    return dates.map((d) => ({ date: d, events: byDate.get(d)! }));
  }, [events, hidden, newestFirst]);

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!events) return <Skeleton lines={8} />;
  if (events.length === 0) return <EmptyState>No dated events in the record.</EmptyState>;

  const toggle = (k: string) =>
    setHidden((h) => {
      const n = new Set(h);
      if (n.has(k)) n.delete(k);
      else n.add(k);
      return n;
    });

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-slate-200/80 bg-white/80 p-3 shadow-sm backdrop-blur dark:border-slate-800 dark:bg-slate-900/80">
        <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">Show</span>
        {kinds.map((k) => {
          const st = KIND_STYLE[k] ?? FALLBACK;
          const on = !hidden.has(k);
          const n = events.filter((e) => e.kind === k).length;
          return (
            <button
              key={k}
              onClick={() => toggle(k)}
              aria-pressed={on}
              className={cx(
                "inline-flex items-center gap-1.5 rounded-full border px-2.5 py-1 text-xs font-medium transition",
                on ? st.chip : "border-slate-200 text-slate-400 line-through dark:border-slate-800",
              )}
            >
              <span className={cx("h-2 w-2 rounded-full", on ? st.dot : "bg-slate-300")} />
              {st.label || titleCase(k)} ({n})
            </button>
          );
        })}
        <button
          onClick={() => setNewestFirst((v) => !v)}
          className="ml-auto rounded-full border border-slate-300 bg-white px-3 py-1 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:bg-slate-900 dark:hover:bg-slate-800"
        >
          {newestFirst ? "Newest first" : "Oldest first"}
        </button>
      </div>

      {groups.length === 0 && <EmptyState>All event types are hidden.</EmptyState>}

      <ol className="relative ml-3 border-l-2 border-dashed border-teal-200 dark:border-teal-900">
        {groups.map((g) => (
          <li key={g.date || "undated"} className="rise-in mb-5 ml-6">
            <div className="absolute -left-[9px] mt-3 h-4 w-4 rounded-full border-[3px] border-white bg-gradient-to-br from-teal-500 to-teal-700 shadow ring-1 ring-teal-200 dark:border-slate-950 dark:ring-teal-900" />
            <div className="rounded-2xl border border-slate-200/80 bg-white p-3.5 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_4px_14px_-6px_rgb(15_23_42/0.08)] dark:border-slate-800 dark:bg-slate-900">
            <h3 className="inline-flex items-center gap-1.5 rounded-full bg-slate-100 px-2.5 py-0.5 text-sm font-semibold text-slate-800 dark:bg-slate-800 dark:text-slate-200">
              <Icon name="calendar" className="h-3.5 w-3.5 text-teal-600" />
              {g.date ? formatDate(g.date) : "Undated"}
            </h3>
            <ul className="mt-2.5 space-y-2">
              {g.events.map((e, i) => {
                const st = KIND_STYLE[e.kind] ?? FALLBACK;
                return (
                  <li key={i} className="flex items-start gap-2 text-[15px]">
                    <span
                      className={cx("mt-0.5 flex h-5 w-5 shrink-0 items-center justify-center rounded-full", st.dot)}
                      title={titleCase(e.kind)}
                    >
                      <KindIcon kind={e.kind} />
                    </span>
                    <span className="min-w-0 flex-1 leading-relaxed">
                      {e.label} <EvidenceChips ids={e.evidence_ids} />
                      {e.doc_id && (
                        <button
                          onClick={() => src.openDocument(e.doc_id!)}
                          className="ml-1 text-xs text-teal-700 underline underline-offset-2 dark:text-teal-400"
                        >
                          open note
                        </button>
                      )}
                    </span>
                  </li>
                );
              })}
            </ul>
            </div>
          </li>
        ))}
      </ol>
    </div>
  );
}
