"use client";

import { useRef, useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { AskResponse } from "@/lib/types";
import { ClaimRow, HeldForReview } from "../Claims";
import { Badge, Card, Spinner } from "../ui";

const SUGGESTED = [
  "What medications is the patient on?",
  "Any drug allergies?",
  "Is the patient allergic to Augmentin?",
  "Latest HbA1c?",
  "Which tests are pending?",
  "When was metformin changed?",
  "Does the patient have asthma?",
  "What is the blood group?",
];

type Turn = { id: number; question: string; loading: boolean; result?: AskResponse; error?: string };

function modeLabel(mode: string): string {
  if (mode === "router") return "structured lookup";
  if (mode.startsWith("rag")) return `retrieval + LLM (${mode.replace(/^rag:?/, "") || "model"})`;
  return mode;
}

function Answer({ r }: { r: AskResponse }) {
  return (
    <div className="mt-2 space-y-2">
      {r.abstained ? (
        <div className="rounded-md border border-slate-300 bg-slate-50 px-3 py-2 dark:border-slate-700 dark:bg-slate-800/60">
          <p className="font-medium text-slate-800 dark:text-slate-100">Not documented in the available records.</p>
          <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
            CliniTrace found no verified fact that answers this question, so it does not guess. Check the source
            documents or ask the care team.
          </p>
        </div>
      ) : (
        <ul className="space-y-2 text-base">
          {r.claims.map((c) => (
            <ClaimRow key={c.claim_id} claim={c} />
          ))}
        </ul>
      )}
      <HeldForReview claims={r.held_for_review ?? []} label="Answer statements held for review" />
    </div>
  );
}

export function QATab({ patientId }: { patientId: string }) {
  const [question, setQuestion] = useState("");
  const [turns, setTurns] = useState<Turn[]>([]);
  const nextId = useRef(1);
  const busy = turns.some((t) => t.loading);

  const ask = (q: string) => {
    const text = q.trim();
    if (!text || busy) return;
    const id = nextId.current++;
    setTurns((ts) => [{ id, question: text, loading: true }, ...ts]);
    setQuestion("");
    api
      .ask(patientId, text)
      .then((result) => setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, loading: false, result } : t))))
      .catch((e) =>
        setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, loading: false, error: friendlyError(e) } : t))),
      );
  };

  return (
    <div className="space-y-4">
      <form
        onSubmit={(e) => {
          e.preventDefault();
          ask(question);
        }}
        className="flex flex-col gap-2 sm:flex-row"
      >
        <input
          value={question}
          onChange={(e) => setQuestion(e.target.value)}
          maxLength={500}
          placeholder="Ask a question about this patient's records"
          aria-label="Clinical question"
          className="min-w-0 flex-1 rounded-md border border-slate-300 bg-white px-3 py-2.5 text-base dark:border-slate-700 dark:bg-slate-900"
        />
        <button
          type="submit"
          disabled={busy || !question.trim()}
          className="rounded-md bg-teal-700 px-4 py-2 text-sm font-medium text-white hover:bg-teal-800 disabled:opacity-50 dark:bg-teal-600"
        >
          Ask
        </button>
      </form>
      <div className="flex flex-wrap gap-1.5">
        {SUGGESTED.map((q) => (
          <button
            key={q}
            onClick={() => ask(q)}
            disabled={busy}
            className="rounded-full border border-slate-300 bg-white px-2.5 py-1 text-xs text-slate-700 hover:border-teal-500 hover:text-teal-800 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300"
          >
            {q}
          </button>
        ))}
      </div>
      <p className="text-sm text-slate-500 dark:text-slate-400">
        Answers come only from this patient&apos;s records, each with a link to its source. If the records do not
        answer the question, CliniTrace says so instead of guessing.
      </p>

      {turns.length === 0 && (
        <p className="text-slate-500">No questions yet. Try one of the examples above.</p>
      )}
      <div className="space-y-3">
        {turns.map((t) => (
          <Card key={t.id} className="p-4">
            <div className="flex flex-wrap items-center gap-2">
              <span className="font-medium">{t.question}</span>
              {t.result && (
                <span className="ml-auto flex flex-wrap gap-1">
                  <Badge tone="sky" title="Detected question type">
                    {titleCase(t.result.intent)}
                  </Badge>
                  <Badge title="How the answer was produced">{modeLabel(t.result.mode)}</Badge>
                </span>
              )}
            </div>
            {t.loading && <Spinner className="mt-2" label="Searching the record and verifying the answer..." />}
            {t.error && <p className="mt-2 text-sm text-red-700 dark:text-red-400">{t.error}</p>}
            {t.result && <Answer r={t.result} />}
          </Card>
        ))}
      </div>
    </div>
  );
}
