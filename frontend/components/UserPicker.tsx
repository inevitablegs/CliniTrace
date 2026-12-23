"use client";

import { useEffect, useState } from "react";
import { api, friendlyError } from "@/lib/api";
import { useSession } from "@/lib/session";
import type { DemoUser } from "@/lib/types";
import { Card, ErrorBox, Spinner } from "./ui";

const ROLE_NOTES: Record<string, string> = {
  doctor: "Summaries (template and LLM), Ask, add patients and records, evaluation.",
  nurse: "Summaries, handover, Ask, add patients and records.",
  admin: "Quality review: evaluation and audit log. Read-only: no uploads, no Ask.",
};

export function UserPicker() {
  const { signIn } = useSession();
  const [users, setUsers] = useState<DemoUser[] | null>(null);
  const [error, setError] = useState<string | null>(null);

  const load = () => {
    setError(null);
    api
      .users()
      .then(setUsers)
      .catch((e) => setError(friendlyError(e)));
  };
  useEffect(load, []);

  return (
    <div className="mx-auto max-w-xl px-4 py-10">
      <h1 className="text-2xl font-semibold text-slate-900 dark:text-white">Choose a demo user</h1>
      <p className="mt-2 text-sm text-slate-600 dark:text-slate-400">
        Prototype sign-in. Each role sees only what it is permitted to, and every view is written to a tamper-evident
        audit log.
      </p>
      <div className="mt-6 space-y-3">
        {error && <ErrorBox message={error} onRetry={load} />}
        {!users && !error && <Spinner />}
        {users?.map((u) => (
          <button key={u.user} onClick={() => signIn(u.user)} className="block w-full text-left">
            <Card className="px-4 py-3 transition hover:border-teal-500 hover:shadow dark:hover:border-teal-500">
              <div className="flex items-center justify-between gap-2">
                <span className="font-medium text-slate-900 dark:text-white">{u.name}</span>
                <span className="rounded bg-slate-100 px-1.5 py-0.5 text-xs uppercase tracking-wide text-slate-600 dark:bg-slate-800 dark:text-slate-300">
                  {u.role}
                </span>
              </div>
              <div className="mt-1 text-xs text-slate-500 dark:text-slate-400">
                <span className="font-mono">{u.user}</span>
                {ROLE_NOTES[u.role] && <span> &middot; {ROLE_NOTES[u.role]}</span>}
              </div>
            </Card>
          </button>
        ))}
      </div>
    </div>
  );
}

/** Renders children only once a demo user is chosen and their permissions are loaded. */
export function RequireUser({ children, permission }: { children: React.ReactNode; permission?: string }) {
  const { ready, user, me, meError, can } = useSession();
  if (!ready) return <div className="p-6"><Spinner /></div>;
  if (!user) return <UserPicker />;
  if (meError) return <div className="mx-auto max-w-xl p-6"><ErrorBox message={meError} /></div>;
  if (!me) return <div className="p-6"><Spinner label="Loading your permissions..." /></div>;
  if (permission && !can(permission)) {
    return (
      <div className="mx-auto max-w-xl p-6">
        <ErrorBox message={`Your role (${me.role}) does not have access to this page. It needs the "${permission}" permission.`} />
      </div>
    );
  }
  return <>{children}</>;
}
