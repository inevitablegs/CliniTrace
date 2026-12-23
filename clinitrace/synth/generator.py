"""Synthetic patient generator with ground truth by construction.

Every clinical statement is rendered from a structured event, so the gold labels
(facts + expected final state) are known exactly. Notes are written in Indian OPD
style: brand names (Glycomet), OD/BD/TDS, 1-0-1 dosing, K/C/O, Adv:, NKDA.

All names and records are SYNTHETIC. No real patient data is used.

Usage:
    python -m clinitrace.synth.generator --n 5 --seed 7 --out data/patients
"""

from __future__ import annotations

import argparse
import csv
import io
import json
import random
import shutil
from dataclasses import asdict, dataclass, field
from datetime import date, timedelta
from pathlib import Path
from typing import Any, Optional

FIRST_M = ["Ramesh", "Anil", "Suresh", "Prakash", "Vijay", "Mahesh", "Sanjay", "Rajesh", "Deepak", "Ashok"]
FIRST_F = ["Sunita", "Kavita", "Meena", "Lata", "Asha", "Rekha", "Anjali", "Shobha", "Pooja", "Vandana"]
SURNAMES = ["Patil", "Sharma", "Kulkarni", "Deshmukh", "Iyer", "Reddy", "Joshi", "Nair", "Gupta", "Shinde"]
DOCTORS = ["Dr. R. Kale (MD Medicine)", "Dr. S. Mehta (MD Medicine)", "Dr. A. Rao (DM Cardiology)",
           "Dr. P. Nadkarni (MD Medicine)"]

BRANDS = {
    "metformin": "Glycomet", "glimepiride": "Amaryl", "sitagliptin": "Istavel", "telmisartan": "Telma",
    "amlodipine": "Amlong", "atorvastatin": "Atorva", "aspirin": "Ecosprin", "clopidogrel": "Clopilet",
    "metoprolol": "Met XL", "levothyroxine": "Thyronorm", "pantoprazole": "Pantocid", "paracetamol": "Dolo",
    "aceclofenac": "Zerodol", "amoxicillin-clavulanate": "Augmentin", "azithromycin": "Azithral",
    "salbutamol": "Asthalin", "budesonide-formoterol": "Foracort", "montelukast": "Montair",
    "furosemide": "Lasix", "calcium-vitamin d3": "Shelcal", "cetirizine": "Cetzine",
    "insulin glargine": "Lantus", "rosuvastatin": "Rosuvas", "isosorbide mononitrate": "Monotrate",
}
GENERIC_SURFACE = {"amoxicillin-clavulanate": "Amoxicillin-clavulanate", "budesonide-formoterol": "Budesonide/formoterol",
                   "calcium-vitamin d3": "Calcium carbonate", "insulin glargine": "Insulin glargine"}
FORM = {"salbutamol": "Inh.", "budesonide-formoterol": "Inh.", "insulin glargine": "Inj."}
ALWAYS_BRAND = {"calcium-vitamin d3"}
FREQ_TEXT = {"OD": ["OD", "1-0-0", "once daily"], "BD": ["BD", "1-0-1", "twice daily"],
             "TDS": ["TDS", "1-1-1"], "HS": ["HS", "0-0-1", "at bedtime"], "SOS": ["SOS"]}
PROBLEM_SURFACE = {
    "type 2 diabetes mellitus": ["T2DM", "Type 2 DM", "DM type 2"], "hypertension": ["HTN", "Hypertension"],
    "dyslipidemia": ["Dyslipidemia"], "coronary artery disease": ["CAD"], "myocardial infarction": ["NSTEMI"],
    "hypothyroidism": ["Hypothyroidism"], "bronchial asthma": ["Bronchial asthma"],
    "chronic kidney disease": ["CKD stage 3"], "gerd": ["GERD"], "gastritis": ["Gastritis"],
    "osteoarthritis knee": ["OA knee"], "upper respiratory tract infection": ["URTI"],
    "tuberculosis": ["TB"], "hyperkalemia": ["Hyperkalemia"], "drug rash": ["Drug rash"],
    "vitamin d deficiency": ["Vitamin D deficiency"], "copd": ["COPD"], "stroke": ["CVA"],
}
LAB_UNIT = {"HbA1c": "%", "FBS": "mg/dL", "PPBS": "mg/dL", "serum creatinine": "mg/dL", "eGFR": "mL/min/1.73m2",
            "TSH": "mIU/L", "LDL cholesterol": "mg/dL", "total cholesterol": "mg/dL", "triglycerides": "mg/dL",
            "serum potassium": "mmol/L", "hemoglobin": "g/dL", "vitamin D": "ng/mL", "troponin I": "ng/mL"}
LAB_SURFACE = {"serum creatinine": "S. creatinine", "LDL cholesterol": "LDL", "total cholesterol": "Total cholesterol",
               "triglycerides": "TG", "serum potassium": "S. potassium", "hemoglobin": "Hb", "vitamin D": "Vit D",
               "troponin I": "Troponin I"}
TEST_RESULTS = {"HbA1c": ["HbA1c"], "FBS/PPBS": ["FBS", "PPBS"], "lipid profile": ["LDL cholesterol", "total cholesterol", "triglycerides"],
                "KFT": ["serum creatinine", "eGFR"], "TSH": ["TSH"], "serum electrolytes": ["serum potassium"],
                "2D echo": ["2D echo"], "vitamin D": ["vitamin D"], "CBC": ["hemoglobin"], "ECG": ["ECG"],
                "chest X-ray": ["chest X-ray"], "fundus examination": ["fundus examination"]}


def fmt_date(d: date, style: int) -> str:
    if style == 0:
        return d.strftime("%d/%m/%Y")
    if style == 1:
        return d.strftime("%d-%b-%Y")
    return d.strftime("%d %b %Y")


@dataclass
class GoldFact:
    type: str
    name: str
    doc_id: str
    date: Optional[str]
    assertion: str = "present"
    attrs: dict[str, Any] = field(default_factory=dict)
    line: str = ""


@dataclass
class MedS:
    dose: str
    unit: str
    freq: str
    status: str = "active"
    since: Optional[str] = None
    stopped_on: Optional[str] = None
    reason: str = ""
    end_date: Optional[str] = None  # fixed-duration courses


class NoteBuilder:
    def __init__(self, pb: "PatientBuilder", doc_id: str, d: date, kind: str, title: str, author: str):
        self.pb, self.doc_id, self.d, self.kind, self.title, self.author = pb, doc_id, d, kind, title, author
        self.lines: list[str] = []
        self.facts: list[GoldFact] = []
        self.iso = d.isoformat()

    # -- helpers -------------------------------------------------------------
    @property
    def rng(self) -> random.Random:
        return self.pb.rng

    def add(self, line: str = "") -> None:
        self.lines.append(line)

    def fact(self, type_: str, name: str, line: str, assertion: str = "present", **attrs: Any) -> None:
        self.facts.append(GoldFact(type_, name, self.doc_id, self.iso, assertion, attrs, line))

    def header(self) -> None:
        p = self.pb
        self.add(self.title.upper())
        self.add(f"Patient: {p.name} (SYNTHETIC)    Age/Sex: {p.age}/{p.sex}    UHID: {p.uhid}")
        self.add(f"Date: {fmt_date(self.d, p.date_style)}")
        self.add(f"Consultant: {self.author}")
        self.add("")
        self.fact("encounter", self.kind, self.lines[2], provider=self.author)

    def section(self, title: str) -> None:
        if self.lines and self.lines[-1] != "":
            self.add("")
        self.add(f"{title}:")

    # -- clinical content ----------------------------------------------------
    def psurf(self, problem: str) -> str:
        return self.pb.problem_surface.setdefault(problem, self.rng.choice(PROBLEM_SURFACE[problem]))

    def kco(self, problems: list[tuple[str, str]]) -> None:
        parts = [f"{self.psurf(p)} ({dur})" if dur else self.psurf(p) for p, dur in problems]
        line = "K/C/O " + ", ".join(parts) + "."
        self.add(line)
        for p, _ in problems:
            self.fact("problem", p, line)
            self.pb.problem_seen(p, self.iso)

    def past_history(self, problem: str, text: str) -> None:
        line = f"Past history: {text}"
        self.add(line)
        self.fact("problem", problem, line, assertion="historical")
        self.pb.problems.setdefault(problem, {"status": "historical", "first": self.iso})

    def diagnosis(self, items: list[tuple[str, str]]) -> None:
        self.section(self.rng.choice(["Diagnosis", "Impression", "Assessment"]))
        for i, (p, qual) in enumerate(items, 1):
            line = f"{i}. {self.psurf(p)}{(' - ' + qual) if qual else ''}"
            self.add(line)
            if qual == "resolved":
                self.fact("problem", p, line, status="resolved")
                self.pb.problems.setdefault(p, {"first": self.iso})["status"] = "resolved"
            else:
                self.fact("problem", p, line)
                self.pb.problem_seen(p, self.iso)

    def negated(self, problems: list[str], lead: str = "No h/o") -> None:
        surf = [self.rng.choice(PROBLEM_SURFACE[p]) for p in problems]
        line = f"{lead} {', '.join(surf[:-1]) + ' or ' + surf[-1] if len(surf) > 1 else surf[0]}."
        self.add(line)
        for p in problems:
            self.fact("problem", p, line, assertion="negated")

    def family(self, rel: str, problem: str) -> None:
        line = f"Family history: {rel} - {self.rng.choice(PROBLEM_SURFACE[problem])}."
        self.add(line)
        self.fact("problem", problem, line, assertion="family", relation=rel.lower())

    def allergy(self, substance: str, surface: str, reaction: str) -> None:
        line = f"Allergies: {surface} ({reaction})"
        self.add(line)
        self.fact("allergy", substance, line, reaction=reaction)
        self.pb.allergies[substance] = reaction

    def nkda(self) -> None:
        line = self.rng.choice(["Allergies: NKDA", "Allergies: No known drug allergies", "Drug allergy: Nil known"])
        self.add(line)
        self.fact("allergy", "no known drug allergies", line, none=True)
        self.pb.allergy_documented = True

    def social(self, status: str) -> None:
        text = {"current": "Smoker - 10 cigarettes/day", "former": "Ex-smoker, quit 5 years ago",
                "never": self.rng.choice(["Non-smoker", "Never smoker"])}[status]
        line = f"Personal history: {text}. Alcohol: occasional."
        self.add(line)
        self.fact("social", "smoking status", line, value=status)
        self.pb.smoking = status

    def vitals(self, sbp: int, dbp: int, pulse: int) -> None:
        line = f"BP: {sbp}/{dbp} mmHg, Pulse: {pulse}/min, SpO2: 98% on room air"
        self.add(line)
        self.fact("vital", "blood pressure", line, value=f"{sbp}/{dbp}", unit="mmHg")

    def lab(self, name: str, value: Any, prefix: str = "") -> None:
        unit = LAB_UNIT.get(name, "")
        line = f"{prefix}{LAB_SURFACE.get(name, name)}: {value} {unit}".rstrip()
        self.add(line)
        self.fact("lab", name, line, value=str(value), unit=unit)
        self.pb.lab_resulted(name, self.iso)

    def result(self, test: str, text: str) -> None:
        label = {"2D echo": "2D Echo", "ECG": "ECG", "chest X-ray": "Chest X-ray", "fundus examination": "Fundus examination"}[test]
        line = f"{label}: {text}"
        self.add(line)
        self.fact("procedure", test, line, result=text)
        self.pb.lab_resulted(test, self.iso)

    def advise(self, tests: list[str]) -> None:
        surf = {"FBS/PPBS": "FBS/PPBS", "KFT": "KFT", "2D echo": "2D Echo", "serum electrolytes": "S. electrolytes",
                "vitamin D": "Vit D level"}
        line = self.rng.choice(["Adv: ", "Investigations advised: ", "Advised: "]) + ", ".join(surf.get(t, t) for t in tests)
        self.add(line)
        for t in tests:
            self.fact("test_order", t, line)
            self.pb.ordered(t, self.iso)

    def _med_text(self, generic: str, dose: str, unit: str, freq: str, duration: str = "", qty: str = "") -> tuple[str, str, str]:
        """Returns (form, name, rest) so callers can place verbs between them."""
        use_brand = generic in ALWAYS_BRAND or self.pb.brand_pref.setdefault(generic, self.rng.random() < 0.7)
        name = BRANDS[generic] if use_brand else GENERIC_SURFACE.get(generic, generic.capitalize())
        form = FORM.get(generic, self.rng.choice(["Tab.", "Tab.", "T."]))
        ftxt = self.rng.choice(FREQ_TEXT[freq]) if freq else ""
        dose_txt = f"{dose} {unit}" if dose else ""
        if qty:
            dose_txt += f" {qty}"
        rest = " ".join(b for b in [dose_txt, ftxt] if b)
        if duration:
            rest += f" x {duration}"
        return form, name, rest

    def med(self, generic: str, action: str, dose: str = "", unit: str = "mg", freq: str = "", reason: str = "",
            duration_days: int = 0, qty: str = "", numbered: Optional[int] = None) -> None:
        duration = f"{duration_days} days" if duration_days else ""
        st = self.pb.meds.get(generic)
        if action == "stop":
            form = FORM.get(generic, "Tab.")
            nm = BRANDS[generic] if self.pb.brand_pref.get(generic, True) or generic in ALWAYS_BRAND else generic.capitalize()
            rsn = ""
            if reason:
                rsn = self.rng.choice([f" ({reason})", f" due to {reason}", f" in view of {reason}"])
            line = self.rng.choice([f"Stop {form} {nm}{rsn}", f"{form} {nm} discontinued{rsn}", f"Discontinue {form} {nm}{rsn}"])
            self.add(line)
            self.fact("medication", generic, line, action="stop", reason=reason)
            if st:
                st.status, st.stopped_on, st.reason = "stopped", self.iso, reason
            return
        form, nm, rest = self._med_text(generic, dose, unit, freq, duration, qty)
        txt = " ".join(b for b in [form, nm, rest] if b)
        if action == "start":
            line = self.rng.choice([f"Start {txt}", f"Add {txt}", f"{txt} (new)"])
        elif action == "continue":
            line = self.rng.choice([f"Continue {txt}", f"{txt} - continue", txt])
        elif action == "change":
            up = st is not None and st.dose and dose and float(dose) > float(st.dose)
            verb = "Increase" if up else "Reduce"
            line = self.rng.choice([f"{verb} {form} {nm} to {rest}", f"{form} {nm} dose {'increased' if up else 'reduced'} to {rest}"])
        elif action == "current":  # listed under "Current medications" / plain Rx line
            line = txt
        else:
            raise ValueError(action)
        if numbered is not None:
            line = f"{numbered}. {line}"
        self.add(line)
        gold_action = {"current": "continue"}.get(action, action)
        attrs: dict[str, Any] = {"action": gold_action, "dose": dose, "unit": unit if dose else "", "frequency": freq}
        if duration_days:
            attrs["duration_days"] = duration_days
        self.fact("medication", generic, line, **attrs)
        if action in ("start", "continue", "current", "change"):
            since = st.since if (st and st.status == "active") else self.iso
            end = (self.d + timedelta(days=duration_days)).isoformat() if duration_days else None
            self.pb.meds[generic] = MedS(dose, unit if dose else "", freq, "active", since, end_date=end)

    def plain(self, text: str) -> None:
        self.add(text)

    def render(self) -> str:
        return "\n".join(self.lines).rstrip() + "\n"


NOISE_WORDS = sorted({w for b in BRANDS.values() for w in [b] if len(b) >= 6} |
                     {g.capitalize() for g in BRANDS if " " not in g and "-" not in g and len(g) >= 6}, key=len, reverse=True)


def noisy_line(line: str, rng: random.Random, rate: float) -> str:
    """Realistic documentation noise: typos in drug names, lowercase, 500mg, b.d., dropped periods."""
    import re as _re
    if rate <= 0 or rng.random() >= rate or line.isupper() or line.startswith(("Patient:", "Date:", "Consultant:")):
        return line
    options = []
    words = [w for w in NOISE_WORDS if w in line]
    if words:
        options.append("typo")
    if _re.search(r"\d (mg|mcg)\b", line):
        options.append("squash")
    if _re.search(r" (BD|OD|TDS)\b", line):
        options.append("dotted")
    options += ["lower", "period"]
    kind = rng.choice(options)
    if kind == "typo":
        w = words[0]
        i = rng.randint(1, len(w) - 3)
        return line.replace(w, w[:i] + w[i + 1] + w[i] + w[i + 2:], 1)
    if kind == "squash":
        return _re.sub(r"(\d) (mg|mcg)\b", r"\1\2", line)
    if kind == "dotted":
        return _re.sub(r" (BD|OD|TDS)\b", lambda m: " " + ".".join(m.group(1).lower()) + ".", line)
    if kind == "lower":
        return line.lower()
    return line.rstrip(".")


class PatientBuilder:
    def __init__(self, pid: str, rng: random.Random, archetype: str, noise: float = 0.0, noise_seed: int = 0):
        self.pid, self.rng, self.archetype = pid, rng, archetype
        self.noise, self.noise_rng = noise, random.Random(noise_seed)
        self.sex = rng.choice(["M", "F"])
        first = rng.choice(FIRST_M if self.sex == "M" else FIRST_F)
        self.name = f"{first} {rng.choice(SURNAMES)}"
        self.age = rng.randint(42, 72)
        self.uhid = f"CT-{rng.randint(10000, 99999)}"
        self.date_style = rng.randint(0, 2)
        self.doctor = rng.choice(DOCTORS)
        self.docs: list[dict[str, Any]] = []
        self.facts: list[GoldFact] = []
        self.meds: dict[str, MedS] = {}
        self.problems: dict[str, dict[str, Any]] = {}
        self.allergies: dict[str, str] = {}
        self.allergy_documented = False
        self.smoking: Optional[str] = None
        self.orders: dict[str, str] = {}  # test -> date ordered (pending until resulted later)
        self.brand_pref: dict[str, bool] = {}
        self.problem_surface: dict[str, str] = {}
        self.lab_rows: list[dict[str, str]] = []
        self.planted: list[dict[str, str]] = []  # planted traps and the alert each should raise

    def plant(self, rule: str, subject: str, text: str) -> None:
        self.planted.append({"rule": rule, "subject": subject, "text": text})

    def problem_seen(self, p: str, iso: str) -> None:
        d = self.problems.setdefault(p, {"status": "active", "first": iso})
        d["status"] = "active"
        d["last"] = iso

    def ordered(self, test: str, iso: str) -> None:
        self.orders[test] = iso

    def lab_resulted(self, name: str, iso: str) -> None:
        for t, res in TEST_RESULTS.items():
            if name in res and t in self.orders and self.orders[t] <= iso:
                del self.orders[t]

    def note(self, k: int, d: date, kind: str = "note", title: str = "OPD Consultation Note", author: str = "") -> NoteBuilder:
        nb = NoteBuilder(self, f"{self.pid}-N{k}", d, kind, title, author or self.doctor)
        nb.header()
        return nb

    def commit(self, nb: NoteBuilder) -> None:
        if self.noise > 0:
            mapping = {}
            new_lines = []
            for ln in nb.lines:
                nl = mapping.setdefault(ln, noisy_line(ln, self.noise_rng, self.noise))
                new_lines.append(nl)
            nb.lines = new_lines
            for f in nb.facts:
                f.line = mapping.get(f.line, f.line)
        self.docs.append({"doc_id": nb.doc_id, "kind": nb.kind, "title": nb.title, "date": nb.iso,
                          "author": nb.author, "file": f"notes/{nb.doc_id}.txt", "text": nb.render()})
        self.facts.extend(nb.facts)

    def csv_lab(self, d: date, name: str, value: Any) -> None:
        self.lab_rows.append({"date": d.isoformat(), "test": LAB_SURFACE.get(name, name), "value": str(value),
                              "unit": LAB_UNIT.get(name, ""), "canonical": name})
        self.lab_resulted(name, d.isoformat())

    def resolve_course_status(self, as_of: str) -> None:
        for m in self.meds.values():
            if m.status == "active" and m.end_date and m.end_date <= as_of:
                m.status = "completed"


# ---------------------------------------------------------------------------
# Archetypes: each writes 3-4 documents with planted traps.
# ---------------------------------------------------------------------------

def arch_diabetes_htn(pb: PatientBuilder, d0: date) -> None:
    r = pb.rng
    hba1c1 = round(r.uniform(8.2, 9.6), 1)
    n = pb.note(1, d0)
    n.section("Complaints"); n.plain("Routine follow-up. Increased thirst for 2 months.")
    n.section("History"); n.kco([("type 2 diabetes mellitus", f"since {r.randint(3, 9)} yrs"), ("hypertension", f"since {r.randint(1, 4)} yrs")])
    n.negated(["tuberculosis", "bronchial asthma"]); n.family("Father", "coronary artery disease")
    n.nkda(); n.social("current")
    n.section("Examination"); n.vitals(r.randint(146, 160), r.randint(90, 98), r.randint(76, 90))
    n.section("Investigations"); n.lab("HbA1c", hba1c1); n.lab("FBS", r.randint(160, 190))
    n.diagnosis([("type 2 diabetes mellitus", "uncontrolled"), ("hypertension", "")])
    n.section("Rx")
    n.med("metformin", "continue", "500", "mg", "BD", numbered=1)
    n.med("telmisartan", "start", "40", "mg", "OD", numbered=2)
    n.advise(["lipid profile", "KFT"])
    n.plain("Review after 6 weeks with reports.")
    pb.commit(n)

    d1 = d0 + timedelta(days=r.randint(40, 50))
    pb.csv_lab(d1 - timedelta(days=2), "LDL cholesterol", r.randint(150, 175))
    pb.csv_lab(d1 - timedelta(days=2), "total cholesterol", r.randint(220, 250))
    pb.csv_lab(d1 - timedelta(days=2), "triglycerides", r.randint(180, 230))
    pb.csv_lab(d1 - timedelta(days=2), "serum creatinine", 0.9)
    pb.csv_lab(d1 - timedelta(days=2), "eGFR", r.randint(88, 98))
    n = pb.note(2, d1, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Came with reports. No fresh complaints.")
    n.section("Examination"); n.vitals(r.randint(132, 138), r.randint(82, 86), r.randint(72, 84))
    n.plain("Lipid profile and KFT reviewed (see lab report).")
    n.diagnosis([("type 2 diabetes mellitus", ""), ("hypertension", "better controlled"), ("dyslipidemia", "new")])
    n.section("Rx")
    n.med("metformin", "change", "1000", "mg", "BD")
    n.med("telmisartan", "continue", "40", "mg", "OD")
    n.med("atorvastatin", "start", "10", "mg", "HS")
    n.plain("Counselled on smoking cessation.")
    n.advise(["HbA1c"])  # PLANTED: never resulted -> pending test alert
    pb.plant("pending_test", "HbA1c", "HbA1c ordered at follow-up, no result in record (pending-test alert)")
    pb.commit(n)

    d2 = d1 + timedelta(days=r.randint(60, 80))
    n = pb.note(3, d2, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Mild epigastric discomfort. Did not get HbA1c done.")
    n.section("Examination"); n.vitals(r.randint(128, 136), r.randint(80, 86), r.randint(70, 80))
    n.diagnosis([("type 2 diabetes mellitus", ""), ("hypertension", ""), ("dyslipidemia", ""), ("gastritis", "")])
    n.section("Rx")
    n.med("metformin", "continue", "1000", "mg", "BD", numbered=1)
    n.med("telmisartan", "continue", "40", "mg", "OD", numbered=2)
    n.med("atorvastatin", "continue", "10", "mg", "HS", numbered=3)
    n.med("pantoprazole", "start", "40", "mg", "OD", numbered=4)
    n.advise(["HbA1c"])
    pb.commit(n)


def arch_cad(pb: PatientBuilder, d0: date) -> None:
    r = pb.rng
    # Structured source from a previous hospital: penicillin allergy (FHIR bundle).
    pb.fhir_allergy = ("penicillin", "Penicillin", "urticaria", (d0 - timedelta(days=400)).isoformat())
    pb.allergies["penicillin"] = "urticaria"
    pb.allergy_documented = True
    pb.facts.append(GoldFact("allergy", "penicillin", f"{pb.pid}-FHIR", pb.fhir_allergy[3], "present", {"reaction": "urticaria"}, "AllergyIntolerance: Penicillin"))
    n = pb.note(1, d0, kind="discharge_summary", title="Discharge Summary", author="Dr. A. Rao (DM Cardiology)")
    n.section("Diagnosis")
    n.plain("1. Acute coronary syndrome - NSTEMI (anterior wall)")
    n.fact("problem", "myocardial infarction", "1. Acute coronary syndrome - NSTEMI (anterior wall)"); pb.problem_seen("myocardial infarction", n.iso)
    n.plain("2. Coronary artery disease - single vessel (LAD)")
    n.fact("problem", "coronary artery disease", "2. Coronary artery disease - single vessel (LAD)"); pb.problem_seen("coronary artery disease", n.iso)
    n.plain(f"3. {n.psurf('type 2 diabetes mellitus')}")
    n.fact("problem", "type 2 diabetes mellitus", f"3. {n.psurf('type 2 diabetes mellitus')}"); pb.problem_seen("type 2 diabetes mellitus", n.iso)
    n.section("Course in hospital")
    n.plain("Admitted with retrosternal chest pain for 2 hours. Troponin I was raised. PTCA with stent to LAD done.")
    n.lab("troponin I", round(r.uniform(1.2, 3.5), 2))
    n.result("2D echo", f"EF {r.choice([40, 45])}%, hypokinesia of LAD territory")
    n.negated(["stroke", "chronic kidney disease"], lead="No history of")
    n.social("former")
    n.section("Discharge medications")
    n.med("aspirin", "start", "75", "mg", "OD", numbered=1)
    n.med("clopidogrel", "start", "75", "mg", "OD", numbered=2)
    n.med("atorvastatin", "start", "80", "mg", "HS", numbered=3)
    n.med("metoprolol", "start", "25", "mg", "OD", numbered=4)
    n.med("metformin", "continue", "500", "mg", "BD", numbered=5)
    n.med("pantoprazole", "start", "40", "mg", "OD", numbered=6)
    n.advise(["lipid profile"])
    n.plain("Follow up in cardiology OPD after 2 weeks.")
    pb.commit(n)

    d1 = d0 + timedelta(days=r.randint(14, 20))
    pb.csv_lab(d1 - timedelta(days=1), "LDL cholesterol", r.randint(85, 98))
    n = pb.note(2, d1, title="Cardiology OPD Note", author="Dr. A. Rao (DM Cardiology)")
    n.section("Complaints"); n.plain("No chest pain. Mild cough and sore throat for 3 days, low grade fever.")
    n.section("Examination"); n.vitals(r.randint(118, 128), r.randint(72, 80), r.randint(62, 70))
    n.diagnosis([("coronary artery disease", "post PTCA"), ("upper respiratory tract infection", "")])
    n.section("Rx")
    n.med("aspirin", "continue", "75", "mg", "OD")
    n.med("clopidogrel", "continue", "75", "mg", "OD")
    n.med("atorvastatin", "change", "40", "mg", "HS")
    n.med("metoprolol", "continue", "25", "mg", "OD")
    # PLANTED: amoxicillin-clavulanate prescribed despite penicillin allergy recorded in FHIR source.
    n.med("amoxicillin-clavulanate", "start", "625", "mg", "BD", duration_days=5)
    pb.plant("allergy_drug_conflict", "amoxicillin-clavulanate", "Augmentin (penicillin class) prescribed although penicillin allergy is recorded (allergy-conflict alert)")
    n.advise(["2D echo"])  # PLANTED: repeat echo pending
    pb.plant("pending_test", "2D echo", "Repeat 2D echo ordered, no result (pending-test alert)")
    pb.commit(n)

    d2 = d1 + timedelta(days=r.randint(45, 60))
    n = pb.note(3, d2, title="Cardiology OPD Note", author="Dr. A. Rao (DM Cardiology)")
    n.section("Complaints"); n.plain("Occasional exertional chest tightness.")
    n.section("Examination"); n.vitals(r.randint(116, 126), r.randint(70, 78), r.randint(60, 68))
    n.diagnosis([("coronary artery disease", ""), ("type 2 diabetes mellitus", "")])
    n.section("Rx")
    n.med("aspirin", "continue", "75", "mg", "OD", numbered=1)
    n.med("clopidogrel", "continue", "75", "mg", "OD", numbered=2)
    n.med("atorvastatin", "continue", "40", "mg", "HS", numbered=3)
    n.med("metoprolol", "change", "50", "mg", "OD", numbered=4)
    n.med("metformin", "continue", "500", "mg", "BD", numbered=5)
    n.med("isosorbide mononitrate", "start", "30", "mg", "OD", numbered=6)
    n.med("pantoprazole", "stop", reason="symptoms settled")
    pb.commit(n)


def arch_thyroid_oa(pb: PatientBuilder, d0: date) -> None:
    r = pb.rng
    n = pb.note(1, d0)
    n.section("Complaints"); n.plain("Bilateral knee pain for 6 months, worse on climbing stairs. Fatigue.")
    n.section("History"); n.kco([("hypothyroidism", f"since {r.randint(2, 8)} yrs")])
    n.negated(["type 2 diabetes mellitus", "hypertension"])
    # PLANTED: no allergy line, no smoking line anywhere -> missing-info alerts
    pb.plant("allergy_status_missing", "", "Allergy status never documented (missing-info alert)")
    pb.plant("smoking_status_missing", "", "Smoking status never documented (missing-info alert)")
    n.section("Examination"); n.vitals(r.randint(124, 134), r.randint(78, 84), r.randint(66, 78)); n.plain("Crepitus both knees.")
    n.section("Investigations"); n.lab("TSH", round(r.uniform(7.5, 9.5), 1))
    n.diagnosis([("hypothyroidism", "inadequately replaced"), ("osteoarthritis knee", "bilateral")])
    n.section("Rx")
    pb.meds["levothyroxine"] = MedS("50", "mcg", "OD", "active", (d0 - timedelta(days=700)).isoformat())
    n.med("levothyroxine", "change", "75", "mcg", "OD", numbered=1)
    n.med("aceclofenac", "start", "100", "mg", "BD", duration_days=0, numbered=2)
    n.med("paracetamol", "start", "650", "mg", "SOS", numbered=3)
    n.med("calcium-vitamin d3", "start", "", "", "OD", numbered=4)  # PLANTED: no dose
    pb.plant("med_dose_missing", "calcium-vitamin d3", "Shelcal prescribed without a dose (incomplete-medication alert)")
    n.advise(["TSH", "vitamin D"])
    pb.commit(n)

    d1 = d0 + timedelta(days=r.randint(42, 56))
    pb.csv_lab(d1 - timedelta(days=3), "TSH", round(r.uniform(2.0, 3.5), 1))
    pb.csv_lab(d1 - timedelta(days=3), "vitamin D", r.randint(11, 18))
    n = pb.note(2, d1, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Burning epigastric pain for 2 weeks. Knee pain better.")
    n.diagnosis([("hypothyroidism", "now euthyroid"), ("osteoarthritis knee", ""), ("gastritis", "NSAID related"), ("vitamin d deficiency", "")])
    n.section("Rx")
    n.med("aceclofenac", "stop", reason="gastritis")
    n.med("levothyroxine", "continue", "75", "mcg", "OD")
    n.med("pantoprazole", "start", "40", "mg", "OD")
    n.med("calcium-vitamin d3", "continue", "500", "mg", "OD")
    n.plain("Physiotherapy for knees advised.")
    pb.commit(n)

    d2 = d1 + timedelta(days=r.randint(60, 90))
    n = pb.note(3, d2, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Knee pain controlled. Gastric symptoms resolved.")
    n.diagnosis([("hypothyroidism", ""), ("osteoarthritis knee", ""), ("gastritis", "resolved")])
    n.section("Rx")
    n.med("levothyroxine", "continue", "75", "mcg", "OD", numbered=1)
    n.med("paracetamol", "continue", "650", "mg", "SOS", numbered=2)
    n.med("calcium-vitamin d3", "continue", "500", "mg", "OD", numbered=3)
    n.med("pantoprazole", "stop", reason="symptoms resolved")
    pb.commit(n)


def arch_asthma(pb: PatientBuilder, d0: date) -> None:
    r = pb.rng
    n = pb.note(1, d0)
    n.section("Complaints"); n.plain("Fever, cough with sputum and wheeze for 4 days.")
    n.section("History"); n.kco([("bronchial asthma", "since childhood")])
    n.negated(["tuberculosis"], lead="No past h/o"); n.family("Mother", "bronchial asthma")
    n.nkda(); n.social("never")
    n.section("Examination"); n.vitals(r.randint(116, 126), r.randint(74, 80), r.randint(92, 104)); n.plain("Bilateral wheeze.")
    n.diagnosis([("bronchial asthma", "acute exacerbation"), ("upper respiratory tract infection", "")])
    n.section("Rx")
    n.med("budesonide-formoterol", "continue", "200", "mcg", "BD", qty="2 puffs", numbered=1)
    n.med("salbutamol", "start", "100", "mcg", "SOS", qty="2 puffs", numbered=2)
    n.med("montelukast", "start", "10", "mg", "HS", numbered=3)
    n.med("amoxicillin-clavulanate", "start", "625", "mg", "BD", duration_days=5, numbered=4)
    n.advise(["chest X-ray", "CBC"])
    pb.commit(n)

    d1 = d0 + timedelta(days=r.randint(6, 9))
    pb.csv_lab(d1 - timedelta(days=1), "hemoglobin", round(r.uniform(12.5, 14.0), 1))
    n = pb.note(2, d1, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Itchy red rash over trunk from day 3 of antibiotic. Cough improving.")
    n.section("Investigations"); n.result("chest X-ray", "No consolidation")
    n.section("History")
    pb.allergy_documented = True
    n.allergy("amoxicillin-clavulanate", "Amoxicillin-clavulanate (Augmentin)", "urticarial rash")
    pb.plant("nkda_then_allergy", "amoxicillin-clavulanate", "NKDA at first visit, then Augmentin rash documented (record contradiction alert)")
    n.diagnosis([("drug rash", "amoxicillin-clavulanate"), ("bronchial asthma", "improving")])
    n.section("Rx")
    n.med("amoxicillin-clavulanate", "stop", reason="drug rash")
    n.med("azithromycin", "start", "500", "mg", "OD", duration_days=3)
    n.med("cetirizine", "start", "10", "mg", "HS", duration_days=5)
    n.med("budesonide-formoterol", "continue", "200", "mcg", "BD", qty="2 puffs")
    n.med("montelukast", "continue", "10", "mg", "HS")
    pb.commit(n)

    d2 = d1 + timedelta(days=r.randint(30, 45))
    n = pb.note(3, d2, title="OPD Follow-up Note")
    n.section("Complaints"); n.plain("Asthma well controlled. Rash resolved. Night symptoms once a week.")
    n.diagnosis([("bronchial asthma", "partly controlled"), ("drug rash", "resolved"), ("upper respiratory tract infection", "resolved")])
    n.section("Rx")
    n.med("budesonide-formoterol", "continue", "200", "mcg", "BD", qty="2 puffs", numbered=1)
    n.med("salbutamol", "continue", "100", "mcg", "SOS", qty="2 puffs", numbered=2)
    n.med("montelukast", "continue", "10", "mg", "HS", numbered=3)
    n.plain("Inhaler technique reviewed.")
    pb.commit(n)


def arch_ckd(pb: PatientBuilder, d0: date) -> None:
    r = pb.rng
    egfr = r.randint(34, 42)
    n = pb.note(1, d0)
    n.section("Complaints"); n.plain("Pedal oedema for 1 month. Reduced urine output.")
    n.section("History"); n.kco([("type 2 diabetes mellitus", f"since {r.randint(10, 15)} yrs"), ("hypertension", f"since {r.randint(6, 10)} yrs")])
    n.past_history("tuberculosis", "Pulmonary TB treated in 2015, completed ATT.")
    n.nkda(); n.social("never")
    n.section("Examination"); n.vitals(r.randint(150, 164), r.randint(90, 96), r.randint(74, 86))
    n.section("Investigations")
    n.lab("serum creatinine", round(r.uniform(1.7, 2.1), 1)); n.lab("eGFR", egfr); n.lab("HbA1c", round(r.uniform(7.4, 8.0), 1))
    n.diagnosis([("chronic kidney disease", "diabetic nephropathy"), ("type 2 diabetes mellitus", ""), ("hypertension", "")])
    n.section("Rx")
    n.med("metformin", "stop", reason=f"eGFR {egfr}")
    n.med("sitagliptin", "start", "50", "mg", "OD")
    n.med("telmisartan", "continue", "40", "mg", "OD")
    n.med("amlodipine", "start", "5", "mg", "OD")
    n.med("furosemide", "start", "20", "mg", "OD")
    n.plain("Avoid NSAIDs. Low salt diet.")
    n.advise(["serum electrolytes", "fundus examination"])
    pb.meds.setdefault("metformin", MedS("500", "mg", "BD", "stopped", None, n.iso, f"eGFR {egfr}"))
    pb.plant("pending_test", "fundus examination", "Fundus examination advised, no result (pending-test alert)")
    pb.commit(n)

    d1 = d0 + timedelta(days=r.randint(10, 15))
    k = round(r.uniform(5.7, 6.0), 1)
    pb.csv_lab(d1 - timedelta(days=1), "serum potassium", k)
    n = pb.note(2, d1, title="Nephrology OPD Note", author="Dr. P. Nadkarni (MD Medicine)")
    n.section("Complaints"); n.plain("Oedema reduced. Generalised weakness.")
    n.section("Investigations"); n.lab("serum potassium", k)
    pb.plant("hyperkalemia_on_raas", "telmisartan", f"Potassium {k} while on telmisartan (hyperkalemia + ARB alert)")
    n.diagnosis([("chronic kidney disease", ""), ("hyperkalemia", "mild"), ("hypertension", "")])
    n.section("Rx")
    n.med("telmisartan", "continue", "40", "mg", "OD")
    n.med("sitagliptin", "continue", "50", "mg", "OD")
    n.med("amlodipine", "change", "10", "mg", "OD")
    n.med("furosemide", "continue", "20", "mg", "OD")
    n.plain("Low potassium diet explained. Repeat electrolytes in 1 week.")
    n.advise(["serum electrolytes"])
    pb.commit(n)

    d2 = d1 + timedelta(days=r.randint(8, 12))
    pb.csv_lab(d2, "serum potassium", round(r.uniform(4.8, 5.2), 1))
    n = pb.note(3, d2 + timedelta(days=1), title="Nephrology OPD Note", author="Dr. P. Nadkarni (MD Medicine)")
    n.section("Complaints"); n.plain("Feels better.")
    n.section("Examination"); n.vitals(r.randint(134, 142), r.randint(84, 88), r.randint(72, 80))
    n.plain("Potassium improved on repeat (see lab report).")
    n.diagnosis([("chronic kidney disease", ""), ("type 2 diabetes mellitus", ""), ("hypertension", ""), ("hyperkalemia", "resolved")])
    n.section("Rx")
    n.med("telmisartan", "continue", "40", "mg", "OD", numbered=1)
    n.med("sitagliptin", "continue", "50", "mg", "OD", numbered=2)
    n.med("amlodipine", "continue", "10", "mg", "OD", numbered=3)
    n.med("furosemide", "continue", "20", "mg", "OD", numbered=4)
    pb.commit(n)


ARCHETYPES = [arch_diabetes_htn, arch_cad, arch_thyroid_oa, arch_asthma, arch_ckd]


def fhir_bundle(pb: PatientBuilder) -> Optional[dict[str, Any]]:
    fa = getattr(pb, "fhir_allergy", None)
    if not fa:
        return None
    code, display, reaction, recorded = fa
    return {"resourceType": "Bundle", "type": "collection", "entry": [
        {"resource": {"resourceType": "Patient", "id": pb.pid, "name": [{"text": pb.name + " (SYNTHETIC)"}], "gender": "male" if pb.sex == "M" else "female"}},
        {"resource": {"resourceType": "AllergyIntolerance", "id": f"{pb.pid}-alg1",
                      "clinicalStatus": {"coding": [{"code": "active"}]},
                      "code": {"text": display}, "recordedDate": recorded,
                      "reaction": [{"manifestation": [{"text": reaction}]}],
                      "note": [{"text": "Imported from previous hospital record"}]}},
    ]}


def expected_state(pb: PatientBuilder) -> dict[str, Any]:
    last = max(d["date"] for d in pb.docs)
    pb.resolve_course_status(last)
    meds = {g: {"status": m.status, "dose": m.dose, "unit": m.unit, "frequency": m.freq, "stopped_on": m.stopped_on, "reason": m.reason}
            for g, m in sorted(pb.meds.items())}
    missing = []
    if not pb.allergy_documented:
        missing.append("allergy status")
    if pb.smoking is None:
        missing.append("smoking status")
    return {
        "as_of": last,
        "medications": meds,
        "active_medications": sorted(g for g, m in pb.meds.items() if m.status == "active"),
        "problems": {p: v["status"] for p, v in sorted(pb.problems.items())},
        "active_problems": sorted(p for p, v in pb.problems.items() if v["status"] == "active"),
        "allergies": dict(sorted(pb.allergies.items())),
        "allergy_documented": pb.allergy_documented,
        "smoking_status": pb.smoking,
        "pending_tests": sorted(pb.orders),
        "missing_info": missing,
        "planted": pb.planted,
    }


def generate(n: int, seed: int, out: Path, start: date = date(2026, 3, 2), noise: float = 0.0) -> list[str]:
    out.mkdir(parents=True, exist_ok=True)
    pids = []
    for i in range(n):
        rng = random.Random(seed * 1000 + i)
        arch = ARCHETYPES[i % len(ARCHETYPES)]
        pid = f"P{i + 1:03d}"
        pb = PatientBuilder(pid, rng, arch.__name__.removeprefix("arch_"), noise=noise, noise_seed=seed * 7919 + i)
        d0 = start + timedelta(days=rng.randint(0, 120))
        arch(pb, d0)
        pdir = out / pid
        if pdir.exists():
            shutil.rmtree(pdir)
        (pdir / "notes").mkdir(parents=True)
        for d in pb.docs:
            (pdir / d["file"]).write_text(d["text"], encoding="utf-8")
        docs_meta = [{k: v for k, v in d.items() if k != "text"} for d in pb.docs]
        if pb.lab_rows:
            buf = io.StringIO()
            w = csv.DictWriter(buf, fieldnames=["date", "test", "value", "unit"], lineterminator="\n")
            w.writeheader()
            for row in sorted(pb.lab_rows, key=lambda x: x["date"]):
                w.writerow({k: row[k] for k in ("date", "test", "value", "unit")})
                pb.facts.append(GoldFact("lab", row["canonical"], f"{pid}-LABS", row["date"], "present",
                                         {"value": row["value"], "unit": row["unit"]}, f"{row['date']},{row['test']},{row['value']},{row['unit']}"))
            (pdir / "labs.csv").write_text(buf.getvalue(), encoding="utf-8")
            docs_meta.append({"doc_id": f"{pid}-LABS", "kind": "csv", "title": "Lab results", "file": "labs.csv"})
        fb = fhir_bundle(pb)
        if fb:
            (pdir / "fhir_bundle.json").write_text(json.dumps(fb, indent=1), encoding="utf-8")
            docs_meta.append({"doc_id": f"{pid}-FHIR", "kind": "fhir", "title": "Previous hospital record (FHIR)", "file": "fhir_bundle.json"})
        meta = {"patient_id": pid, "name": pb.name, "age": pb.age, "sex": pb.sex, "uhid": pb.uhid,
                "archetype": pb.archetype, "synthetic": True, "noise": noise, "documents": docs_meta}
        (pdir / "patient.json").write_text(json.dumps(meta, indent=1), encoding="utf-8")
        gold = {"patient_id": pid, "facts": [asdict(f) for f in pb.facts], "expected": expected_state(pb)}
        (pdir / "gold.json").write_text(json.dumps(gold, indent=1), encoding="utf-8")
        check_surface(pdir, gold)
        pids.append(pid)
    return pids


def check_surface(pdir: Path, gold: dict[str, Any]) -> None:
    """Deck step 2: every gold fact's line must be present in its rendered source."""
    texts = {}
    for f in (pdir / "notes").glob("*.txt"):
        texts[f.stem] = f.read_text(encoding="utf-8")
    labs = (pdir / "labs.csv").read_text(encoding="utf-8") if (pdir / "labs.csv").exists() else ""
    for fact in gold["facts"]:
        doc = fact["doc_id"]
        if doc.endswith("-LABS"):
            assert fact["line"] in labs, fact
        elif doc.endswith("-FHIR"):
            continue
        else:
            assert fact["line"] in texts[doc], (doc, fact["line"])


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=5)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default="data/patients")
    ap.add_argument("--noise", type=float, default=0.0, help="share of lines given realistic noise (typos, 500mg, b.d.)")
    a = ap.parse_args()
    pids = generate(a.n, a.seed, Path(a.out), noise=a.noise)
    print(f"generated {len(pids)} synthetic patients in {a.out}: {', '.join(pids)}")


if __name__ == "__main__":
    main()
