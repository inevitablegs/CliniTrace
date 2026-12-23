"use client";

import { formatDate, titleCase } from "@/lib/format";
import type { Check, Fact } from "@/lib/types";
import { Badge, CheckIcon, CrossIcon, cx } from "./ui";

const TYPE_TONE: Record<string, Parameters<typeof Badge>[0]["tone"]> = {
  medication: "violet",
  problem: "rose",
  allergy: "red",
  lab: "sky",
  test_order: "amber",
  vital: "teal",
  social: "indigo",
  encounter: "slate",
  procedure: "green",
  demographic: "slate",
};

export function FactTypeBadge({ type }: { type: string }) {
  return <Badge tone={TYPE_TONE[type] ?? "slate"}>{titleCase(type)}</Badge>;
}

export function AssertionBadge({ assertion }: { assertion?: string }) {
  if (!assertion || assertion === "present") return <Badge tone="green">present</Badge>;
  const tone = assertion === "negated" ? "red" : assertion === "historical" ? "slate" : "amber";
  return <Badge tone={tone}>{assertion}</Badge>;
}

/** "dose: 500 mg, frequency: BD" from a fact's attrs, skipping empty values. */
export function attrsText(attrs?: Record<string, unknown>): string {
  if (!attrs) return "";
  const a = { ...attrs } as Record<string, unknown>;
  const parts: string[] = [];
  if (a.dose !== undefined && a.dose !== "") {
    parts.push(`dose ${a.dose}${a.unit ? ` ${a.unit}` : ""}`);
    delete a.dose;
    delete a.unit;
  } else if (a.value !== undefined && a.value !== "") {
    parts.push(`${a.value}${a.unit ? ` ${a.unit}` : ""}`);
    delete a.value;
    delete a.unit;
  }
  for (const [k, v] of Object.entries(a)) {
    if (v === "" || v === null || v === undefined || v === false) continue;
    const val = typeof v === "object" ? JSON.stringify(v) : String(v);
    parts.push(v === true ? k : `${k.replace(/_/g, " ")} ${val}`);
  }
  return parts.join(" · ");
}

export function FactLine({ fact, className }: { fact: Fact; className?: string }) {
  const attrs = attrsText(fact.attrs);
  return (
    <div className={cx("text-sm", className)}>
      <div className="flex flex-wrap items-center gap-1.5">
        <FactTypeBadge type={fact.type} />
        <span className="font-medium">{fact.name}</span>
        {fact.surface && fact.surface.toLowerCase() !== fact.name.toLowerCase() && (
          <span className="text-slate-500 dark:text-slate-400">(written as &ldquo;{fact.surface}&rdquo;)</span>
        )}
        <AssertionBadge assertion={fact.assertion} />
        <span className="font-mono text-[11px] text-slate-400">{fact.fact_id}</span>
      </div>
      {(attrs || fact.date) && (
        <div className="mt-0.5 text-xs text-slate-600 dark:text-slate-400">
          {attrs}
          {attrs && fact.date && " · "}
          {fact.date && formatDate(fact.date)}
        </div>
      )}
    </div>
  );
}

export function CheckList({ checks, onlyFailed }: { checks?: Check[]; onlyFailed?: boolean }) {
  const list = (checks ?? []).filter((c) => !onlyFailed || !c.passed);
  if (list.length === 0) return null;
  return (
    <ul className="space-y-0.5 text-xs">
      {list.map((c, i) => (
        <li key={`${c.name}-${i}`} className="flex items-start gap-1.5">
          {c.passed ? (
            <CheckIcon className="mt-0.5 shrink-0 text-emerald-600 dark:text-emerald-400" />
          ) : (
            <CrossIcon className="mt-0.5 shrink-0 text-red-600 dark:text-red-400" />
          )}
          <span>
            <span className="font-medium">{titleCase(c.name)}</span>
            {c.detail && <span className="text-slate-500 dark:text-slate-400">: {c.detail}</span>}
          </span>
        </li>
      ))}
    </ul>
  );
}
