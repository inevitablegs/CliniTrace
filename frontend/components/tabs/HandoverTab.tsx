"use client";

import { useEffect, useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { capitalize, formatDate, sectionTitle, severityRank, readableDates } from "@/lib/format";
import type { Alert, Claim, PatientDetail, SummaryResponse } from "@/lib/types";
import { EvidenceChips } from "../Chips";
import { ClaimRow, HeldForReview } from "../Claims";
import { Card, ErrorBox, Skeleton } from "../ui";
import { SeverityBadge } from "./AlertsTab";

const SBAR: { letter: string; title: string; sections: string[]; alerts?: boolean }[] = [
  { letter: "S", title: "Situation", sections: ["snapshot"] },
  { letter: "B", title: "Background", sections: ["problems", "allergies", "medications", "social"] },
  { letter: "A", title: "Assessment", sections: ["labs", "changes"] },
  { letter: "R", title: "Recommendation", sections: ["pending"], alerts: true },
];

function handoverText(patient: PatientDetail, claims: Claim[], alerts: Alert[]): string {
  const m = patient.meta;
  const lines = [`Handover (SBAR): ${m.name} (${m.patient_id}), SYNTHETIC record`, ""];
  for (const part of SBAR) {
    lines.push(`${part.title.toUpperCase()}`);
    for (const sec of part.sections) {
      for (const c of claims.filter((x) => x.section === sec)) {
        const cite = c.evidence_ids.length ? ` [${c.evidence_ids.join(", ")}]` : "";
        lines.push(`- ${c.text}${cite}`);
      }
    }
    if (part.alerts) {
      for (const a of alerts) {
        const cite = a.evidence_ids?.length ? ` [${a.evidence_ids.join(", ")}]` : "";
        lines.push(`- Alert (${a.severity}): ${readableDates(a.message)}${cite}`);
      }
    }
    lines.push("");
  }
  lines.push("Decision support only. Verify against the source records.");
  return lines.join("\n");
}

/** Plain lines straight from the structured state, used only when the summary sentence was held for review. */
function fallback(p: PatientDetail, sec: string): { text: string; evidence_ids?: string[] }[] | null {
  if (sec === "problems") {
    const list = (p.state.problems ?? []).filter((x) => x.status === "active");
    if (list.length === 0) return null;
    return list.map((x) => ({
      text: `${capitalize(x.name)}${x.icd10 ? ` (${x.icd10})` : ""}: ${x.status}${x.first_seen ? `, first documented ${formatDate(x.first_seen)}` : ""}.`,
      evidence_ids: x.evidence_ids,
    }));
  }
  if (sec === "medications") {
    const list = (p.state.medications ?? []).filter((x) => x.status === "active");
    if (list.length === 0) return null;
    return list.map((x) => ({
      text: `${capitalize(x.name)}${x.surface && x.surface.toLowerCase() !== x.name ? ` (${x.surface})` : ""} ${[x.dose, x.frequency].filter(Boolean).join(" ")}`.trim() + ".",
      evidence_ids: x.evidence_ids,
    }));
  }
  return null;
}

export function HandoverTab({ patient }: { patient: PatientDetail }) {
  const pid = patient.meta.patient_id;
  const [data, setData] = useState<SummaryResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api
      .summary(pid, "2min", "template")
      .then(setData)
      .catch((e) => setError(friendlyError(e)));
  };
  useEffect(load, [pid]); // eslint-disable-line react-hooks/exhaustive-deps

  if (error) return <ErrorBox message={error} onRetry={load} />;
  if (!data) return <Skeleton lines={8} />;

  const alerts = [...patient.alerts].sort((a, b) => severityRank(a.severity) - severityRank(b.severity));

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(handoverText(patient, data.claims, alerts));
      setCopied("Copied with citations.");
    } catch {
      setCopied("Copy is blocked by this browser. Select the text instead.");
    }
    setTimeout(() => setCopied(null), 2500);
  };

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        <p className="text-sm text-slate-600 dark:text-slate-400">
          Shift handover built from the verified 2-minute summary and open alerts. Chips stay clickable.
        </p>
        <button
          onClick={copy}
          className="ml-auto rounded border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
        >
          Copy as text
        </button>
        {copied && <span className="text-xs text-slate-500">{copied}</span>}
      </div>
      {SBAR.map((part) => {
        const claims = data.claims.filter((c) => part.sections.includes(c.section));
        const showAlerts = part.alerts && alerts.length > 0;
        return (
          <Card key={part.letter} className="flex gap-3 p-4">
            <div className="flex h-9 w-9 shrink-0 items-center justify-center rounded-md bg-teal-700 text-lg font-bold text-white dark:bg-teal-600">
              {part.letter}
            </div>
            <div className="min-w-0 flex-1">
              <h3 className="font-semibold">{part.title}</h3>
              {claims.length === 0 && !showAlerts && !part.sections.some((sec) => fallback(patient, sec)) && (
                <p className="mt-1 text-sm text-slate-500">Nothing documented for this part.</p>
              )}
              {part.sections.map((sec) => {
                const items = claims.filter((c) => c.section === sec);
                if (items.length === 0) {
                  const fb = fallback(patient, sec);
                  if (!fb) return null;
                  return (
                    <div key={sec} className="mt-2">
                      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        {sectionTitle(sec)}
                      </div>
                      <p className="mt-0.5 text-xs text-amber-800 dark:text-amber-300">
                        The summary statement for this part is held for review; listed from the verified fact store
                        instead.
                      </p>
                      <ul className="mt-1 space-y-1 text-[15px]">
                        {fb.map((f, i) => (
                          <li key={i} className="leading-relaxed">
                            {f.text} <EvidenceChips ids={f.evidence_ids} />
                          </li>
                        ))}
                      </ul>
                    </div>
                  );
                }
                return (
                  <div key={sec} className="mt-2">
                    {part.sections.length > 1 && (
                      <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">
                        {sectionTitle(sec)}
                      </div>
                    )}
                    <ul className="mt-1 space-y-1 text-[15px]">
                      {items.map((c) => (
                        <ClaimRow key={c.claim_id} claim={c} showBadge={false} />
                      ))}
                    </ul>
                  </div>
                );
              })}
              {showAlerts && (
                <div className="mt-2">
                  <div className="text-xs font-semibold uppercase tracking-wide text-slate-500">Open alerts</div>
                  <ul className="mt-1 space-y-1.5 text-[15px]">
                    {alerts.map((a) => (
                      <li key={a.alert_id} className="leading-relaxed">
                        <SeverityBadge severity={a.severity} /> {readableDates(a.message)} <EvidenceChips ids={a.evidence_ids} />
                      </li>
                    ))}
                  </ul>
                </div>
              )}
            </div>
          </Card>
        );
      })}
      <HeldForReview claims={data.rejected} label="Statements held for review" />
    </div>
  );
}
