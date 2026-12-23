"use client";

import { docChipLabel, docTitle, formatDate, uniq } from "@/lib/format";
import { useSource } from "@/lib/source";
import { cx } from "./ui";

/**
 * Clickable source chips. Evidence ids are grouped by the document they come from and labelled
 * in plain words ("OPD note · 11 Aug"); the evidence ids stay in the tooltip for auditors.
 * Clicking opens the source viewer with every cited sentence of that document highlighted.
 */
export function EvidenceChips({ ids, className }: { ids?: string[]; className?: string }) {
  const src = useSource();
  const list = uniq(ids ?? []);
  if (list.length === 0) return null;

  const groups: { key: string; label: string; title: string; eids: string[] }[] = [];
  for (const eid of list) {
    const doc = src.docOf(eid);
    const key = doc?.doc_id ?? `?${eid}`;
    let g = groups.find((x) => x.key === key);
    if (!g) {
      g = {
        key,
        label: doc ? docChipLabel(doc, src.refYear) : "Source",
        title: doc ? `${docTitle(doc)}${doc.date ? `, ${formatDate(doc.date)}` : ""}` : "Source document",
        eids: [],
      };
      groups.push(g);
    }
    g.eids.push(eid);
  }

  return (
    <span className={cx("inline-flex flex-wrap gap-1 align-middle", className)}>
      {groups.map((g) => {
        const active = !!src.active && g.eids.includes(src.active);
        const related = !active && g.eids.some((e) => src.related.includes(e));
        return (
          <button
            key={g.key}
            type="button"
            data-chip={g.eids.join(" ")}
            onClick={(e) => {
              e.stopPropagation();
              src.openEvidence(g.eids[0], list);
            }}
            title={`${g.title} · evidence ${g.eids.join(", ")}. Click to see the exact sentence${g.eids.length > 1 ? "s" : ""}.`}
            className={cx(
              "inline-flex items-center gap-1 rounded-full border px-2 py-px text-xs font-medium leading-5 transition-colors",
              active
                ? "border-yellow-500 bg-yellow-300 text-yellow-950"
                : related
                  ? "border-yellow-400 bg-yellow-100 text-yellow-900 dark:bg-yellow-900/40 dark:text-yellow-100"
                  : "border-teal-200 bg-teal-50 text-teal-800 hover:border-yellow-500 hover:bg-yellow-200 hover:text-yellow-950 dark:border-teal-800 dark:bg-teal-950 dark:text-teal-200 dark:hover:bg-yellow-300 dark:hover:text-yellow-950",
            )}
          >
            <svg className="h-3 w-3 shrink-0 opacity-70" viewBox="0 0 16 16" fill="currentColor" aria-hidden="true">
              <path d="M4 1.5h5.5L13 5v9.5H4z" opacity=".35" />
              <path d="M4 1h5.7L13.5 4.8V15H4zM5 2v12h7.5V5.5H9.2V2zm1 6h5v1H6zm0 2.5h4v1H6z" />
            </svg>
            {g.label}
            {g.eids.length > 1 && <span className="opacity-60">×{g.eids.length}</span>}
          </button>
        );
      })}
    </span>
  );
}
