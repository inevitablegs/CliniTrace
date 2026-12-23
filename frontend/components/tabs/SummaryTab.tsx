"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { ApiError, api, friendlyError } from "@/lib/api";
import { formatTimestamp } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { SummaryMode, SummaryResponse, SummaryView } from "@/lib/types";
import { ClaimSections, CoverageBar, HeldForReview } from "../Claims";
import { ErrorBox, Notice, SegmentedControl, Skeleton, Spinner } from "../ui";

type Entry = { data?: SummaryResponse; error?: string; status?: number; loading: boolean };

const VIEWS: { value: SummaryView; label: string }[] = [
  { value: "30s", label: "30-sec" },
  { value: "2min", label: "2-min" },
  { value: "full", label: "Full" },
];

export function SummaryTab({ patientId }: { patientId: string }) {
  const { can, health } = useSession();
  const llmAllowed = can("summary:llm");
  const [view, setView] = useState<SummaryView>("2min");
  const [mode, setMode] = useState<SummaryMode>("template");
  const [cache, setCache] = useState<Record<string, Entry>>({});
  const inflight = useRef(new Set<string>());

  const load = useCallback(
    (v: SummaryView, m: SummaryMode, refresh = false) => {
      const key = `${m}:${v}`;
      if (inflight.current.has(key)) return;
      inflight.current.add(key);
      setCache((c) => ({ ...c, [key]: { ...c[key], loading: true, error: undefined } }));
      api
        .summary(patientId, v, m, refresh)
        .then((data) => setCache((c) => ({ ...c, [key]: { data, loading: false } })))
        .catch((e) =>
          setCache((c) => ({
            ...c,
            [key]: { loading: false, error: friendlyError(e), status: e instanceof ApiError ? e.status : undefined },
          })),
        )
        .finally(() => inflight.current.delete(key));
    },
    [patientId],
  );

  const key = `${mode}:${view}`;
  const entry = cache[key];

  useEffect(() => {
    if (!entry) load(view, mode);
  }, [entry, load, view, mode]);

  const data = entry?.data;
  const llmFailed = mode === "llm" && entry?.error;

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3 rounded-2xl border border-slate-200/80 bg-white/80 p-2.5 shadow-sm backdrop-blur dark:border-slate-800 dark:bg-slate-900/80">
        <SegmentedControl label="Summary length" options={VIEWS} value={view} onChange={setView} />
        <SegmentedControl
          label="Summary mode"
          value={mode}
          onChange={setMode}
          options={[
            { value: "template", label: "Template", title: "Deterministic sentences built only from verified facts" },
            {
              value: "llm",
              label: "LLM",
              disabled: !llmAllowed,
              title: llmAllowed
                ? `Language-model wording (${health?.llm ?? "model"}), every sentence re-verified against the facts`
                : "Your role does not have the summary:llm permission",
            },
          ]}
        />
        {mode === "llm" && data && (
          <button
            onClick={() => load(view, mode, true)}
            disabled={entry?.loading}
            className="rounded-full border border-slate-300 px-3 py-1 text-xs font-medium hover:bg-slate-100 disabled:opacity-50 dark:border-slate-700 dark:hover:bg-slate-800"
          >
            Regenerate
          </button>
        )}
        {data && (
          <span className="ml-auto pr-1 text-xs text-slate-500 dark:text-slate-400">
            {data.model === "template" ? "Template" : data.model} {data.generated_at && `· generated ${formatTimestamp(data.generated_at)}`}
          </span>
        )}
      </div>

      {!llmAllowed && (
        <p className="text-xs text-slate-500 dark:text-slate-400">
          LLM summaries are limited to doctors in this prototype. Template summaries use only verified facts.
        </p>
      )}

      {entry?.loading && mode === "template" && <Skeleton lines={7} />}
      {entry?.loading && mode === "llm" && (
        <Spinner
          label={
            mode === "llm"
              ? "Generating the LLM summary and verifying each sentence (can take up to 30 seconds)..."
              : "Loading summary..."
          }
        />
      )}

      {llmFailed && (
        <Notice tone="warn">
          <p className="font-medium">The LLM summary is not available right now.</p>
          <p className="mt-1">{entry.error}</p>
          <button onClick={() => setMode("template")} className="mt-2 font-medium underline underline-offset-2">
            Show the template summary instead
          </button>
          <button onClick={() => load(view, mode, true)} className="ml-4 font-medium underline underline-offset-2">
            Try again
          </button>
        </Notice>
      )}
      {entry?.error && mode === "template" && <ErrorBox message={entry.error} onRetry={() => load(view, mode)} />}

      {data && !entry?.loading && (
        <>
          {data.coverage && <CoverageBar coverage={data.coverage} held={data.rejected.length} />}
          {data.claims.length === 0 ? (
            <p className="text-sm text-slate-500">No verified statements for this view.</p>
          ) : (
            <ClaimSections claims={data.claims} />
          )}
          <HeldForReview claims={data.rejected} />
          {view === "30s" && (
            <p className="text-xs text-slate-500 dark:text-slate-400">
              The 30-second view is a deliberate short list, so coverage is not scored. Use 2-min or Full for the
              coverage check.
            </p>
          )}
        </>
      )}
    </div>
  );
}
