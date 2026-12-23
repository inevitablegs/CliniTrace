"use client";

import { useEffect, useState } from "react";
import { Badge, ErrorBox, Spinner } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";
import { api, friendlyError } from "@/lib/api";
import { formatTimestamp, titleCase } from "@/lib/format";
import type { AuditEntry, AuditResponse, PatientListItem } from "@/lib/types";

function shortDetail(d: AuditEntry["detail"]): string {
  if (!d || typeof d !== "object") return "";
  const parts: string[] = [];
  for (const [k, v] of Object.entries(d)) {
    if (v === null || v === undefined || v === "") continue;
    if (Array.isArray(v)) parts.push(`${k.replace(/_/g, " ")}: ${v.length} item${v.length === 1 ? "" : "s"}`);
    else if (typeof v === "object") continue;
    else parts.push(`${k.replace(/_/g, " ")}: ${String(v)}`);
  }
  const s = parts.join(" · ");
  return s.length > 140 ? `${s.slice(0, 137)}...` : s;
}

function AuditLog() {
  const [patients, setPatients] = useState<PatientListItem[]>([]);
  const [pid, setPid] = useState("");
  const [data, setData] = useState<AuditResponse | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    api.patients().then(setPatients).catch(() => undefined);
  }, []);

  const load = (p = pid) => {
    setError(null);
    setLoading(true);
    api
      .audit(p || undefined)
      .then(setData)
      .catch((e) => setError(friendlyError(e)))
      .finally(() => setLoading(false));
  };
  useEffect(() => load(pid), [pid]); // eslint-disable-line react-hooks/exhaustive-deps

  return (
    <div className="space-y-4">
      <div className="flex flex-wrap items-center gap-3">
        {data &&
          (data.chain.valid ? (
            <span className="inline-flex items-center gap-2 rounded-md bg-emerald-100 px-3 py-1.5 text-sm font-medium text-emerald-900 dark:bg-emerald-950 dark:text-emerald-200">
              Hash chain intact: {data.chain.entries} entries
            </span>
          ) : (
            <span className="inline-flex items-center gap-2 rounded-md bg-red-600 px-3 py-1.5 text-sm font-semibold text-white">
              Hash chain BROKEN
              {data.chain.broken_at_seq != null && ` at entry ${data.chain.broken_at_seq}`}: the log was altered
            </span>
          ))}
        <label className="ml-auto flex items-center gap-2 text-sm">
          Patient
          <select
            value={pid}
            onChange={(e) => setPid(e.target.value)}
            className="rounded-md border border-slate-300 bg-white px-2 py-1 text-sm dark:border-slate-700 dark:bg-slate-900"
          >
            <option value="">All</option>
            {patients.map((p) => (
              <option key={p.patient_id} value={p.patient_id}>
                {p.patient_id} {p.name}
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={() => load()}
          className="rounded border border-slate-300 px-2 py-1 text-xs font-medium hover:bg-slate-100 dark:border-slate-700 dark:hover:bg-slate-800"
        >
          Refresh
        </button>
      </div>
      <p className="text-xs text-slate-500 dark:text-slate-400">
        Each entry stores the hash of the previous one, so editing or deleting any past entry breaks the chain. Most
        recent first.
      </p>
      {error && <ErrorBox message={error} onRetry={() => load()} />}
      {loading && !data && <Spinner label="Loading audit log..." />}
      {data && (
        <div className="overflow-x-auto rounded-lg border border-slate-200 bg-white dark:border-slate-800 dark:bg-slate-900">
          <table className="w-full min-w-[48rem] text-left text-sm">
            <thead className="bg-slate-50 text-xs uppercase tracking-wide text-slate-500 dark:bg-slate-800/60 dark:text-slate-400">
              <tr>
                <th className="px-3 py-2 font-medium">#</th>
                <th className="px-3 py-2 font-medium">Time</th>
                <th className="px-3 py-2 font-medium">User</th>
                <th className="px-3 py-2 font-medium">Action</th>
                <th className="px-3 py-2 font-medium">Patient</th>
                <th className="px-3 py-2 font-medium">Detail</th>
                <th className="px-3 py-2 font-medium">Hash</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-slate-100 dark:divide-slate-800">
              {data.entries.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-3 py-6 text-center text-slate-500">
                    No entries.
                  </td>
                </tr>
              )}
              {data.entries.map((e) => (
                <tr key={e.seq} className="align-top">
                  <td className="px-3 py-2 font-mono text-xs text-slate-500">{e.seq}</td>
                  <td className="whitespace-nowrap px-3 py-2">{formatTimestamp(e.ts)}</td>
                  <td className="whitespace-nowrap px-3 py-2">
                    {e.user} <Badge className="ml-1">{e.role}</Badge>
                  </td>
                  <td className="whitespace-nowrap px-3 py-2">
                    <Badge tone={e.action === "denied" ? "red" : "slate"}>{titleCase(e.action)}</Badge>
                  </td>
                  <td className="px-3 py-2 font-mono text-xs">{e.patient_id || "-"}</td>
                  <td className="max-w-md px-3 py-2 text-xs text-slate-600 dark:text-slate-400" title={JSON.stringify(e.detail ?? {})}>
                    {shortDetail(e.detail) || "-"}
                  </td>
                  <td className="px-3 py-2 font-mono text-xs text-slate-500" title={e.hash}>
                    {e.hash.slice(0, 10)}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function AuditPage() {
  return (
    <RequireUser permission="audit:read">
      <div className="mx-auto max-w-6xl px-4 py-6">
        <h1 className="mb-1 text-2xl font-semibold">Audit log</h1>
        <p className="mb-5 text-sm text-slate-600 dark:text-slate-400">
          Who viewed or asked what, for which patient, and what the system showed them.
        </p>
        <AuditLog />
      </div>
    </RequireUser>
  );
}
