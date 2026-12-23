"use client";

import { useRef, useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { titleCase } from "@/lib/format";
import type { AskResponse } from "@/lib/types";
import { ClaimRow, HeldForReview } from "../Claims";
import { Icon, IconTile } from "../icons";
import { Badge, Card, Spinner, btn } from "../ui";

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
        <div className="rounded-xl border border-slate-200 bg-slate-50 px-3.5 py-2.5 dark:border-slate-700 dark:bg-slate-800/60">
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
    <div className="space-y-5">
      <div className="rounded-3xl border border-slate-200/80 bg-white p-4 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_8px_24px_-10px_rgb(15_23_42/0.12)] sm:p-5 dark:border-slate-800 dark:bg-slate-900">
        <div className="flex items-center gap-3">
          <IconTile name="sparkles" tone="teal" />
          <div className="min-w-0">
            <h2 className="font-semibold">Ask about this patient</h2>
            <p className="text-sm text-slate-500 dark:text-slate-400">
              Answers come only from this patient&apos;s records, each linked to its source. No match means
              &ldquo;not documented&rdquo;, never a guess.
            </p>
          </div>
        </div>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            ask(question);
          }}
          className="mt-4 flex items-center gap-2 rounded-2xl border border-slate-300 bg-slate-50 p-1.5 pl-4 transition focus-within:border-teal-500 focus-within:bg-white focus-within:ring-4 focus-within:ring-teal-500/15 dark:border-slate-700 dark:bg-slate-950 dark:focus-within:bg-slate-900"
        >
          <Icon name="search" className="h-5 w-5 shrink-0 text-slate-400" />
          <input
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            maxLength={500}
            placeholder="e.g. Is the patient allergic to penicillin?"
            aria-label="Clinical question"
            className="min-w-0 flex-1 bg-transparent py-2 text-base outline-none placeholder:text-slate-400"
          />
          <button type="submit" disabled={busy || !question.trim()} className={btn.primary}>
            <Icon name="send" className="h-4 w-4" />
            Ask
          </button>
        </form>
        <div className="mt-3">
          <p className="mb-1.5 text-xs font-medium uppercase tracking-wider text-slate-400">Try asking</p>
          <div className="flex flex-wrap gap-1.5">
            {SUGGESTED.map((q) => (
              <button
                key={q}
                onClick={() => ask(q)}
                disabled={busy}
                className="rounded-full border border-slate-200 bg-white px-3 py-1 text-[13px] text-slate-700 transition hover:-translate-y-px hover:border-teal-400 hover:bg-teal-50 hover:text-teal-800 disabled:opacity-50 dark:border-slate-700 dark:bg-slate-900 dark:text-slate-300 dark:hover:bg-teal-950"
              >
                {q}
              </button>
            ))}
          </div>
        </div>
      </div>

      {turns.length === 0 && (
        <div className="flex flex-col items-center gap-2 rounded-3xl border border-dashed border-slate-300 py-10 text-center text-slate-500 dark:border-slate-700">
          <Icon name="chat" className="h-8 w-8 text-slate-300 dark:text-slate-600" />
          <p>No questions yet. Pick an example above or type your own.</p>
        </div>
      )}
      <div className="space-y-6">
        {turns.map((t) => (
          <div key={t.id} className="rise-in space-y-2.5">
            <div className="flex justify-end">
              <div className="max-w-[85%] rounded-2xl rounded-br-md bg-gradient-to-br from-teal-600 to-teal-700 px-4 py-2.5 text-white shadow-sm shadow-teal-900/20">
                {t.question}
              </div>
            </div>
            <div className="flex items-start gap-2.5">
              <span className="mt-1 flex h-8 w-8 shrink-0 items-center justify-center rounded-full bg-gradient-to-br from-slate-800 to-teal-800 text-white shadow-sm">
                <Icon name="sparkles" className="h-4 w-4" />
              </span>
              <Card className="min-w-0 flex-1 rounded-tl-md p-4">
                {t.result && (
                  <div className="mb-1 flex flex-wrap gap-1">
                    <Badge tone="sky" title="Detected question type">
                      {titleCase(t.result.intent)}
                    </Badge>
                    <Badge title="How the answer was produced">{modeLabel(t.result.mode)}</Badge>
                  </div>
                )}
                {t.loading && <Spinner label="Searching the record and verifying the answer..." />}
                {t.error && <p className="text-sm text-red-700 dark:text-red-400">{t.error}</p>}
                {t.result && <Answer r={t.result} />}
              </Card>
            </div>
          </div>
        ))}
      </div>
    </div>
  );
}
