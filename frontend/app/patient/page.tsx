"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { Suspense, useCallback, useEffect, useState } from "react";
import { EvidenceChips } from "@/components/Chips";
import { SourceViewer } from "@/components/SourceViewer";
import { AlertsTab, SeverityBadge, sortAlerts } from "@/components/tabs/AlertsTab";
import { DocumentsTab, isLowConfidence } from "@/components/tabs/DocumentsTab";
import { FactsTab } from "@/components/tabs/FactsTab";
import { HandoverTab } from "@/components/tabs/HandoverTab";
import { QATab } from "@/components/tabs/QATab";
import { SummaryTab } from "@/components/tabs/SummaryTab";
import { TimelineTab } from "@/components/tabs/TimelineTab";
import { Uploader } from "@/components/Uploader";
import { Icon, IconTile, type IconName, type TileTone } from "@/components/icons";
import { Avatar, Badge, ErrorBox, Modal, Skeleton, WarnIcon, btn, cx } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";
import { api, friendlyError } from "@/lib/api";
import { archetypeLabel, capitalize, docTitle, docTypeLabel, formatDate, plural, readableDates, sexLabel } from "@/lib/format";
import { useSession } from "@/lib/session";
import { SourceProvider, useSource } from "@/lib/source";
import type { PatientDetail } from "@/lib/types";

type TabKey = "summary" | "handover" | "timeline" | "ask" | "alerts" | "documents" | "data";

const TABS: { key: TabKey; label: string; icon: IconName; perm?: string }[] = [
  { key: "summary", label: "Summary", icon: "summary", perm: "summary:read" },
  { key: "handover", label: "Handover", icon: "handover", perm: "summary:read" },
  { key: "timeline", label: "Timeline", icon: "clock" },
  { key: "ask", label: "Ask", icon: "chat", perm: "qa:ask" },
  { key: "alerts", label: "Alerts", icon: "bell" },
  { key: "documents", label: "Documents", icon: "folder" },
  { key: "data", label: "Extracted data", icon: "database" },
];
const OLD_KEYS: Record<string, TabKey> = { qa: "ask", sources: "documents", facts: "data" };

function readTab(): TabKey {
  if (typeof window === "undefined") return "summary";
  const t = new URLSearchParams(window.location.search).get("tab") ?? "";
  const k = (OLD_KEYS[t] ?? t) as TabKey;
  return TABS.some((x) => x.key === k) ? k : "summary";
}

/* ---------------------------------------------------------------- at-a-glance cards */

function GlanceCard({
  title,
  icon,
  iconTone = "teal",
  tone = "default",
  children,
  onClick,
  action,
}: {
  title: string;
  icon: IconName;
  iconTone?: TileTone;
  tone?: "default" | "red" | "amber" | "green";
  children: React.ReactNode;
  onClick?: () => void;
  action?: string;
}) {
  return (
    <div
      className={cx(
        "rise-in flex min-w-0 flex-col rounded-2xl border p-4 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_4px_16px_-4px_rgb(15_23_42/0.06)] dark:shadow-none",
        tone === "red" && "border-red-200 bg-gradient-to-br from-red-50 to-white dark:border-red-900 dark:from-red-950/40 dark:to-slate-900",
        tone === "amber" && "border-amber-200 bg-gradient-to-br from-amber-50 to-white dark:border-amber-900 dark:from-amber-950/30 dark:to-slate-900",
        tone === "green" && "border-emerald-200 bg-gradient-to-br from-emerald-50/70 to-white dark:border-emerald-900 dark:from-emerald-950/30 dark:to-slate-900",
        tone === "default" && "border-slate-200/80 bg-white dark:border-slate-800 dark:bg-slate-900",
      )}
    >
      <div className="flex items-center gap-2.5">
        <IconTile name={icon} tone={iconTone} size="sm" />
        <h3
          className={cx(
            "min-w-0 flex-1 text-[13px] font-semibold",
            tone === "red" ? "text-red-800 dark:text-red-300" : "text-slate-700 dark:text-slate-300",
          )}
        >
          {title}
        </h3>
        {onClick && (
          <button
            onClick={onClick}
            className="rounded-full px-2 py-0.5 text-xs font-medium text-teal-700 transition hover:bg-teal-50 dark:text-teal-400 dark:hover:bg-teal-950"
          >
            {action ?? "View"} &rarr;
          </button>
        )}
      </div>
      <div className="mt-3 min-w-0 text-[15px]">{children}</div>
    </div>
  );
}

/** A line in a glance card that opens its source when clicked. */
function SourcedItem({ ids, children }: { ids?: string[]; children: React.ReactNode }) {
  const src = useSource();
  if (!ids?.length) return <li className="truncate">{children}</li>;
  return (
    <li className="min-w-0">
      <button
        onClick={() => src.openEvidence(ids[ids.length - 1], ids)}
        className="block max-w-full truncate text-left hover:text-teal-800 hover:underline hover:decoration-teal-500 hover:underline-offset-2 dark:hover:text-teal-300"
        title="Show the source"
      >
        {children}
      </button>
    </li>
  );
}

function More({ n }: { n: number }) {
  return n > 0 ? <li className="text-xs text-slate-500">+{n} more</li> : null;
}

function AtAGlance({ p, goTab }: { p: PatientDetail; goTab: (t: TabKey) => void }) {
  const s = p.state;
  const al = s.allergies;
  const problems = (s.problems ?? []).filter((x) => x.status === "active");
  const meds = (s.medications ?? []).filter((x) => x.status === "active");
  const pending = s.pending_tests ?? [];
  const alerts = sortAlerts(p.alerts);
  const high = alerts.filter((a) => a.severity === "high").length;
  const latestDoc = [...p.documents]
    .filter((d) => d.date && d.kind !== "fhir")
    .sort((a, b) => (b.date ?? "").localeCompare(a.date ?? ""))[0];
  const N = 4;

  return (
    <div className="grid grid-cols-1 gap-3 sm:grid-cols-2 xl:grid-cols-3">
      {/* Allergies */}
      {al?.status === "documented" && al.allergies.length > 0 ? (
        <GlanceCard title="Allergies" icon="allergy" iconTone="red" tone="red">
          <ul className="space-y-0.5 font-medium text-red-900 dark:text-red-200">
            {al.allergies.map((a) => (
              <SourcedItem key={a.substance} ids={a.evidence_ids}>
                {capitalize(a.substance)}
                {a.reaction && <span className="font-normal"> ({a.reaction})</span>}
              </SourcedItem>
            ))}
          </ul>
          {al.conflict && <p className="mt-1 text-xs text-red-800 dark:text-red-300">An older record says NKDA. Use the allergy.</p>}
        </GlanceCard>
      ) : al?.status === "nkda" ? (
        <GlanceCard title="Allergies" icon="allergy" iconTone="emerald" tone="green">
          <ul>
            <SourcedItem ids={al.nkda.flatMap((n) => n.evidence_ids ?? [])}>No known drug allergies (NKDA)</SourcedItem>
          </ul>
        </GlanceCard>
      ) : (
        <GlanceCard title="Allergies" icon="allergy" iconTone="red" tone="red">
          <p className="flex items-center gap-1.5 font-medium text-red-900 dark:text-red-200">
            <WarnIcon className="h-4 w-4 shrink-0" />
            Not documented in any record
          </p>
          <p className="mt-0.5 text-xs text-red-800 dark:text-red-300">Ask the patient before prescribing.</p>
        </GlanceCard>
      )}

      {/* Alerts */}
      <GlanceCard
        title="Alerts"
        icon="bell"
        iconTone={high ? "red" : alerts.length ? "amber" : "emerald"}
        tone={high ? "red" : alerts.length ? "amber" : "green"}
        onClick={alerts.length ? () => goTab("alerts") : undefined}
        action="See all"
      >
        {alerts.length === 0 ? (
          <p className="text-slate-600 dark:text-slate-400">No alerts</p>
        ) : (
          <ul className="space-y-1">
            {alerts.slice(0, 2).map((a) => (
              <li key={a.alert_id} className="flex items-start gap-1.5">
                <SeverityBadge severity={a.severity} />
                <span className="line-clamp-3 text-sm leading-snug">{readableDates(a.message)}</span>
              </li>
            ))}
            <More n={alerts.length - 2} />
          </ul>
        )}
      </GlanceCard>

      {/* Current medicines */}
      <GlanceCard title={`Current medicines (${meds.length})`} icon="pill" iconTone="violet" onClick={meds.length > N ? () => goTab("summary") : undefined} action="All">
        {meds.length === 0 ? (
          <p className="text-slate-500">None documented</p>
        ) : (
          <ul className="space-y-0.5">
            {meds.slice(0, N).map((m) => (
              <SourcedItem key={m.name} ids={m.evidence_ids}>
                <span className="font-medium">{capitalize(m.name)}</span>{" "}
                <span className="text-slate-600 dark:text-slate-400">{[m.dose, m.frequency].filter(Boolean).join(" ") || "dose not documented"}</span>
              </SourcedItem>
            ))}
            <More n={meds.length - N} />
          </ul>
        )}
      </GlanceCard>

      {/* Active problems */}
      <GlanceCard title={`Active problems (${problems.length})`} icon="heart" iconTone="rose">
        {problems.length === 0 ? (
          <p className="text-slate-500">None documented</p>
        ) : (
          <ul className="space-y-0.5">
            {problems.slice(0, N).map((x) => (
              <SourcedItem key={x.name} ids={x.evidence_ids}>
                {capitalize(x.name)}
              </SourcedItem>
            ))}
            <More n={problems.length - N} />
          </ul>
        )}
      </GlanceCard>

      {/* Pending tests */}
      <GlanceCard title="Pending tests" icon="flask" iconTone={pending.length ? "amber" : "sky"} tone={pending.length ? "amber" : "default"}>
        {pending.length === 0 ? (
          <p className="text-slate-500">Nothing pending</p>
        ) : (
          <ul className="space-y-0.5">
            {pending.slice(0, N).map((t) => (
              <SourcedItem key={t.test} ids={t.evidence_ids}>
                {capitalize(t.test)}
                {t.ordered_on && <span className="text-slate-600 dark:text-slate-400"> · ordered {formatDate(t.ordered_on)}</span>}
              </SourcedItem>
            ))}
            <More n={pending.length - N} />
          </ul>
        )}
      </GlanceCard>

      {/* Latest visit */}
      <GlanceCard title="Latest record" icon="calendar" iconTone="sky" onClick={() => goTab("documents")} action={plural(p.documents.length, "record")}>
        {latestDoc ? (
          <ul>
            <li className="min-w-0">
              <SourcedLatest docId={latestDoc.doc_id}>
                <span className="font-medium">{formatDate(latestDoc.date)}</span>
                <span className="text-slate-600 dark:text-slate-400"> · {docTitle(latestDoc)}</span>
              </SourcedLatest>
            </li>
          </ul>
        ) : (
          <p className="text-slate-500">No dated records</p>
        )}
      </GlanceCard>
    </div>
  );
}

function SourcedLatest({ docId, children }: { docId: string; children: React.ReactNode }) {
  const src = useSource();
  return (
    <button onClick={() => src.openDocument(docId)} className="block max-w-full truncate text-left hover:underline" title="Open this record">
      {children}
    </button>
  );
}

/* ---------------------------------------------------------------- workspace */

function SourceButton() {
  // narrow screens: reopen the source drawer after closing it
  const src = useSource();
  if (!src.doc || src.open) return null;
  return (
    <button
      onClick={() => (src.active ? src.openEvidence(src.active, src.related) : src.openDocument(src.doc!.document.doc_id))}
      className="fixed bottom-4 right-4 z-30 inline-flex items-center gap-1.5 rounded-full bg-gradient-to-b from-teal-600 to-teal-700 px-4 py-2.5 text-sm font-semibold text-white shadow-lg shadow-teal-900/30 lg:hidden"
    >
      Show source
    </button>
  );
}

function Workspace({ patient, version, reload }: { patient: PatientDetail; version: number; reload: () => void }) {
  const { can } = useSession();
  const [tab, setTab] = useState<TabKey>(readTab);
  const [visited, setVisited] = useState<Set<TabKey>>(() => new Set([tab]));
  const [adding, setAdding] = useState(false);
  const canWrite = can("records:write");

  const allowed = (t: (typeof TABS)[number]) => !t.perm || can(t.perm);

  const select = useCallback((t: TabKey) => {
    setTab(t);
    setVisited((v) => (v.has(t) ? v : new Set(v).add(t)));
    try {
      const url = new URL(window.location.href);
      url.searchParams.set("tab", t);
      window.history.replaceState(null, "", url.toString());
    } catch {
      /* ignore */
    }
  }, []);

  // if the requested tab is not allowed for this role, fall back to the first allowed one
  useEffect(() => {
    const cur = TABS.find((t) => t.key === tab);
    if (cur && !allowed(cur)) {
      const first = TABS.find(allowed);
      if (first) select(first.key);
    }
  }); // eslint-disable-line react-hooks/exhaustive-deps

  const m = patient.meta;
  const uploaded = m.source === "uploaded" || m.synthetic === false;
  const high = sortAlerts(patient.alerts).filter((a) => a.severity === "high");
  const lowDocs = patient.documents.filter(isLowConfidence).length;

  const panels: Record<TabKey, React.ReactNode> = {
    summary: <SummaryTab patientId={m.patient_id} />,
    handover: <HandoverTab patient={patient} />,
    timeline: <TimelineTab patientId={m.patient_id} />,
    ask: <QATab patientId={m.patient_id} />,
    alerts: <AlertsTab alerts={patient.alerts} />,
    documents: <DocumentsTab documents={patient.documents} onAdd={canWrite ? () => setAdding(true) : undefined} onChanged={reload} />,
    data: <FactsTab />,
  };

  return (
    <div className="mx-auto max-w-[96rem] px-4 py-4">
      <div className="grid gap-5 lg:grid-cols-[minmax(0,1fr)_minmax(0,26rem)] xl:grid-cols-[minmax(0,1fr)_minmax(0,32rem)]">
        <div className="min-w-0 space-y-5">
          {/* patient header */}
          <div>
            <Link prefetch={false} href="/" className="inline-flex items-center gap-1 text-sm font-medium text-slate-500 transition hover:text-teal-700 dark:text-slate-400 dark:hover:text-teal-300">
              <Icon name="back" className="h-4 w-4" />
              All patients
            </Link>
            <div className="rise-in mt-2 flex flex-wrap items-center gap-4 rounded-3xl border border-slate-200/80 bg-white/90 p-4 shadow-[0_1px_2px_rgb(15_23_42/0.04),0_8px_24px_-8px_rgb(15_23_42/0.08)] backdrop-blur sm:p-5 dark:border-slate-800 dark:bg-slate-900/80">
              <Avatar name={m.name} size="lg" />
              <div className="min-w-[12rem] flex-1">
                <h1 className="flex flex-wrap items-center gap-2 text-2xl font-semibold tracking-tight sm:text-[28px]">
                  {m.name}
                  {uploaded ? <Badge tone="indigo">Uploaded</Badge> : <Badge>Synthetic demo</Badge>}
                </h1>
                <div className="mt-2 flex flex-wrap gap-1.5 text-sm">
                  {[m.age != null ? `${m.age} years` : "", sexLabel(m.sex), m.uhid ? `UHID ${m.uhid}` : ""]
                    .filter(Boolean)
                    .map((x) => (
                      <span key={x} className="whitespace-nowrap rounded-full bg-slate-100 px-2.5 py-0.5 text-slate-700 dark:bg-slate-800 dark:text-slate-300">
                        {x}
                      </span>
                    ))}
                  {archetypeLabel(m.archetype) && (
                    <span className="inline-flex items-center gap-1 rounded-full bg-teal-50 px-2.5 py-0.5 font-medium text-teal-800 ring-1 ring-teal-100 dark:bg-teal-950/60 dark:text-teal-200 dark:ring-teal-900">
                      <Icon name="heart" className="h-3.5 w-3.5" />
                      {archetypeLabel(m.archetype)}
                    </span>
                  )}
                </div>
                <p className="mt-2 flex items-center gap-1.5 text-sm text-slate-500 dark:text-slate-400">
                  <Icon name="file" className="h-4 w-4" />
                  {plural(patient.documents.length, "record")}
                  {patient.state.as_of && <>, latest {formatDate(patient.state.as_of)}</>}
                </p>
              </div>
              {canWrite && (
                <button className={cx(btn.primary, "w-full justify-center sm:w-auto")} onClick={() => setAdding(true)}>
                  <Icon name="plus" className="h-4 w-4" strokeWidth={2.2} />
                  Add records
                </button>
              )}
            </div>
          </div>

          {high.length > 0 && (
            <div role="alert" className="rise-in space-y-2">
              {high.map((a) => (
                <div
                  key={a.alert_id}
                  className="flex items-start gap-3 rounded-2xl border border-red-200 bg-gradient-to-r from-red-50 via-white to-white p-3.5 shadow-sm dark:border-red-900 dark:from-red-950/50 dark:via-slate-900 dark:to-slate-900"
                >
                  <span className="flex h-9 w-9 shrink-0 items-center justify-center rounded-xl bg-red-600 text-white shadow-sm shadow-red-900/30">
                    <Icon name="alert" className="h-5 w-5" strokeWidth={2.2} />
                  </span>
                  <span className="min-w-0 flex-1 text-red-950 dark:text-red-100">
                    <span className="text-xs font-bold uppercase tracking-wider text-red-600 dark:text-red-400">High alert</span>
                    <span className="block text-[15px] font-medium leading-snug">{readableDates(a.message)}</span>
                    <span className="mt-1.5 block">
                      <EvidenceChips ids={a.evidence_ids} />
                    </span>
                  </span>
                </div>
              ))}
            </div>
          )}
          {lowDocs > 0 && (
            <div className="flex flex-wrap items-center gap-2 rounded-2xl border border-amber-300 bg-amber-50 px-4 py-2.5 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
              <WarnIcon className="shrink-0" />
              {plural(lowDocs, "scanned record")} {lowDocs === 1 ? "has" : "have"} lines OCR was unsure about.
              <button className="font-medium underline" onClick={() => select("documents")}>
                Review
              </button>
            </div>
          )}

          <AtAGlance p={patient} goTab={select} />

          <div className="lg:sticky lg:top-[5.6rem] lg:z-20">
            <nav
              role="tablist"
              aria-label="Patient views"
              className="flex gap-1 overflow-x-auto rounded-2xl border border-slate-200/80 bg-white/85 p-1.5 shadow-sm backdrop-blur-md dark:border-slate-800 dark:bg-slate-900/85"
            >
              {TABS.map((t) => {
                const ok = allowed(t);
                const count = t.key === "alerts" ? patient.alerts.length : t.key === "documents" ? patient.documents.length : 0;
                return (
                  <button
                    key={t.key}
                    role="tab"
                    aria-selected={tab === t.key}
                    disabled={!ok}
                    title={ok ? undefined : `Not available for your role`}
                    onClick={() => select(t.key)}
                    className={cx(
                      "inline-flex shrink-0 items-center gap-1.5 whitespace-nowrap rounded-xl px-3 py-2 text-sm font-medium transition-all",
                      tab === t.key
                        ? "bg-gradient-to-b from-teal-600 to-teal-700 text-white shadow-sm shadow-teal-900/20"
                        : "text-slate-600 hover:bg-slate-100 hover:text-slate-900 dark:text-slate-400 dark:hover:bg-slate-800 dark:hover:text-white",
                      !ok && "cursor-not-allowed opacity-40 hover:bg-transparent hover:text-slate-600",
                    )}
                  >
                    <Icon name={t.icon} className="h-4 w-4" />
                    {t.label}
                    {count > 0 && (
                      <span
                        className={cx(
                          "rounded-full px-1.5 text-[11px] font-semibold",
                          t.key === "alerts"
                            ? high.length
                              ? "bg-red-500 text-white ring-1 ring-white/40"
                              : "bg-amber-400 text-amber-950"
                            : tab === t.key
                              ? "bg-white/25 text-white"
                              : "bg-slate-200 text-slate-700 dark:bg-slate-800 dark:text-slate-300",
                        )}
                      >
                        {count}
                      </span>
                    )}
                  </button>
                );
              })}
            </nav>
          </div>
          {TABS.map((t) =>
            visited.has(t.key) && allowed(t) ? (
              <div key={`${t.key}-${version}`} role="tabpanel" hidden={tab !== t.key} className="rise-in">
                {panels[t.key]}
              </div>
            ) : null,
          )}
        </div>
        <SourceViewer />
      </div>
      <SourceButton />
      <Modal open={adding} onClose={() => setAdding(false)} title={`Add records for ${m.name}`} wide>
        <Uploader patientId={m.patient_id} onComplete={() => reload()} onDone={() => setAdding(false)} />
      </Modal>
    </div>
  );
}

function PatientLoader({ id }: { id: string }) {
  const [patient, setPatient] = useState<PatientDetail | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [version, setVersion] = useState(0);

  const load = useCallback(
    (bump: boolean) => {
      setError(null);
      api
        .patient(id)
        .then((p) => {
          setPatient(p);
          if (bump) setVersion((v) => v + 1);
        })
        .catch((e) => setError(friendlyError(e)));
    },
    [id],
  );
  useEffect(() => load(false), [load]);

  if (error) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <ErrorBox message={error} onRetry={() => load(false)} />
        <Link prefetch={false} href="/" className={cx(btn.link, "mt-4 inline-block")}>
          Back to patients
        </Link>
      </div>
    );
  }
  if (!patient) {
    return (
      <div className="mx-auto max-w-[96rem] space-y-4 px-4 py-6">
        <Skeleton lines={2} className="max-w-md" />
        <div className="grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
          {Array.from({ length: 6 }, (_, i) => (
            <div key={i} className="h-24 animate-pulse rounded-xl bg-slate-200 dark:bg-slate-800" />
          ))}
        </div>
        <Skeleton lines={6} />
      </div>
    );
  }
  const refYear = (patient.state.as_of ?? "").slice(0, 4);
  return (
    <SourceProvider patientId={id} documents={patient.documents} refYear={refYear} version={version}>
      <Workspace patient={patient} version={version} reload={() => load(true)} />
    </SourceProvider>
  );
}

function PatientPage() {
  const params = useSearchParams();
  const id = params.get("id");
  if (!id) {
    return (
      <div className="mx-auto max-w-3xl p-6">
        <ErrorBox message="No patient selected." />
        <Link prefetch={false} href="/" className={cx(btn.link, "mt-4 inline-block")}>
          Choose a patient
        </Link>
      </div>
    );
  }
  return <PatientLoader key={id} id={id} />;
}

export default function Page() {
  return (
    <RequireUser>
      <Suspense fallback={<div className="p-6"><Skeleton /></div>}>
        <PatientPage />
      </Suspense>
    </RequireUser>
  );
}
