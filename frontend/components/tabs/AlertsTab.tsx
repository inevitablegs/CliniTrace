"use client";

import { severityRank, titleCase, readableDates } from "@/lib/format";
import type { Alert } from "@/lib/types";
import { EvidenceChips } from "../Chips";
import { EmptyState, WarnIcon, cx } from "../ui";

export function SeverityBadge({ severity }: { severity: string }) {
  return (
    <span
      className={cx(
        "inline-flex items-center rounded px-1.5 py-0.5 text-[11px] font-bold uppercase tracking-wide",
        severity === "high" && "bg-red-600 text-white",
        severity === "medium" && "bg-amber-400 text-amber-950",
        severity !== "high" && severity !== "medium" && "bg-slate-300 text-slate-800 dark:bg-slate-700 dark:text-slate-100",
      )}
    >
      {severity}
    </span>
  );
}

export function sortAlerts(alerts: Alert[]): Alert[] {
  return [...alerts].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));
}

export function AlertsTab({ alerts }: { alerts: Alert[] }) {
  if (alerts.length === 0) return <EmptyState>No alerts for this patient.</EmptyState>;
  return (
    <div className="space-y-3">
      <p className="text-sm text-slate-600 dark:text-slate-400">
        Rule-based safety checks run over the verified facts: allergy conflicts, missing information, pending results
        and risky combinations. Each alert cites the sentences that triggered it.
      </p>
      {sortAlerts(alerts).map((a) => (
        <div
          key={a.alert_id}
          className={cx(
            "rounded-lg border-l-4 border-y border-r bg-white p-4 shadow-sm dark:bg-slate-900",
            a.severity === "high" && "border-l-red-600 border-y-red-200 border-r-red-200 dark:border-y-red-900 dark:border-r-red-900",
            a.severity === "medium" &&
              "border-l-amber-500 border-y-amber-200 border-r-amber-200 dark:border-y-amber-900 dark:border-r-amber-900",
            a.severity !== "high" &&
              a.severity !== "medium" &&
              "border-l-slate-400 border-y-slate-200 border-r-slate-200 dark:border-y-slate-800 dark:border-r-slate-800",
          )}
        >
          <div className="flex flex-wrap items-center gap-2">
            <WarnIcon
              className={cx(
                a.severity === "high" ? "text-red-600" : a.severity === "medium" ? "text-amber-500" : "text-slate-400",
              )}
            />
            <SeverityBadge severity={a.severity} />
            <span className="text-sm font-semibold">{titleCase(a.rule)}</span>
            {a.subject && <span className="text-xs text-slate-500">· {a.subject}</span>}
            <span className="ml-auto font-mono text-[11px] text-slate-400">{a.alert_id}</span>
          </div>
          <p className="mt-2 text-[15px]">{readableDates(a.message)}</p>
          {(a.evidence_ids?.length ?? 0) > 0 ? (
            <div className="mt-2 flex flex-wrap items-center gap-2 text-xs text-slate-500">
              Sources: <EvidenceChips ids={a.evidence_ids} />
            </div>
          ) : (
            <p className="mt-2 text-xs text-slate-500">
              Raised because the information is absent from every source document.
            </p>
          )}
        </div>
      ))}
    </div>
  );
}
