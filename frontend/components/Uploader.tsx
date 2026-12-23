"use client";

import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { ApiError, api, friendlyError } from "@/lib/api";
import { fileSize, percent, plural, readableDates } from "@/lib/format";
import type { Alert, OcrEngine, OcrInfo, UploadFileResult, UploadResponse } from "@/lib/types";
import { SeverityBadge } from "./tabs/AlertsTab";
import { useToast } from "./Toast";
import { Badge, CheckIcon, ErrorBox, Skeleton, WarnIcon, btn, cx } from "./ui";

export interface NewPatientFields {
  name: string;
  age: string;
  sex: string;
  uhid: string;
}

type Phase = "queued" | "uploading" | "reading" | "done" | "error";
type Item = { id: number; file: File; phase: Phase; progress: number; result?: UploadFileResult; message?: string };

let nextId = 1;

function extOf(name: string): string {
  const i = name.lastIndexOf(".");
  return i >= 0 ? name.slice(i).toLowerCase() : "";
}

const IMAGE_EXT = [".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"];

function fileKindHint(name: string): string {
  const e = extOf(name);
  if (IMAGE_EXT.includes(e)) return "Image: text read by OCR";
  if (e === ".pdf") return "PDF: text layer, or OCR if scanned";
  if (e === ".csv") return "Lab table";
  if (e === ".json") return "FHIR record";
  if (e === ".docx") return "Word document";
  return "Text note";
}

/** Two cards to choose where OCR runs, with the privacy trade-off spelled out. */
export function EngineChooser({
  info,
  value,
  onChange,
}: {
  info: OcrInfo;
  value: OcrEngine;
  onChange: (e: OcrEngine) => void;
}) {
  const cards: { key: OcrEngine; title: string; points: string[]; available: boolean; model: string }[] = [
    {
      key: "local",
      title: info.public_demo ? "On the CliniTrace server" : "On this computer",
      model: info.local.name,
      available: info.local.available,
      points: [
        info.public_demo ? "No third-party service sees the file" : "Private: nothing leaves this machine",
        "Good on printed text, weak on handwriting",
        "Gives a confidence score per line",
      ],
    },
    {
      key: "vertex",
      title: "Google Vertex AI",
      model: info.public_demo && !info.vertex.available ? "Turned off in the public demo" : info.vertex.name,
      available: info.vertex.available,
      points: [
        "Better on handwriting and phone photos",
        "Sends the file to Google Cloud",
        "No confidence scores; unsure words marked [?]",
        ...(info.vertex.limits?.per_visitor_hour
          ? [
              `Demo limit: ${plural(info.vertex.limits.per_visitor_hour, "file")} per hour` +
                (info.vertex.limits.max_pages ? `, up to ${info.vertex.limits.max_pages} pages each` : ""),
            ]
          : []),
      ],
    },
  ];
  return (
    <fieldset>
      <legend className="text-sm font-semibold">How should scanned pages and photos be read?</legend>
      <p className="mt-0.5 text-xs text-slate-500 dark:text-slate-400">
        Only images and scanned PDFs need OCR. Typed text, CSV and FHIR files are read directly.
      </p>
      <div className="mt-2 grid gap-3 sm:grid-cols-2">
        {cards.map((c) => {
          const selected = value === c.key;
          return (
            <label
              key={c.key}
              className={cx(
                "relative flex cursor-pointer flex-col rounded-lg border-2 p-3 transition-colors",
                selected
                  ? "border-teal-600 bg-teal-50/60 dark:border-teal-500 dark:bg-teal-950/30"
                  : "border-slate-200 hover:border-slate-300 dark:border-slate-700 dark:hover:border-slate-600",
                !c.available && "cursor-not-allowed opacity-50",
              )}
            >
              <input
                type="radio"
                name="ocr-engine"
                value={c.key}
                checked={selected}
                disabled={!c.available}
                onChange={() => onChange(c.key)}
                className="sr-only"
              />
              <span className="flex items-center gap-2">
                <span
                  className={cx(
                    "flex h-4 w-4 items-center justify-center rounded-full border-2",
                    selected ? "border-teal-600" : "border-slate-400",
                  )}
                >
                  {selected && <span className="h-2 w-2 rounded-full bg-teal-600" />}
                </span>
                <span className="font-semibold">{c.title}</span>
                {c.key === info.default && <Badge>Default</Badge>}
                {!c.available && <Badge tone="red">Not available</Badge>}
              </span>
              <span className="mt-0.5 pl-6 text-xs text-slate-500 dark:text-slate-400">{c.model}</span>
              <ul className="mt-2 space-y-0.5 pl-6 text-sm text-slate-700 dark:text-slate-300">
                {c.points.map((p) => (
                  <li key={p} className="list-disc">
                    {p}
                  </li>
                ))}
              </ul>
            </label>
          );
        })}
      </div>
      {value === "vertex" && (
        <div className="mt-3 flex gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
          <WarnIcon className="mt-0.5 shrink-0" />
          <span>
            Files will be sent to Google Cloud (Vertex AI).{" "}
            <strong>Use only synthetic or de-identified records.</strong>
          </span>
        </div>
      )}
    </fieldset>
  );
}

function PublicDemoNote({ info }: { info: OcrInfo }) {
  const samples = info.samples ?? [];
  if (!info.public_demo && samples.length === 0) return null;
  return (
    <div className="mb-3 space-y-2">
      {info.public_demo && (
        <div className="flex gap-2 rounded-md border border-amber-300 bg-amber-50 px-3 py-2 text-sm text-amber-900 dark:border-amber-800 dark:bg-amber-950/40 dark:text-amber-100">
          <WarnIcon className="mt-0.5 shrink-0" />
          <span>
            <strong>Public demo: do not upload real patient records.</strong> Anything uploaded here can be seen by other
            visitors and is deleted when the server restarts.
          </span>
        </div>
      )}
      {samples.length > 0 && (
        <div className="rounded-md border border-slate-200 bg-white px-3 py-2 text-sm dark:border-slate-700 dark:bg-slate-900">
          <span className="font-medium">No documents to hand?</span>{" "}
          <span className="text-slate-600 dark:text-slate-400">Download a synthetic sample, then drop it below:</span>
          <ul className="mt-1 flex flex-wrap gap-x-4 gap-y-1">
            {samples.map((s) => (
              <li key={s.name}>
                <a href={s.url} download={s.name} className={btn.link} data-testid="sample-link">
                  {s.label}
                </a>
              </li>
            ))}
          </ul>
        </div>
      )}
    </div>
  );
}

function DropZone({ info, onFiles }: { info: OcrInfo; onFiles: (files: File[]) => void }) {
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);
  return (
    <div
      onDragOver={(e) => {
        e.preventDefault();
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        onFiles(Array.from(e.dataTransfer.files));
      }}
      className={cx(
        "flex flex-col items-center justify-center rounded-lg border-2 border-dashed px-4 py-7 text-center transition-colors",
        over
          ? "border-teal-500 bg-teal-50 dark:bg-teal-950/40"
          : "border-slate-300 bg-slate-50 dark:border-slate-700 dark:bg-slate-900/60",
      )}
    >
      <svg className="h-9 w-9 text-slate-400" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.6" aria-hidden="true">
        <path d="M12 16V4m0 0-4 4m4-4 4 4" />
        <path d="M4 15v3a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2v-3" />
      </svg>
      <p className="mt-2 text-sm font-medium">Drag files here, or</p>
      <button type="button" className={cx(btn.secondary, "mt-2")} onClick={() => input.current?.click()}>
        Choose files
      </button>
      <input
        ref={input}
        type="file"
        multiple
        accept={info.accepted.join(",")}
        className="sr-only"
        data-testid="file-input"
        onChange={(e) => {
          onFiles(Array.from(e.target.files ?? []));
          e.target.value = "";
        }}
      />
      <p className="mt-3 text-xs text-slate-500 dark:text-slate-400">
        Photos and scans ({IMAGE_EXT.filter((x) => info.accepted.includes(x)).join(" ")}), PDF, Word (.docx), text,
        lab CSV or FHIR JSON. Up to {info.max_mb} MB each.
      </p>
    </div>
  );
}

function PhaseLabel({ item }: { item: Item }) {
  if (item.phase === "queued") return <span className="text-slate-500">Waiting</span>;
  if (item.phase === "uploading") return <span className="text-teal-700 dark:text-teal-400">Uploading {Math.round(item.progress * 100)}%</span>;
  if (item.phase === "reading")
    return (
      <span className="inline-flex items-center gap-1.5 text-teal-700 dark:text-teal-400">
        <span className="h-3 w-3 animate-spin rounded-full border-2 border-current border-t-transparent" />
        Reading and checking
      </span>
    );
  if (item.phase === "done")
    return (
      <span className="inline-flex items-center gap-1 text-emerald-700 dark:text-emerald-400">
        <CheckIcon /> Done
      </span>
    );
  return (
    <span className="inline-flex items-center gap-1 text-red-700 dark:text-red-400">
      <WarnIcon className="h-3.5 w-3.5" /> Failed
    </span>
  );
}

function ResultLine({ item, pid, minConf }: { item: Item; pid: string | null; minConf: number }) {
  const r = item.result;
  if (item.phase === "error" || r?.status === "error") {
    return <p className="mt-1 text-sm text-red-700 dark:text-red-400">{item.message ?? (r as { message?: string })?.message}</p>;
  }
  if (!r || r.status !== "ok") return null;
  const o = r.ocr;
  const low = o && (o.low_conf_lines > 0 || (o.mean_conf !== null && o.mean_conf < minConf));
  return (
    <div className="mt-1 space-y-1 text-sm text-slate-600 dark:text-slate-400">
      <p>
        {o ? (
          <>
            {plural(o.chars, "character")} read by {o.engine === "vertex" ? "Vertex AI" : "local OCR"}
            {o.pages && o.pages > 1 ? ` from ${o.pages} pages` : ""}
            {o.mean_conf !== null ? `, average confidence ${percent(o.mean_conf)}` : ""}
            {o.seconds ? ` in ${o.seconds.toFixed(1)} s` : ""}.
          </>
        ) : (
          r.info ?? "Read directly (no OCR needed)."
        )}
      </p>
      {o && (
        <div className="flex flex-wrap items-center gap-2">
          {low ? (
            <Badge tone="amber">
              <WarnIcon className="h-3 w-3" /> {o.low_conf_lines > 0 ? `${plural(o.low_conf_lines, "line")} with low confidence` : "Low confidence"}
            </Badge>
          ) : o.engine === "vertex" ? (
            <Badge tone="sky">No confidence scores from Vertex AI</Badge>
          ) : (
            <Badge tone="green">All lines read with good confidence</Badge>
          )}
          {o.handwritten && <Badge tone="violet">Handwriting detected</Badge>}
          {pid && (
            <Link prefetch={false} href={`/review?id=${encodeURIComponent(pid)}&doc=${encodeURIComponent(r.doc_id)}`} className={btn.link}>
              Review transcript
            </Link>
          )}
        </div>
      )}
    </div>
  );
}

/**
 * Upload records for a new patient (fields given) or an existing one (patientId given).
 * Files are sent one per request so each gets its own progress and result.
 */
export function Uploader({
  patientId,
  newPatient,
  validate,
  onComplete,
  onDone,
  submitLabel,
}: {
  patientId?: string;
  newPatient?: NewPatientFields;
  validate?: () => string | null;
  onComplete?: (pid: string, res: { ok: number; failed: number; alerts: Alert[] }) => void;
  submitLabel?: string;
  /** when set (e.g. inside a dialog) the result screen shows "Done" instead of "Open patient" */
  onDone?: () => void;
}) {
  const toast = useToast();
  const [info, setInfo] = useState<OcrInfo | null>(null);
  const [infoError, setInfoError] = useState<string | null>(null);
  const [items, setItems] = useState<Item[]>([]);
  const [rejected, setRejected] = useState<string[]>([]);
  const [engine, setEngine] = useState<OcrEngine>("local");
  const [docDate, setDocDate] = useState("");
  const [title, setTitle] = useState("");
  const [running, setRunning] = useState(false);
  const [finished, setFinished] = useState<{ pid: string; alerts: Alert[] } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [createdPid, setCreatedPid] = useState<string | null>(null);
  const [justCreated, setJustCreated] = useState(false);
  const effectivePid = patientId ?? createdPid;

  useEffect(() => {
    api
      .ocr()
      .then((i) => {
        setInfo(i);
        setEngine(i[i.default]?.available ? i.default : i.local.available ? "local" : "vertex");
      })
      .catch((e) => setInfoError(friendlyError(e)));
  }, []);

  const addFiles = (files: File[]) => {
    if (!info) return;
    const bad: string[] = [];
    const good: Item[] = [];
    for (const f of files) {
      if (!info.accepted.includes(extOf(f.name))) bad.push(`${f.name}: this file type is not supported`);
      else if (f.size > info.max_mb * 1024 * 1024) bad.push(`${f.name}: larger than ${info.max_mb} MB`);
      else if (f.size === 0) bad.push(`${f.name}: the file is empty`);
      else if (items.some((i) => i.file.name === f.name && i.file.size === f.size)) continue;
      else good.push({ id: nextId++, file: f, phase: "queued", progress: 0 });
    }
    setRejected(bad);
    setItems((xs) => [...xs, ...good]);
  };

  const update = (id: number, patch: Partial<Item>) => setItems((xs) => xs.map((x) => (x.id === id ? { ...x, ...patch } : x)));

  const run = async () => {
    setError(null);
    const msg = validate?.();
    if (msg) {
      setError(msg);
      return;
    }
    if ((!newPatient || effectivePid) && items.length === 0) {
      setError("Add at least one file.");
      return;
    }
    setRunning(true);
    setJustCreated(false);
    let pid = effectivePid;
    const alerts: Alert[] = [];
    let ok = 0;
    let failed = 0;
    const queue = items.filter((i) => i.phase === "queued" || i.phase === "error");
    const common = (form: FormData) => {
      form.append("ocr", engine);
      if (docDate) form.append("doc_date", docDate);
    };
    const absorb = (res: UploadResponse) => {
      for (const a of res.new_alerts) if (!alerts.some((b) => b.rule === a.rule && b.subject === a.subject)) alerts.push(a);
    };
    try {
      // a new patient is created together with the first file (or with no files at all)
      if (!pid && newPatient) {
        const form = new FormData();
        form.append("name", newPatient.name.trim());
        if (newPatient.age.trim()) form.append("age", newPatient.age.trim());
        if (newPatient.sex) form.append("sex", newPatient.sex);
        if (newPatient.uhid.trim()) form.append("uhid", newPatient.uhid.trim());
        common(form);
        const first = queue.shift();
        if (first) {
          form.append("files", first.file, first.file.name);
          update(first.id, { phase: "uploading", progress: 0 });
        }
        try {
          const res = await api.createPatient(form, (f) =>
            first && update(first.id, f >= 1 ? { phase: "reading", progress: 1 } : { progress: f }),
          );
          pid = res.patient.patient_id;
          setCreatedPid(pid);
          setJustCreated(true);
          absorb(res);
          if (first) {
            const r = res.files[0];
            const good = r?.status === "ok";
            good ? ok++ : failed++;
            update(first.id, { phase: good ? "done" : "error", result: r, message: r && r.status === "error" ? r.message : undefined });
          }
        } catch (e) {
          if (first) update(first.id, { phase: "error", message: friendlyError(e) });
          throw e;
        }
      }
      for (const it of queue) {
        update(it.id, { phase: "uploading", progress: 0, result: undefined, message: undefined });
        const form = new FormData();
        form.append("files", it.file, it.file.name);
        common(form);
        if (title.trim() && items.length === 1) form.append("title", title.trim());
        try {
          const res = await api.addDocuments(pid!, form, (f) =>
            update(it.id, f >= 1 ? { phase: "reading", progress: 1 } : { progress: f }),
          );
          absorb(res);
          const r = res.files[0];
          const good = r?.status === "ok";
          good ? ok++ : failed++;
          update(it.id, { phase: good ? "done" : "error", result: r, message: r && r.status === "error" ? r.message : undefined });
        } catch (e) {
          failed++;
          update(it.id, { phase: "error", message: friendlyError(e) });
          if (e instanceof ApiError && (e.status === 401 || e.status === 403)) throw e;
        }
      }
      // alerts raised by an early file can be resolved by a later one (e.g. an allergy documented in file 2)
      const still = await api
        .patient(pid!)
        .then((p) => alerts.filter((a) => p.alerts.some((b) => b.rule === a.rule && (b.subject ?? "") === (a.subject ?? ""))))
        .catch(() => alerts);
      alerts.splice(0, alerts.length, ...still);
      setFinished({ pid: pid!, alerts });
      const created = !effectivePid && !!newPatient;
      if (failed === 0) toast(created ? "Patient created and records added." : `${plural(ok, "record")} added.`, "success");
      else toast(`${plural(failed, "file")} could not be added. See the details.`, "error");
      onComplete?.(pid!, { ok, failed, alerts });
    } catch (e) {
      setError(friendlyError(e));
      toast(friendlyError(e), "error");
      if (pid && !finished) setFinished({ pid, alerts });
    } finally {
      setRunning(false);
    }
  };

  if (infoError) return <ErrorBox message={infoError} />;
  if (!info) return <Skeleton lines={5} />;

  const started = items.some((i) => i.phase !== "queued");
  const hasImage = items.some((i) => IMAGE_EXT.includes(extOf(i.file.name)) || extOf(i.file.name) === ".pdf");

  return (
    <div className="space-y-5">
      {!finished && (
        <>
          <PublicDemoNote info={info} />
          <DropZone info={info} onFiles={addFiles} />
          {rejected.length > 0 && (
            <ul className="space-y-0.5 text-sm text-red-700 dark:text-red-400">
              {rejected.map((r) => (
                <li key={r}>{r}</li>
              ))}
            </ul>
          )}
        </>
      )}

      {items.length > 0 && (
        <ul className="divide-y divide-slate-200 rounded-lg border border-slate-200 bg-white dark:divide-slate-800 dark:border-slate-800 dark:bg-slate-900">
          {items.map((it) => (
            <li key={it.id} className="px-3 py-2.5">
              <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium" title={it.file.name}>
                    {it.file.name}
                  </span>
                  <span className="text-xs text-slate-500">
                    {fileSize(it.file.size)} · {fileKindHint(it.file.name)}
                  </span>
                </span>
                <span className="text-sm">
                  <PhaseLabel item={it} />
                </span>
                {!running && (it.phase === "queued" || it.phase === "error") && !finished && (
                  <button
                    type="button"
                    onClick={() => setItems((xs) => xs.filter((x) => x.id !== it.id))}
                    className="rounded p-1 text-slate-400 hover:bg-slate-100 hover:text-slate-700 dark:hover:bg-slate-800"
                    aria-label={`Remove ${it.file.name}`}
                  >
                    <svg className="h-4 w-4" viewBox="0 0 20 20" fill="currentColor" aria-hidden="true">
                      <path d="M5.3 5.3a1 1 0 0 1 1.4 0L10 8.6l3.3-3.3a1 1 0 1 1 1.4 1.4L11.4 10l3.3 3.3a1 1 0 0 1-1.4 1.4L10 11.4l-3.3 3.3a1 1 0 0 1-1.4-1.4L8.6 10 5.3 6.7a1 1 0 0 1 0-1.4Z" />
                    </svg>
                  </button>
                )}
              </div>
              {it.phase === "uploading" && (
                <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
                  <div className="h-full bg-teal-600 transition-all" style={{ width: `${Math.round(it.progress * 100)}%` }} />
                </div>
              )}
              {it.phase === "reading" && (
                <div className="mt-1.5 h-1.5 overflow-hidden rounded bg-slate-200 dark:bg-slate-800">
                  <div className="h-full w-1/3 animate-pulse bg-teal-500" />
                </div>
              )}
              {(it.phase === "done" || it.phase === "error") && (
                <ResultLine item={it} pid={finished?.pid ?? effectivePid} minConf={info.min_confidence} />
              )}
            </li>
          ))}
        </ul>
      )}

      {!finished && (
        <>
          {(hasImage || items.length === 0) && <EngineChooser info={info} value={engine} onChange={setEngine} />}
          <div className="grid gap-4 sm:grid-cols-2">
            <label className="block text-sm">
              <span className="font-medium">Document date</span>
              <span className="text-slate-500"> (optional)</span>
              <input
                type="date"
                value={docDate}
                onChange={(e) => setDocDate(e.target.value)}
                className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
              />
              <span className="mt-1 block text-xs text-slate-500">Used only if no date is written on the document.</span>
            </label>
            {effectivePid && items.length === 1 && (
              <label className="block text-sm">
                <span className="font-medium">Title</span>
                <span className="text-slate-500"> (optional)</span>
                <input
                  value={title}
                  onChange={(e) => setTitle(e.target.value)}
                  placeholder="e.g. Prescription, Lab report"
                  className="mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 dark:border-slate-700 dark:bg-slate-900"
                />
              </label>
            )}
          </div>
          {error && <ErrorBox message={error} />}
          <div className="flex flex-wrap items-center gap-3">
            <button type="button" className={btn.primary} disabled={running || ((!newPatient || !!effectivePid) && items.length === 0)} onClick={run}>
              {running
                ? "Working..."
                : (submitLabel ??
                  (newPatient && !effectivePid
                    ? items.length
                      ? `Create patient and add ${plural(items.length, "file")}`
                      : "Create patient"
                    : `Add ${plural(items.length, "file")}`))}
            </button>
            {running && (
              <span className="text-sm text-slate-500">
                {engine === "vertex" ? "Vertex AI takes about 5 to 15 seconds per file." : "Local OCR takes a few seconds per file."} Keep
                this page open.
              </span>
            )}
            {!running && started && <span className="text-sm text-slate-500">Failed files can be retried.</span>}
          </div>
        </>
      )}

      {finished && (
        <div className="space-y-4 rounded-lg border border-emerald-200 bg-emerald-50/50 p-4 dark:border-emerald-900 dark:bg-emerald-950/20">
          <p className="font-semibold text-emerald-900 dark:text-emerald-200">
            {justCreated ? "Patient record created." : "Records added."}{" "}
            {items.length > 0 &&
              `${plural(items.filter((i) => i.phase === "done").length, "file")} added${items.some((i) => i.phase === "error") ? `, ${items.filter((i) => i.phase === "error").length} failed` : ""}.`}
          </p>
          {finished.alerts.length > 0 ? (
            <div>
              <p className="text-sm font-medium">New alerts raised by these records</p>
              <ul className="mt-1 space-y-1">
                {finished.alerts.map((a) => (
                  <li key={a.alert_id} className="text-sm">
                    <SeverityBadge severity={a.severity} /> {readableDates(a.message)}
                  </li>
                ))}
              </ul>
            </div>
          ) : (
            <p className="text-sm text-slate-600 dark:text-slate-400">No new alerts from these records.</p>
          )}
          {items.some((i) => i.result?.status === "ok" && i.result.ocr) && (
            <p className="text-sm text-slate-700 dark:text-slate-300">
              OCR can be confidently wrong, especially on handwriting. Compare drug names and doses with the original
              using <strong>Review transcript</strong>.
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {onDone ? (
              <button type="button" className={btn.primary} onClick={onDone}>
                Done
              </button>
            ) : (
              <Link prefetch={false} href={`/patient?id=${encodeURIComponent(finished.pid)}`} className={btn.primary}>
                Open patient
              </Link>
            )}
            <button
              type="button"
              className={btn.secondary}
              onClick={() => {
                setItems([]);
                setFinished(null);
                setTitle("");
              }}
            >
              Add more files
            </button>
          </div>
        </div>
      )}
    </div>
  );
}
