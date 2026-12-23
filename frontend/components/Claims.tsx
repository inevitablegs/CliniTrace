"use client";

import { useEffect, useRef, useState } from "react";
import { SUMMARY_SECTIONS, sectionTitle, titleCase } from "@/lib/format";
import type { Claim, Coverage } from "@/lib/types";
import { EvidenceChips } from "./Chips";
import { CheckList } from "./FactBits";
import { IconTile, type IconName, type TileTone } from "./icons";
import { Badge, CheckIcon, WarnIcon, cx } from "./ui";

const SECTION_STYLE: Record<string, [IconName, TileTone]> = {
  snapshot: ["stethoscope", "teal"],
  allergies: ["allergy", "red"],
  problems: ["heart", "rose"],
  medications: ["pill", "violet"],
  changes: ["sparkles", "indigo"],
  labs: ["flask", "sky"],
  pending: ["clock", "amber"],
  social: ["users", "emerald"],
  history: ["file", "slate"],
};

const CHECK_HELP: Record<string, string> = {
  citation: "Cites a source sentence",
  exact_entity: "Drug, problem or value appears in the source",
  entailment: "The source sentence supports the statement",
  currency: "Not contradicted by a later record",
  ocr_quality: "The cited scan line was read with good confidence",
};

/** One small check mark per statement; click or hover for the verifier checks. */
function CheckMark({ claim }: { claim: Claim }) {
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLSpanElement>(null);
  const verified = claim.status === "verified";
  const passed = claim.checks.filter((c) => c.passed).length;

  useEffect(() => {
    if (!open) return;
    const close = (e: MouseEvent) => {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    };
    document.addEventListener("mousedown", close);
    return () => document.removeEventListener("mousedown", close);
  }, [open]);

  return (
    <span ref={ref} className="relative inline-block align-middle">
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        aria-expanded={open}
        aria-label={verified ? `Checked: ${passed} of ${claim.checks.length} checks passed` : titleCase(claim.status)}
        title={verified ? "Checked against the source. Click for details." : titleCase(claim.status)}
        className={cx(
          "inline-flex h-5 w-5 items-center justify-center rounded-full",
          verified
            ? "text-emerald-600 hover:bg-emerald-50 dark:text-emerald-400 dark:hover:bg-emerald-950"
            : "text-amber-600 hover:bg-amber-50 dark:hover:bg-amber-950",
        )}
      >
        {verified ? <CheckIcon className="h-4 w-4" /> : <WarnIcon className="h-4 w-4" />}
      </button>
      {open && (
        <span className="absolute right-0 top-full z-30 mt-1 block w-80 max-w-[85vw] rounded-lg border border-slate-200 bg-white p-3 text-left text-sm font-normal not-italic shadow-xl sm:left-0 sm:right-auto dark:border-slate-700 dark:bg-slate-900">
          <span className="mb-1.5 block font-semibold text-slate-800 dark:text-slate-100">
            {verified ? "Checked against the record" : "Not verified"}
          </span>
          {claim.checks.length > 0 ? (
            <ul className="space-y-1 text-xs">
              {claim.checks.map((c, i) => (
                <li key={i} className="flex items-start gap-1.5">
                  {c.passed ? (
                    <CheckIcon className="mt-0.5 shrink-0 text-emerald-600" />
                  ) : (
                    <WarnIcon className="mt-0.5 h-3.5 w-3.5 shrink-0 text-red-600" />
                  )}
                  <span>
                    {CHECK_HELP[c.name] ?? titleCase(c.name)}
                    {c.detail && <span className="block text-slate-500 dark:text-slate-400">{c.detail}</span>}
                  </span>
                </li>
              ))}
            </ul>
          ) : (
            <span className="text-xs text-slate-500">No checks recorded.</span>
          )}
          {(claim.evidence_ids.length > 0 || claim.fact_ids.length > 0) && (
            <span className="mt-2 block border-t border-slate-100 pt-1.5 font-mono text-[11px] text-slate-500 dark:border-slate-800">
              {claim.claim_id}
              {claim.evidence_ids.length > 0 && ` · evidence ${claim.evidence_ids.join(", ")}`}
              {claim.fact_ids.length > 0 && ` · facts ${claim.fact_ids.join(", ")}`}
            </span>
          )}
        </span>
      )}
    </span>
  );
}

export function ClaimRow({ claim, showBadge = true }: { claim: Claim; showBadge?: boolean }) {
  if (claim.kind === "not_documented") {
    return (
      <li className="flex flex-wrap items-center gap-x-2 gap-y-1">
        <WarnIcon className="h-4 w-4 shrink-0 text-red-600 dark:text-red-400" />
        <span className="italic text-red-700 dark:text-red-400">{claim.text}</span>
        {showBadge && <CheckMark claim={claim} />}
      </li>
    );
  }
  if (claim.kind === "abstain") {
    return <li className="italic text-slate-600 dark:text-slate-400">{claim.text}</li>;
  }
  return (
    <li className="leading-relaxed">
      <span>{claim.text}</span> <EvidenceChips ids={claim.evidence_ids} /> {showBadge && <CheckMark claim={claim} />}
    </li>
  );
}

/** Claims grouped into the fixed clinical section order. */
export function ClaimSections({ claims, sections }: { claims: Claim[]; sections?: string[] }) {
  const known = SUMMARY_SECTIONS.map((s) => s.key);
  const extra = Array.from(new Set(claims.map((c) => c.section))).filter((s) => !known.includes(s));
  const order = (sections ?? known).concat(sections ? [] : extra);
  return (
    <div className="grid gap-4">
      {order.map((key) => {
        const items = claims.filter((c) => c.section === key);
        if (items.length === 0) return null;
        const checked = items.filter((c) => c.status === "verified").length;
        return (
          <section
            key={key}
            className="rise-in rounded-2xl border border-slate-200/80 bg-white p-4 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_4px_16px_-6px_rgb(15_23_42/0.08)] sm:p-5 dark:border-slate-800 dark:bg-slate-900"
          >
            <h3 className="mb-3 flex flex-wrap items-center gap-2.5">
              <IconTile
                name={(SECTION_STYLE[key] ?? ["file", "slate"])[0]}
                tone={(SECTION_STYLE[key] ?? ["file", "slate"])[1]}
                size="sm"
              />
              <span className="font-semibold text-slate-800 dark:text-slate-100">{sectionTitle(key)}</span>
              <span
                className={cx(
                  "ml-auto inline-flex items-center gap-1 rounded-full px-2 py-0.5 text-xs font-medium",
                  checked === items.length
                    ? "bg-emerald-50 text-emerald-700 dark:bg-emerald-950/60 dark:text-emerald-300"
                    : "bg-amber-50 text-amber-800 dark:bg-amber-950/60 dark:text-amber-300",
                )}
              >
                <CheckIcon className="h-3 w-3" />
                {checked === items.length ? `${items.length} checked` : `${checked} of ${items.length} checked`}
              </span>
            </h3>
            <ul className="space-y-2.5 text-[15px] [&>li]:border-t [&>li]:border-slate-100 [&>li]:pt-2.5 [&>li:first-child]:border-0 [&>li:first-child]:pt-0 dark:[&>li]:border-slate-800">
              {items.map((c) => (
                <ClaimRow key={c.claim_id} claim={c} />
              ))}
            </ul>
          </section>
        );
      })}
    </div>
  );
}

export function CoverageBar({ coverage, held = 0 }: { coverage: Coverage; held?: number }) {
  const pct = coverage.required > 0 ? Math.round((coverage.covered / coverage.required) * 100) : 100;
  const complete = coverage.covered >= coverage.required;
  return (
    <div
      className={cx(
        "rounded-2xl border px-4 py-3.5 shadow-sm",
        complete
          ? "border-emerald-200 bg-gradient-to-r from-emerald-50 to-white dark:border-emerald-900 dark:from-emerald-950/40 dark:to-slate-900"
          : "border-amber-200 bg-gradient-to-r from-amber-50 to-white dark:border-amber-900 dark:from-amber-950/30 dark:to-slate-900",
      )}
    >
      <div className="flex flex-wrap items-center justify-between gap-2 text-sm">
        <span className="inline-flex items-center gap-1.5 font-semibold">
          {complete && <CheckIcon className="text-emerald-600" />}
          {complete
            ? `All ${coverage.required} must-show items are in this summary`
            : `${coverage.covered} of ${coverage.required} must-show items are in this summary`}
        </span>
        {coverage.omission_rate !== undefined && (
          <span className="text-xs text-slate-500">Omission rate {(coverage.omission_rate * 100).toFixed(1)}%</span>
        )}
      </div>
      <div className="mt-2.5 h-2.5 overflow-hidden rounded-full bg-white ring-1 ring-slate-200 dark:bg-slate-800 dark:ring-slate-700">
        <div
          className={cx("h-full rounded-full bg-gradient-to-r", complete ? "from-emerald-500 to-teal-500" : "from-amber-400 to-amber-500")}
          style={{ width: `${pct}%` }}
        />
      </div>
      {coverage.missing.length > 0 && (
        <div className="mt-2 text-sm text-amber-800 dark:text-amber-300">
          <span className="font-medium">Missing: </span>
          {coverage.missing
            .map((m) => (typeof m === "string" ? m : [m.item, m.type ? `(${m.type})` : ""].filter(Boolean).join(" ")))
            .join("; ")}
          . {held > 0 ? "Check the held-for-review list below and the source documents." : "Check the source documents."}
        </div>
      )}
    </div>
  );
}

export function HeldForReview({ claims, label = "Held for review" }: { claims: Claim[]; label?: string }) {
  if (claims.length === 0) return null;
  return (
    <details className="group rounded-2xl border border-amber-300 bg-amber-50/60 dark:border-amber-900 dark:bg-amber-950/20">
      <summary className="flex cursor-pointer list-none flex-wrap items-center gap-2 px-4 py-2.5 text-sm font-medium text-amber-900 dark:text-amber-200">
        <WarnIcon />
        {label} ({claims.length})
        <span className="font-normal text-amber-800/80 dark:text-amber-300/80">
          failed a check, so not shown as fact
        </span>
        <span className="ml-auto text-xs group-open:hidden">Show</span>
        <span className="ml-auto hidden text-xs group-open:inline">Hide</span>
      </summary>
      <ul className="space-y-3 border-t border-amber-200 px-4 py-3 dark:border-amber-900">
        {claims.map((c) => (
          <li key={c.claim_id} className="text-sm">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={c.status === "rejected" ? "red" : "amber"}>{c.status === "rejected" ? "Rejected" : "Needs review"}</Badge>
              <span className="text-xs text-slate-500">{sectionTitle(c.section)}</span>
            </div>
            <p className="mt-1 text-slate-700 dark:text-slate-300">{c.text}</p>
            <div className="mt-1">
              <EvidenceChips ids={c.evidence_ids} />
            </div>
            <div className="mt-1">
              <CheckList checks={c.checks} onlyFailed />
            </div>
          </li>
        ))}
      </ul>
    </details>
  );
}
