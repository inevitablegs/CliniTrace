"use client";

import { useEffect, useState } from "react";
import { Card, ErrorBox, Spinner, cx } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";
import { ApiError, api, friendlyError } from "@/lib/api";
import { formatTimestamp, titleCase } from "@/lib/format";
import { useSession } from "@/lib/session";

type Json = unknown;
type Obj = Record<string, Json>;

const isObj = (v: Json): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

function get(o: Json, path: string): Json {
  let cur: Json = o;
  for (const k of path.split(".")) {
    if (!isObj(cur)) return undefined;
    cur = cur[k];
  }
  return cur;
}

const RATE_KEY = /(rate|recall|precision|f1|accuracy|coverage|share|fraction)/i;
const CI_KEY = /ci(95)?$/i;

function num(v: number, rateLike: boolean): string {
  if (rateLike && v >= 0 && v <= 1) return `${(v * 100).toFixed(1)}%`;
  if (Number.isInteger(v)) return String(v);
  return v.toFixed(3);
}

/** [lo, hi] or {lo, hi} / {low, high} / {lower, upper} -> [lo, hi] */
function ciPair(v: Json): [number, number] | null {
  if (Array.isArray(v) && v.length === 2 && typeof v[0] === "number" && typeof v[1] === "number") return [v[0], v[1]];
  if (isObj(v)) {
    const lo = v.lo ?? v.low ?? v.lower;
    const hi = v.hi ?? v.high ?? v.upper;
    if (typeof lo === "number" && typeof hi === "number") return [lo, hi];
  }
  return null;
}

function ciText(v: Json): string | null {
  const p = ciPair(v);
  if (!p) return null;
  const rate = p[0] >= 0 && p[1] <= 1;
  return `95% CI ${num(p[0], rate)} to ${num(p[1], rate)}`;
}

/** {k, n, rate, ci95} metric objects produced by the evaluation harness */
type RateObj = { rate: number; k?: number; n?: number; ci95?: Json };
const isRateObj = (v: Json): v is RateObj & Obj => isObj(v) && typeof v.rate === "number";

function rateText(v: RateObj): string {
  const parts = [num(v.rate, true)];
  if (typeof v.k === "number" && typeof v.n === "number") parts.push(`(${v.k}/${v.n})`);
  const ci = ciText(v.ci95);
  if (ci) parts.push(`, ${ci}`);
  return parts.join(" ").replace(" ,", ",");
}

function valueText(key: string, v: Json): string {
  if (v === null || v === undefined) return "not available";
  if (typeof v === "number") return num(v, RATE_KEY.test(key));
  if (typeof v === "boolean") return v ? "yes" : "no";
  if (typeof v === "string") return v;
  if (isRateObj(v)) return rateText(v);
  if (CI_KEY.test(key)) return ciText(v) ?? JSON.stringify(v);
  return JSON.stringify(v);
}

type Metric = { value: number; ci: string | null; k?: number; n?: number };

/** A headline number from either a bare number (with a sibling *_ci95) or a {k, n, rate, ci95} object. */
function metricAt(report: Json, paths: string[], ciPaths: string[] = []): Metric | null {
  for (const p of paths) {
    const v = get(report, p);
    if (typeof v === "number") {
      const ci = ciPaths.map((c) => ciText(get(report, c))).find(Boolean) ?? null;
      return { value: v, ci };
    }
    if (isRateObj(v)) return { value: v.rate, ci: ciText(v.ci95), k: v.k, n: v.n };
  }
  return null;
}

type Kpi = {
  label: string;
  paths: string[];
  ci?: string[];
  lowerIsBetter?: boolean;
  note: string;
  /** plain-English meaning using the counts, e.g. "0 of 616 statements ..." */
  explain?: (k: number, n: number) => string;
};

const KPIS: Kpi[] = [
  {
    label: "Hallucination rate (template)",
    paths: ["summaries.template.hallucination_rate"],
    ci: ["summaries.template.hallucination_ci95"],
    lowerIsBetter: true,
    note: "Shown statements not supported by the source",
    explain: (k, n) => `Of ${n} statements shown in summaries, ${k} said something the records do not support.`,
  },
  {
    label: "Hallucination rate (LLM)",
    paths: ["summaries.llm.hallucination_rate"],
    ci: ["summaries.llm.hallucination_ci95"],
    lowerIsBetter: true,
    note: "LLM wording, after the claim verifier",
    explain: (k, n) => `Of ${n} LLM-written statements shown, ${k} were not supported by the records.`,
  },
  {
    label: "Omission rate",
    paths: ["summaries.template.omission_rate"],
    ci: ["summaries.template.omission_ci95"],
    lowerIsBetter: true,
    note: "Must-show items missing from the summary",
    explain: (k, n) => `${k} of ${n} must-show items (allergies, current medicines, active problems, pending tests) were left out.`,
  },
  {
    label: "Verifier detection rate",
    paths: ["verifier.injection._all.detection_rate", "verifier.injection.detection_rate"],
    ci: ["verifier.injection.ci95"],
    note: "Injected false statements caught",
    explain: (k, n) => `We planted ${n} false statements (wrong dose, wrong drug, flipped negation...). The checker caught ${k}.`,
  },
  {
    label: "False-reject rate",
    paths: ["verifier.false_reject_rate"],
    ci: ["verifier.false_reject_ci95"],
    lowerIsBetter: true,
    note: "True statements wrongly held back",
    explain: (k, n) => `${k} of ${n} true statements were held back for review by mistake. Safe, but it costs clinician time.`,
  },
  {
    label: "Extraction F1",
    paths: ["extraction.overall.f1"],
    ci: ["extraction.overall.f1_ci95"],
    note: "How completely and correctly medicines, problems, allergies, labs and visits were pulled from the notes (100% means nothing missed and nothing wrong).",
  },
  {
    label: "Alert recall",
    paths: ["alerts.recall"],
    ci: ["alerts.ci95"],
    note: "Planted safety issues detected",
    explain: (k, n) => `${k} of ${n} planted safety problems (allergy conflicts, missing allergy status, high potassium...) raised an alert.`,
  },
  {
    label: "Q&A accuracy",
    paths: ["qa._all", "qa.accuracy"],
    ci: ["qa.ci95"],
    note: "Correct answers and abstentions",
    explain: (k, n) => `${k} of ${n} test questions were answered correctly, including saying "not documented" when the answer was not in the records.`,
  },
];

function KpiTile({ kpi, m }: { kpi: Kpi; m: Metric }) {
  return (
    <Card className="p-4">
      <div className="text-xs font-medium uppercase tracking-wide text-slate-500 dark:text-slate-400">{kpi.label}</div>
      <div className="mt-1 text-3xl font-semibold tabular-nums">{num(m.value, true)}</div>
      <p className="mt-1.5 text-sm text-slate-700 dark:text-slate-300">
        {kpi.explain && m.k !== undefined && m.n !== undefined ? kpi.explain(m.k, m.n) : kpi.note}
      </p>
      <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
        {kpi.lowerIsBetter ? "Lower is better" : "Higher is better"}
        {m.ci && ` · ${m.ci}`}
      </div>
    </Card>
  );
}

const isCell = (v: Json) =>
  v === null || ["number", "string", "boolean"].includes(typeof v) || ciPair(v) !== null || isRateObj(v);

/** Rows of a metric table: child objects whose values are all scalars or metric objects. */
function tableRows(v: Json): { rows: [string, Obj][]; rest: [string, Json][]; cols: string[] } | null {
  if (!isObj(v) || isRateObj(v)) return null;
  const rows: [string, Obj][] = [];
  const rest: [string, Json][] = [];
  for (const [k, x] of Object.entries(v)) {
    if (isObj(x) && !isRateObj(x) && Object.values(x).every(isCell)) rows.push([k, x]);
    else if (isRateObj(x)) rows.push([k, { value: x } as Obj]);
    else rest.push([k, x]);
  }
  if (rows.length < 2) return null;
  const cols: string[] = [];
  for (const [, x] of rows) for (const k of Object.keys(x)) if (!cols.includes(k)) cols.push(k);
  if (cols.length === 0 || cols.length > 12) return null;
  return { rows, rest, cols };
}

function asTable(v: Json) {
  const t = tableRows(v);
  return t && t.rest.length === 0 ? t : null;
}

function MetricTable({ table, firstCol }: { table: { rows: [string, Obj][]; cols: string[] }; firstCol: string }) {
  return (
    <div className="overflow-x-auto">
      <table className="w-full min-w-[28rem] text-left text-sm">
        <thead className="text-xs uppercase tracking-wide text-slate-500">
          <tr>
            <th className="py-1.5 pr-3 font-medium">{firstCol}</th>
            {table.cols.map((c) => (
              <th key={c} className="py-1.5 pr-3 text-right font-medium">
                {titleCase(c)}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
          {table.rows.map(([name, row]) => (
            <tr key={name}>
              <td className="py-1.5 pr-3 font-medium">{name === "_all" ? "All" : titleCase(name)}</td>
              {table.cols.map((c) => (
                <td key={c} className="py-1.5 pr-3 text-right tabular-nums">
                  {row[c] === undefined ? "-" : valueText(c, row[c])}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function JsonView({ value, depth = 0, name = "" }: { value: Json; depth?: number; name?: string }) {
  if (!isObj(value) && !Array.isArray(value)) {
    return <span className="tabular-nums">{valueText(name, value)}</span>;
  }
  if (CI_KEY.test(name) && ciText(value)) return <span>{ciText(value)}</span>;
  if (isRateObj(value)) return <span className="tabular-nums">{rateText(value)}</span>;
  if (Array.isArray(value)) {
    if (value.length === 0) return <span className="text-slate-500">none</span>;
    if (value.every((x) => !isObj(x) && !Array.isArray(x))) {
      return <span>{value.map((x) => valueText(name, x)).join(", ")}</span>;
    }
    return (
      <ol className="list-decimal space-y-1 pl-5">
        {value.slice(0, 50).map((x, i) => (
          <li key={i}>
            <JsonView value={x} depth={depth + 1} />
          </li>
        ))}
        {value.length > 50 && <li className="list-none text-slate-500">... {value.length - 50} more</li>}
      </ol>
    );
  }
  const table = tableRows(value);
  if (depth > 6) return <code className="text-xs">{JSON.stringify(value)}</code>;
  const entries = table ? table.rest : Object.entries(value);
  return (
    <div className="space-y-2">
      {table && <MetricTable table={table} firstCol={titleCase(name) || "Item"} />}
      {entries.length > 0 && <Fields entries={entries} depth={depth} />}
    </div>
  );
}

function Fields({ entries, depth }: { entries: [string, Json][]; depth: number }) {
  return (
    <dl className="grid grid-cols-1 gap-x-4 gap-y-1 sm:grid-cols-[minmax(10rem,auto)_1fr]">
      {entries.map(([k, v]) => {
        const nested =
          (isObj(v) || Array.isArray(v)) &&
          !isRateObj(v) &&
          !(CI_KEY.test(k) && ciText(v)) &&
          !(Array.isArray(v) && v.every((x) => !isObj(x) && !Array.isArray(x)));
        return nested ? (
          <div key={k} className="sm:col-span-2">
            <dt className="mt-2 text-xs font-semibold uppercase tracking-wide text-slate-500">{titleCase(k)}</dt>
            <dd className="mt-1 border-l-2 border-slate-200 pl-3 dark:border-slate-800">
              <JsonView value={v} depth={depth + 1} name={k} />
            </dd>
          </div>
        ) : (
          <div key={k} className="contents">
            <dt className="text-sm text-slate-600 dark:text-slate-400">{titleCase(k)}</dt>
            <dd className="text-sm font-medium">
              <JsonView value={v} depth={depth + 1} name={k} />
            </dd>
          </div>
        );
      })}
    </dl>
  );
}

function TextList({ title, items }: { title: string; items: Json }) {
  if (!Array.isArray(items) || items.length === 0) return null;
  return (
    <Card className="p-4">
      <h2 className="font-semibold">{title}</h2>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm">
        {items.map((x, i) => (
          <li key={i}>{typeof x === "string" ? x : <JsonView value={x} />}</li>
        ))}
      </ul>
    </Card>
  );
}

function EvalReport() {
  const { health } = useSession();
  const [report, setReport] = useState<Obj | null>(null);
  const [error, setError] = useState<{ msg: string; status?: number } | null>(null);

  const load = () => {
    setError(null);
    setReport(null);
    api
      .evalReport()
      .then((r) => setReport(isObj(r) ? r : {}))
      .catch((e) => setError({ msg: friendlyError(e), status: e instanceof ApiError ? e.status : undefined }));
  };
  useEffect(load, []);

  if (error?.status === 404) {
    return (
      <Card className="p-6 text-center">
        <h2 className="text-lg font-semibold">No evaluation run yet</h2>
        <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
          Run the evaluation on the backend, then reload this page:
        </p>
        <code className="mt-2 inline-block rounded bg-slate-100 px-2 py-1 text-xs dark:bg-slate-800">
          .venv\Scripts\python -m clinitrace.eval.run
        </code>
        <div>
          <button onClick={load} className="mt-3 text-sm font-medium text-teal-700 underline dark:text-teal-400">
            Reload
          </button>
        </div>
      </Card>
    );
  }
  if (error) return <ErrorBox message={error.msg} onRetry={load} />;
  if (!report) return <Spinner label="Loading evaluation report..." />;

  const tiles = KPIS.map((k) => ({ k, m: metricAt(report, k.paths, k.ci) })).filter(
    (t): t is { k: Kpi; m: Metric } => t.m !== null,
  );
  const byType = asTable(get(report, "extraction.by_type"));
  const skip = new Set(["generated_at", "assumptions", "limitations"]);
  const scalars = Object.entries(report).filter(([k, v]) => !skip.has(k) && !isObj(v) && !Array.isArray(v));
  const sections = Object.entries(report).filter(([k, v]) => !skip.has(k) && (isObj(v) || Array.isArray(v)));
  const ds = get(report, "dataset");

  return (
    <div className="space-y-6">
      <div className="text-sm text-slate-600 dark:text-slate-400">
        {typeof report.generated_at === "string" && <>Generated {formatTimestamp(report.generated_at)}. </>}
        Measured on the synthetic test set with planted errors; 95% confidence intervals shown where computed.
        {health && (
          <>
            {" "}
            Current backend: LLM {health.llm ?? "off"}, entailment model {health.nli ? "on" : "off"}.
          </>
        )}
      </div>

      {tiles.length > 0 ? (
        <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-4">
          {tiles.map(({ k, m }) => (
            <KpiTile key={k.label} kpi={k} m={m} />
          ))}
        </div>
      ) : (
        <p className="text-sm text-slate-500">The report has none of the headline metrics. Details below.</p>
      )}

      {(isObj(ds) || scalars.length > 0) && (
        <Card className="p-4">
          <h2 className="font-semibold">Test set and models</h2>
          <div className="mt-2">
            <Fields
              entries={[...(isObj(ds) ? Object.entries(ds).filter(([k]) => k !== "path") : []), ...scalars]}
              depth={1}
            />
          </div>
        </Card>
      )}

      {byType && (
        <Card className="p-4">
          <h2 className="font-semibold">Extraction by fact type</h2>
          <div className="mt-2">
            <MetricTable table={byType} firstCol="Type" />
          </div>
        </Card>
      )}

      <div className="grid gap-4 lg:grid-cols-2">
        <TextList title="Assumptions" items={report.assumptions} />
        <TextList title="Limitations" items={report.limitations} />
      </div>

      <div>
        <h2 className="mb-2 text-lg font-semibold">All metrics</h2>
        <div className="space-y-3">
          {sections.map(([k, v]) => (
            <details key={k} className="rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900" open={sections.length <= 3}>
              <summary className="cursor-pointer px-4 py-2 font-medium">{titleCase(k)}</summary>
              <div className="border-t border-slate-100 px-4 py-3 dark:border-slate-800">
                <JsonView value={v} name={k} />
              </div>
            </details>
          ))}
        </div>
      </div>
    </div>
  );
}

export default function EvalPage() {
  return (
    <RequireUser permission="eval:read">
      <div className="mx-auto max-w-6xl px-4 py-6">
        <h1 className="mb-1 text-2xl font-semibold">Evaluation</h1>
        <p className="mb-5 text-sm text-slate-600 dark:text-slate-400">
          How often CliniTrace states something the record does not support, leaves out what matters, and catches
          its own errors.
        </p>
        <EvalReport />
      </div>
    </RequireUser>
  );
}
