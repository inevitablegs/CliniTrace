"use client";

import { useMemo, useState } from "react";
import { formatDate, titleCase } from "@/lib/format";
import { useSource } from "@/lib/source";
import type { Fact } from "@/lib/types";
import { EvidenceChips } from "../Chips";
import { AssertionBadge, CheckList, FactTypeBadge, attrsText } from "../FactBits";
import { EmptyState, ErrorBox, Skeleton, cx } from "../ui";

function FactsTable({ facts }: { facts: Fact[] }) {
  return (
    <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
      <table className="w-full min-w-[40rem] text-left text-sm">
        <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/60 dark:text-slate-400">
          <tr>
            <th className="px-3 py-2 font-medium">Type</th>
            <th className="px-3 py-2 font-medium">Name</th>
            <th className="px-3 py-2 font-medium">Details</th>
            <th className="px-3 py-2 font-medium">Assertion</th>
            <th className="px-3 py-2 font-medium">Date</th>
            <th className="px-3 py-2 font-medium">Source</th>
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
          {facts.map((f) => (
            <tr key={f.fact_id} className="align-top">
              <td className="px-3 py-2">
                <FactTypeBadge type={f.type} />
              </td>
              <td className="px-3 py-2">
                <span className="font-medium">{f.name}</span>
                {f.surface && f.surface.toLowerCase() !== f.name.toLowerCase() && (
                  <span className="block text-xs text-slate-500">as written: {f.surface}</span>
                )}
                <span className="block font-mono text-[11px] text-slate-400">
                  {f.fact_id}
                  {f.extractor ? ` · ${f.extractor}` : ""}
                </span>
              </td>
              <td className="px-3 py-2 text-slate-700 dark:text-slate-300">{attrsText(f.attrs) || "-"}</td>
              <td className="px-3 py-2">
                <AssertionBadge assertion={f.assertion} />
              </td>
              <td className="whitespace-nowrap px-3 py-2">{formatDate(f.date) || "-"}</td>
              <td className="px-3 py-2">
                <EvidenceChips ids={f.evidence_ids} />
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function FactsTab() {
  const src = useSource();
  const [type, setType] = useState<string>("all");
  const [q, setQ] = useState("");

  const all = useMemo(() => src.facts?.facts ?? [], [src.facts]);
  const types = useMemo(() => Array.from(new Set(all.map((f) => f.type))).sort(), [all]);
  const shown = all.filter(
    (f) =>
      (type === "all" || f.type === type) &&
      (!q.trim() ||
        f.name.toLowerCase().includes(q.trim().toLowerCase()) ||
        (f.surface ?? "").toLowerCase().includes(q.trim().toLowerCase())),
  );

  if (src.factsError) return <ErrorBox message={src.factsError} />;
  if (!src.facts) return <Skeleton lines={8} />;
  const rejected = src.facts.rejected ?? [];

  return (
    <div className="space-y-6">
      <section className="space-y-3">
        <div>
          <h3 className="font-semibold">Extracted from the records ({all.length})</h3>
          <p className="text-slate-600 dark:text-slate-400">
            Each item was read from one sentence or table row and checked against it: the name and values appear in
            the source and the date matches. Summaries and answers use only these items.
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-1.5">
          {["all", ...types].map((t) => (
            <button
              key={t}
              onClick={() => setType(t)}
              aria-pressed={type === t}
              className={cx(
                "rounded-full border px-2.5 py-0.5 text-xs font-medium",
                type === t
                  ? "border-teal-700 bg-teal-700 text-white dark:border-teal-600 dark:bg-teal-600"
                  : "border-slate-300 text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-300 dark:hover:bg-slate-800",
              )}
            >
              {t === "all" ? "All" : titleCase(t)} ({t === "all" ? all.length : all.filter((f) => f.type === t).length})
            </button>
          ))}
          <input
            type="search"
            value={q}
            onChange={(e) => setQ(e.target.value)}
            placeholder="Filter by name"
            aria-label="Filter facts by name"
            className="ml-auto w-full rounded-md border border-slate-300 bg-white px-2 py-1 text-sm sm:w-48 dark:border-slate-700 dark:bg-slate-900"
          />
        </div>
        {shown.length === 0 ? <EmptyState>No facts match.</EmptyState> : <FactsTable facts={shown} />}
      </section>

      <section className="space-y-3">
        <div>
          <h3 className="font-semibold">Rejected by the checker ({rejected.length})</h3>
          <p className="text-slate-600 dark:text-slate-400">
            Items that failed a check against their source. They are never used in summaries or answers.
          </p>
        </div>
        {rejected.length === 0 ? (
          <EmptyState>Nothing was rejected for this patient.</EmptyState>
        ) : (
          <ul className="space-y-2">
            {rejected.map((f, i) => (
              <li
                key={f.fact_id || i}
                className="rounded-md border border-red-200 bg-red-50/50 px-3 py-2 dark:border-red-900 dark:bg-red-950/20"
              >
                <div className="flex flex-wrap items-center gap-2 text-sm">
                  <FactTypeBadge type={f.type} />
                  <span className="font-medium">{f.name}</span>
                  {f.surface && <span className="text-xs text-slate-500">as written: {f.surface}</span>}
                  <span className="text-xs text-slate-500">{attrsText(f.attrs)}</span>
                  {f.date && <span className="text-xs text-slate-500">{formatDate(f.date)}</span>}
                  <EvidenceChips ids={f.evidence_ids} />
                </div>
                <div className="mt-1">
                  <CheckList checks={f.checks} onlyFailed />
                </div>
              </li>
            ))}
          </ul>
        )}
      </section>
    </div>
  );
}
