"use client";

import Link from "next/link";
import { useState } from "react";
import { Uploader, type NewPatientFields } from "@/components/Uploader";
import { IconTile } from "@/components/icons";
import { Card, btn, cx } from "@/components/ui";
import { RequireUser } from "@/components/UserPicker";

const input =
  "mt-1 block w-full rounded-md border border-slate-300 bg-white px-3 py-2 text-base dark:border-slate-700 dark:bg-slate-900";

function AddPatient() {
  const [f, setF] = useState<NewPatientFields>({ name: "", age: "", sex: "", uhid: "" });
  const [created, setCreated] = useState<string | null>(null);
  const [touched, setTouched] = useState(false);
  const set = (k: keyof NewPatientFields) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setF((x) => ({ ...x, [k]: e.target.value }));

  const validate = () => {
    setTouched(true);
    if (!f.name.trim()) return "Enter the patient's name.";
    if (f.age && !/^\d{1,3}$/.test(f.age.trim())) return "Age must be a whole number of years.";
    if (f.age && Number(f.age) > 125) return "Age looks wrong.";
    return null;
  };

  return (
    <div className="mx-auto max-w-3xl px-4 py-6">
      <Link prefetch={false} href="/" className={btn.link}>
        &larr; All patients
      </Link>
      <h1 className="mt-1 text-2xl font-semibold">Add a patient</h1>
      <p className="mt-1 text-slate-600 dark:text-slate-400">
        Enter the basics, then add any records you have: photos of prescriptions, scanned discharge summaries, lab
        reports. CliniTrace reads them, extracts medicines, problems, allergies and results, and builds a summary
        where every line links back to the page it came from.
      </p>

      <Card className="mt-5 p-5">
        <h2 className="flex items-center gap-2.5 font-semibold">
          <IconTile name="user" tone="teal" size="sm" />
          1. Patient details
        </h2>
        {created ? (
          <p className="mt-2 text-sm">
            <span className="font-medium">{f.name}</span>
            {f.age && `, ${f.age} y`}
            {f.sex && `, ${f.sex === "M" ? "male" : f.sex === "F" ? "female" : "other"}`} (record {created})
          </p>
        ) : (
          <div className="mt-3 grid gap-4 sm:grid-cols-6">
            <label className="block text-sm sm:col-span-6">
              <span className="font-medium">Full name</span> <span className="text-red-600">*</span>
              <input
                value={f.name}
                onChange={set("name")}
                autoComplete="off"
                className={cx(input, touched && !f.name.trim() && "border-red-500")}
                placeholder="Use a made-up name for this prototype"
              />
            </label>
            <label className="block text-sm sm:col-span-2">
              <span className="font-medium">Age</span>
              <input value={f.age} onChange={set("age")} inputMode="numeric" className={input} placeholder="years" />
            </label>
            <label className="block text-sm sm:col-span-2">
              <span className="font-medium">Sex</span>
              <select value={f.sex} onChange={set("sex")} className={input}>
                <option value="">Not stated</option>
                <option value="F">Female</option>
                <option value="M">Male</option>
                <option value="O">Other</option>
              </select>
            </label>
            <label className="block text-sm sm:col-span-2">
              <span className="font-medium">UHID</span> <span className="text-slate-500">(optional)</span>
              <input value={f.uhid} onChange={set("uhid")} className={input} />
            </label>
          </div>
        )}
      </Card>

      <Card className="mt-4 p-5">
        <h2 className="mb-3 flex items-center gap-2.5 font-semibold">
          <IconTile name="upload" tone="indigo" size="sm" />
          2. Records
        </h2>
        <Uploader newPatient={f} validate={validate} onComplete={(pid) => setCreated(pid)} submitLabel={undefined} />
      </Card>
    </div>
  );
}

export default function AddPage() {
  return (
    <RequireUser permission="records:write">
      <AddPatient />
    </RequireUser>
  );
}
