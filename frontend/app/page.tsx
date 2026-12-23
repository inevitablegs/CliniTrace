"use client";

import Link from "next/link";
import { useEffect, useState } from "react";
import { Icon, IconTile, type IconName, type TileTone } from "@/components/icons";
import { Avatar, Badge, Card, ErrorBox, btn, cx } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";
import { api, friendlyError } from "@/lib/api";
import { archetypeLabel, formatDate, plural, sexLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import type { PatientListItem } from "@/lib/types";

const STEPS: { title: string; text: string; icon: IconName; tone: TileTone }[] = [
  {
    title: "Add records",
    text: "Typed notes, lab tables, FHIR files, or photos and scans read by OCR.",
    icon: "upload",
    tone: "sky",
  },
  {
    title: "Extract and check",
    text: "Medicines, problems, allergies and results are pulled out and checked against their source sentence.",
    icon: "shield",
    tone: "violet",
  },
  {
    title: "Summary with sources",
    text: "Every statement links to the exact line it came from. Gaps say “not documented”, never a guess.",
    icon: "link",
    tone: "emerald",
  },
];

type Headline = { label: string; value: string; detail: string };

/** Headline numbers from the official evaluation report (held-out TEST set), when the user may read it. */
function useHeadline(): Headline[] | null {
  const { can } = useSession();
  const [h, setH] = useState<Headline[] | null>(null);
  const allowed = can("eval:read");
  useEffect(() => {
    if (!allowed) return;
    api
      .evalReport()
      // eslint-disable-next-line @typescript-eslint/no-explicit-any
      .then((r: any) => {
        const hall = r?.summaries?.template?.hallucination_rate;
        const inj = r?.verifier?.injection?._all;
        const al = r?.alerts;
        const out: Headline[] = [];
        if (hall) out.push({ label: "hallucinated statements", value: `${hall.k} / ${hall.n}`, detail: "shown to clinicians" });
        if (al) out.push({ label: "safety alerts found", value: `${al.detected} / ${al.planted}`, detail: `${al.other_alerts ?? 0} false alerts` });
        if (inj) out.push({ label: "injected errors caught", value: `${(inj.detection_rate.rate * 100).toFixed(1)}%`, detail: `of ${inj.n.toLocaleString()}` });
        setH(out.length ? out : null);
      })
      .catch(() => setH(null));
  }, [allowed]);
  return h;
}

function Hero({ canAdd }: { canAdd: boolean }) {
  const headline = useHeadline();
  return (
    <section className="rise-in relative overflow-hidden rounded-3xl bg-gradient-to-br from-teal-800 via-teal-700 to-indigo-800 p-6 text-white shadow-xl shadow-teal-900/20 sm:p-8">
      <div aria-hidden="true" className="pointer-events-none absolute -right-20 -top-24 h-72 w-72 rounded-full bg-cyan-300/20 blur-3xl" />
      <div aria-hidden="true" className="pointer-events-none absolute -bottom-28 left-1/3 h-72 w-72 rounded-full bg-indigo-400/20 blur-3xl" />
      <div className="relative flex flex-col gap-6 lg:flex-row lg:items-end lg:justify-between">
        <div className="max-w-2xl">
          <span className="inline-flex items-center gap-1.5 rounded-full bg-white/10 px-3 py-1 text-xs font-medium text-teal-50 ring-1 ring-white/20">
            <Icon name="sparkles" className="h-3.5 w-3.5" />
            Source-grounded patient summaries
          </span>
          <h1 className="mt-3 text-3xl font-semibold tracking-tight sm:text-4xl">Get up to speed on a patient in two minutes.</h1>
          <p className="mt-2 text-[15px] leading-relaxed text-teal-50/90">
            CliniTrace reads notes, lab reports and scans, then writes a summary in which every statement opens the exact line
            it came from. Anything it cannot check is held back, never guessed.
          </p>
          {canAdd && (
            <div className="mt-5 flex flex-wrap gap-2">
              <Link
                prefetch={false}
                href="/add"
                className="inline-flex items-center gap-1.5 rounded-xl bg-white px-4 py-2 text-sm font-semibold text-teal-800 shadow-sm transition hover:bg-teal-50"
              >
                <Icon name="plus" className="h-4 w-4" strokeWidth={2.2} />
                Add a patient
              </Link>
              <a
                href="#patients"
                className="inline-flex items-center gap-1.5 rounded-xl px-4 py-2 text-sm font-semibold text-white ring-1 ring-white/30 transition hover:bg-white/10"
              >
                Browse demo patients
              </a>
            </div>
          )}
        </div>
        {headline && (
          <dl className="grid grid-cols-3 gap-2 sm:gap-3 lg:w-[30rem]">
            {headline.map((s) => (
              <div key={s.label} className="rounded-2xl bg-white/10 px-3 py-3 ring-1 ring-white/15 backdrop-blur">
                <dt className="text-[11px] leading-tight text-teal-100/90">{s.label}</dt>
                <dd className="mt-1 text-2xl font-semibold tabular-nums tracking-tight">{s.value}</dd>
                <dd className="text-[11px] text-teal-100/70">{s.detail}</dd>
              </div>
            ))}
            <p className="col-span-3 text-right text-[11px] text-teal-100/70">
              Measured on 30 unseen synthetic patients ·{" "}
              <Link prefetch={false} href="/eval" className="underline underline-offset-2 hover:text-white">
                see the evaluation
              </Link>
            </p>
          </dl>
        )}
      </div>
    </section>
  );
}

function HowItWorks() {
  return (
    <section aria-label="How CliniTrace works" className="grid gap-3 sm:grid-cols-3">
      {STEPS.map((s, i) => (
        <div
          key={s.title}
          className="rise-in flex gap-3 rounded-2xl border border-slate-200/80 bg-white/80 p-4 backdrop-blur dark:border-slate-800 dark:bg-slate-900/70"
          style={{ animationDelay: `${80 + i * 60}ms` }}
        >
          <IconTile name={s.icon} tone={s.tone} />
          <span>
            <span className="flex items-center gap-2 text-sm font-semibold">
              <span className="flex h-5 w-5 items-center justify-center rounded-full bg-slate-900 text-[11px] text-white dark:bg-white dark:text-slate-900">
                {i + 1}
              </span>
              {s.title}
            </span>
            <span className="mt-1 block text-sm leading-relaxed text-slate-600 dark:text-slate-400">{s.text}</span>
          </span>
        </div>
      ))}
    </section>
  );
}

function PatientCard({ p, i }: { p: PatientListItem; i: number }) {
  const uploaded = p.source === "uploaded" || p.synthetic === false;
  const alerts = p.n_alerts ?? 0;
  const high = p.high_alerts ?? 0;
  const condition = archetypeLabel(p.archetype);
  return (
    <Link
      prefetch={false}
      href={`/patient?id=${encodeURIComponent(p.patient_id)}`}
      className="rise-in group block rounded-2xl"
      style={{ animationDelay: `${Math.min(i, 8) * 40}ms` }}
    >
      <Card className="h-full p-4 transition duration-200 group-hover:-translate-y-0.5 group-hover:border-teal-300 group-hover:shadow-lg group-hover:shadow-teal-900/5 dark:group-hover:border-teal-700">
        <div className="flex items-start gap-3">
          <Avatar name={p.name} />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-x-2 gap-y-1">
              <span className="text-[17px] font-semibold text-slate-900 group-hover:text-teal-800 dark:text-white dark:group-hover:text-teal-300">
                {p.name}
              </span>
              {uploaded ? <Badge tone="indigo">Uploaded</Badge> : <Badge>Synthetic demo</Badge>}
            </div>
            <div className="text-sm text-slate-500 dark:text-slate-400">
              {[p.age != null ? `${p.age} y` : "", sexLabel(p.sex), p.uhid ? `UHID ${p.uhid}` : ""].filter(Boolean).join(" · ")}
            </div>
            {condition && (
              <span className="mt-2 inline-flex items-center gap-1 rounded-full bg-teal-50 px-2.5 py-0.5 text-xs font-medium text-teal-800 ring-1 ring-teal-100 dark:bg-teal-950/60 dark:text-teal-200 dark:ring-teal-900">
                <Icon name="heart" className="h-3.5 w-3.5" />
                {condition}
              </span>
            )}
          </div>
          <Icon name="back" className="mt-1 h-5 w-5 rotate-180 text-slate-300 transition group-hover:translate-x-0.5 group-hover:text-teal-600" />
        </div>
        <div className="mt-4 flex flex-wrap items-center gap-x-4 gap-y-1.5 border-t border-slate-100 pt-3 text-sm text-slate-500 dark:border-slate-800 dark:text-slate-400">
          <span className="inline-flex items-center gap-1.5">
            <Icon name="file" className="h-4 w-4" />
            {plural(p.n_documents ?? 0, "record")}
            {(p.n_ocr ?? 0) > 0 && <span className="text-slate-400">({plural(p.n_ocr!, "scan")})</span>}
          </span>
          <span className="inline-flex items-center gap-1.5">
            <Icon name="calendar" className="h-4 w-4" />
            {p.as_of ? formatDate(p.as_of) : "No dated records"}
          </span>
          <span className="ml-auto flex items-center gap-1.5">
            {high > 0 && (
              <span className="inline-flex items-center gap-1 rounded-full bg-red-600 px-2 py-0.5 text-xs font-semibold text-white shadow-sm shadow-red-900/20">
                <Icon name="alert" className="h-3 w-3" strokeWidth={2.4} />
                {high} high
              </span>
            )}
            <span
              className={cx(
                "rounded-full px-2 py-0.5 text-xs font-semibold",
                alerts > 0
                  ? "bg-amber-100 text-amber-900 dark:bg-amber-950 dark:text-amber-200"
                  : "bg-emerald-50 text-emerald-700 dark:bg-emerald-950 dark:text-emerald-300",
              )}
            >
              {alerts > 0 ? plural(alerts, "alert") : "No alerts"}
            </span>
          </span>
        </div>
      </Card>
    </Link>
  );
}

function PatientList() {
  const { can } = useSession();
  const [patients, setPatients] = useState<PatientListItem[] | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const canAdd = can("records:write");

  const load = () => {
    setError(null);
    api
      .patients()
      .then(setPatients)
      .catch((e) => setError(friendlyError(e)));
  };
  useEffect(load, []);

  const q = query.trim().toLowerCase();
  const all = [...(patients ?? [])].sort((a, b) => {
    // uploaded patients first (newest first), then the demo set
    const ua = a.source === "uploaded" ? 0 : 1;
    const ub = b.source === "uploaded" ? 0 : 1;
    return ua - ub || (ua === 0 ? (b.created_at ?? "").localeCompare(a.created_at ?? "") : a.patient_id.localeCompare(b.patient_id));
  });
  const shown = all.filter(
    (p) => !q || p.name.toLowerCase().includes(q) || p.patient_id.toLowerCase().includes(q) || (p.uhid ?? "").toLowerCase().includes(q),
  );
  const withHigh = all.filter((p) => (p.high_alerts ?? 0) > 0).length;

  return (
    <div className="mx-auto max-w-6xl space-y-6 px-4 py-6">
      <Hero canAdd={canAdd} />
      <HowItWorks />

      <section id="patients" className="scroll-mt-28 space-y-4">
        <div className="flex flex-wrap items-end justify-between gap-3">
          <div>
            <h2 className="text-xl font-semibold tracking-tight">Patients</h2>
            {patients && (
              <p className="text-sm text-slate-500 dark:text-slate-400">
                {q ? `${plural(shown.length, "match", "matches")} of ${all.length}` : plural(all.length, "patient")}
                {withHigh > 0 && !q && (
                  <>
                    {" · "}
                    <span className="font-medium text-red-700 dark:text-red-400">{withHigh} with a high alert</span>
                  </>
                )}
              </p>
            )}
          </div>
          <div className="flex w-full items-center gap-2 sm:w-auto">
            <label className="relative flex-1 sm:w-80 sm:flex-none">
              <Icon name="search" className="pointer-events-none absolute left-3 top-1/2 h-4 w-4 -translate-y-1/2 text-slate-400" />
              <input
                type="search"
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder="Search by name, ID or UHID"
                aria-label="Search patients"
                className="w-full rounded-xl border border-slate-200 bg-white py-2 pl-9 pr-3 text-sm shadow-sm outline-none transition placeholder:text-slate-400 focus:border-teal-500 focus:ring-4 focus:ring-teal-500/10 dark:border-slate-700 dark:bg-slate-900"
              />
            </label>
            {canAdd && (
              <Link prefetch={false} href="/add" className={btn.primary}>
                <Icon name="plus" className="h-4 w-4" strokeWidth={2.2} />
                <span className="hidden sm:inline">Add patient</span>
              </Link>
            )}
          </div>
        </div>

        {error && <ErrorBox message={error} onRetry={load} />}
        {!patients && !error && (
          <div className="grid gap-3 md:grid-cols-2">
            {Array.from({ length: 4 }, (_, i) => (
              <div key={i} className="h-36 animate-pulse rounded-2xl bg-slate-200/70 dark:bg-slate-800" />
            ))}
          </div>
        )}
        {patients && all.length === 0 && (
          <Card className="p-10 text-center">
            <IconTile name="users" className="mx-auto" />
            <p className="mt-3 text-lg font-medium">No patients yet</p>
            <p className="mt-1 text-slate-600 dark:text-slate-400">
              {canAdd ? "Add a patient and upload their records to get started." : "Ask a doctor or nurse to add patient records."}
            </p>
            {canAdd && (
              <Link prefetch={false} href="/add" className={`${btn.primary} mt-4`}>
                Add patient
              </Link>
            )}
          </Card>
        )}
        {patients && all.length > 0 && shown.length === 0 && (
          <Card className="p-6 text-center">
            <p className="font-medium">No patient matches &ldquo;{query}&rdquo;.</p>
            <button className={`${btn.link} mt-2`} onClick={() => setQuery("")}>
              Clear search
            </button>
          </Card>
        )}
        <div className="grid gap-3 md:grid-cols-2">
          {shown.map((p, i) => (
            <PatientCard key={p.patient_id} p={p} i={i} />
          ))}
        </div>
      </section>
    </div>
  );
}

export default function Home() {
  return (
    <RequireUser>
      <PatientList />
    </RequireUser>
  );
}
