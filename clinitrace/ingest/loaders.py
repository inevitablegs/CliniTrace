"""Load a patient folder: notes (.txt/.docx/.pdf), lab CSV, FHIR bundle (incl. Synthea).

Text sources become Documents + sentence-level Evidence. Structured sources become one
Evidence row per record and produce facts directly (no NLP needed).
"""

from __future__ import annotations

import csv
import io
import json
import re
from pathlib import Path
from typing import Any, Optional

from clinitrace.ingest.ocr import IMAGE_EXT, line_spans, needs_ocr, run_ocr
from clinitrace.ingest.segment import find_date, parse_date, segment
from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Document, Evidence, Fact


def read_text_file(path: Path) -> str:
    suf = path.suffix.lower()
    if suf == ".docx":
        import docx  # python-docx

        return "\n".join(p.text for p in docx.Document(str(path)).paragraphs) + "\n"
    if suf == ".pdf":
        from pypdf import PdfReader

        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages) + "\n"
    return path.read_text(encoding="utf-8")


NOTE_EXT = {".txt", ".docx", ".pdf"} | IMAGE_EXT
DATE_LINE_RE = re.compile(r"\s*(?:Date|Date of (?:visit|service|report|collection|discharge|admission)|Discharge date|Visit date|Report(?:ed)?(?: on| date)?"
                          r"|Collect(?:ed|ion)(?: on| date)?|Sample (?:date|collected(?: on)?)|Dated)\s*[:\-]\s*(.+)$", re.IGNORECASE)


def sidecar_path(path: Path) -> Path:
    return path.with_name(path.name.split(".")[0] + ".source.json")


def load_sidecar(path: Path) -> dict[str, Any]:
    sp = sidecar_path(path)
    return json.loads(sp.read_text(encoding="utf-8")) if sp.exists() else {}


def save_sidecar(path: Path, data: dict[str, Any]) -> None:
    sidecar_path(path).write_text(json.dumps(data, indent=1, ensure_ascii=False), encoding="utf-8")


def ensure_ocr(path: Path, side: dict[str, Any]) -> dict[str, Any]:
    """Photos / scanned PDFs dropped into a folder without an upload get local OCR once; result saved to the sidecar."""
    if side.get("ocr") or not needs_ocr(path):
        return side
    side = {**side, "ocr": run_ocr(path, "local")}
    save_sidecar(path, side)
    return side


DOC_TYPE_RE = re.compile(r"\b(discharge summary|opd note|consultation|prescription|laboratory report|lab report|"
                         r"pathology report|investigation report|test report|progress note|referral|case sheet)\b", re.I)
LETTERHEAD_RE = re.compile(r"^\s*(?:dr\.?\s|.*\b(?:MBBS|MD|MS|DNB|FRCS|clinic|hospital|nursing home)\b)", re.I)


def _title(lines: list[str], path: Path) -> str:
    """Document title: a line naming the document type if there is one, else the first line unless it is a letterhead."""
    for l in lines[:8]:
        if DOC_TYPE_RE.search(l) and len(l) < 90:
            return l.strip().title()[:80]
    header_field = lines and re.match(r"\s*(?:date|pt|patient|name|uhid|mrn|ip ?no|age)\b\s*[:.\-]", lines[0], re.I)
    if lines and (LETTERHEAD_RE.match(lines[0]) or header_field):
        return "Prescription" if any(re.match(r"\s*(?:Rx|Adv)\b", l, re.I) for l in lines) else "Clinical note"
    return lines[0].strip().title()[:80] if lines else path.stem


def note_document(pid: str, doc_id: str, path: Path, text: Optional[str] = None,
                  side: Optional[dict[str, Any]] = None) -> Document:
    side = side or {}
    ocr = side.get("ocr")
    if text is None:
        text = ocr["text"] if ocr else read_text_file(path)
    lines = [l for l in text.splitlines() if l.strip()]
    title = side.get("title") or _title(lines, path)
    date = None
    author = ""
    for l in lines[:15]:
        m = DATE_LINE_RE.match(l)
        if m and not date:
            date = parse_date(m.group(1)) or find_date(m.group(1))
        m = re.match(r"\s*(?:Consultant|Doctor|Provider|Seen by)\s*:\s*(.+)$", l, re.IGNORECASE)
        if m and not author:
            author = m.group(1).strip()
    if not date and side.get("doc_date"):
        date = parse_date(side["doc_date"]) or side["doc_date"]
    low = title.lower()  # classify by the title only: OPD notes often mention "lab report" in the body
    kind = "discharge_summary" if "discharge" in title.lower() else (
        "lab_report" if re.search(r"\b(?:laboratory|lab report|pathology|investigation report|test report)\b", low) else "note")
    prov: dict[str, Any] = {}
    if ocr:
        prov = {"source_type": "ocr", "ocr_engine": ocr.get("engine", ""),
                "ocr_model": ocr.get("model", ""), "ocr_confidence": ocr.get("mean_conf"),
                "ocr_low_lines": int(ocr.get("low_conf_lines") or 0), "reviewed_by": side.get("reviewed_by", "")}
    if side.get("uploaded_by"):
        prov.update(uploaded=True, uploaded_by=side["uploaded_by"], uploaded_at=side.get("uploaded_at", ""),
                    original_name=side.get("original_name", ""))
    return Document(doc_id=doc_id, patient_id=pid, kind=kind, title=title, date=date, author=author, text=text,
                    source_file=path.name, **prov)


def mark_ocr_evidence(evs: list[Evidence], side: dict[str, Any]) -> None:
    """Each evidence span gets the lowest confidence of the OCR lines it overlaps."""
    ocr = side.get("ocr")
    if not ocr:
        return
    spans = line_spans(ocr["lines"])
    for e in evs:
        e.ocr = True
        confs = [c for (a, b, c) in spans if c is not None and a < e.end and b > e.start]
        e.ocr_conf = min(confs) if confs else None


def _rows_document(pid: str, doc_id: str, kind: str, title: str, lines: list[str], dates: list[Optional[str]],
                   start_idx: int, source_file: str) -> tuple[Document, list[Evidence]]:
    text = "\n".join(lines) + "\n"
    evs, pos = [], 0
    for i, (line, d) in enumerate(zip(lines, dates)):
        if d is not None or i > 0:
            evs.append(Evidence(evidence_id=f"E{start_idx + len(evs)}", doc_id=doc_id, patient_id=pid, start=pos,
                                end=pos + len(line), text=line, section=kind, date=d))
        pos += len(line) + 1
    dated = [d for d in dates if d]
    doc = Document(doc_id=doc_id, patient_id=pid, kind=kind, title=title, date=max(dated) if dated else None,
                   text=text, source_file=source_file)
    return doc, evs


def load_lab_csv(pid: str, doc_id: str, path: Path, start_idx: int) -> tuple[Document, list[Evidence], list[Fact]]:
    raw = path.read_text(encoding="utf-8")
    rows = list(csv.DictReader(io.StringIO(raw)))
    lines = raw.strip().splitlines()
    dates = [None] + [parse_date(r.get("date", "")) for r in rows]
    doc, evs = _rows_document(pid, doc_id, "csv", "Lab results", lines, dates, start_idx, path.name)
    lx = lexicon()
    facts = []
    for ev, r in zip(evs, rows):
        hits = lx.lab.find(r.get("test", ""))
        name = hits[0].canonical if hits else r.get("test", "").strip()
        try:
            val = float(r.get("value", ""))
            flag = lx.lab_flag(name, val)
        except ValueError:
            flag = ""
        facts.append(Fact(patient_id=pid, type="lab", name=name, surface=r.get("test", ""),
                          attrs={"value": r.get("value", "").strip(), "unit": r.get("unit", "").strip(), "flag": flag},
                          date=ev.date, doc_id=doc_id, evidence_ids=[ev.evidence_id], extractor="csv"))
    return doc, evs, facts


def _cc_text(cc: Optional[dict[str, Any]]) -> str:
    if not cc:
        return ""
    if cc.get("text"):
        return cc["text"]
    for c in cc.get("coding", []):
        if c.get("display"):
            return c["display"]
    return ""


def _fhir_date(*vals: Any) -> Optional[str]:
    for v in vals:
        if isinstance(v, str) and len(v) >= 10:
            return v[:10]
    return None


def load_fhir(pid: str, doc_id: str, path: Path, start_idx: int) -> tuple[Document, list[Evidence], list[Fact]]:
    """Supports Patient, AllergyIntolerance, Condition, MedicationRequest, Observation, Procedure, Encounter."""
    bundle = json.loads(path.read_text(encoding="utf-8"))
    lx = lexicon()
    lines, dates, pending = ["FHIR bundle"], [None], []
    for e in bundle.get("entry", []):
        r = e.get("resource", {})
        rt = r.get("resourceType")
        line, d, fact = None, None, None
        if rt == "AllergyIntolerance":
            sub = _cc_text(r.get("code"))
            reaction = ", ".join(_cc_text(m) for rx in r.get("reaction", []) for m in rx.get("manifestation", []))
            d = _fhir_date(r.get("recordedDate"), r.get("onsetDateTime"))
            line = f"AllergyIntolerance: {sub}; reaction: {reaction or 'not stated'}; recorded: {d or 'unknown'}"
            hits = lx.drug.find(sub)
            fact = Fact(patient_id=pid, type="allergy", name=hits[0].canonical if hits else sub.lower(), surface=sub,
                        attrs={"reaction": reaction}, date=d, extractor="fhir")
        elif rt == "Condition":
            name = _cc_text(r.get("code"))
            d = _fhir_date(r.get("onsetDateTime"), r.get("recordedDate"))
            status = (r.get("clinicalStatus", {}).get("coding") or [{}])[0].get("code", "active")
            line = f"Condition: {name}; status: {status}; onset: {d or 'unknown'}"
            hits = lx.problem.find(name)
            fact = Fact(patient_id=pid, type="problem", name=hits[0].canonical if hits else name.lower(), surface=name,
                        attrs={"status": "resolved" if status in ("resolved", "inactive", "remission") else "active",
                               "icd10": lx.problem_icd(hits[0].canonical) if hits else ""}, date=d, extractor="fhir")
        elif rt == "MedicationRequest":
            name = _cc_text(r.get("medicationCodeableConcept"))
            d = _fhir_date(r.get("authoredOn"))
            status = r.get("status", "active")
            dosage = (r.get("dosageInstruction") or [{}])[0].get("text", "")
            line = f"MedicationRequest: {name}; {dosage or 'no dosage text'}; status: {status}; authored: {d or 'unknown'}"
            hits = lx.drug.find(name)
            dm = re.search(r"(\d+(?:\.\d+)?)\s*(mg|mcg|g|IU|units|ml)\b", name + " " + dosage, re.IGNORECASE)
            fact = Fact(patient_id=pid, type="medication", name=hits[0].canonical if hits else name.lower(), surface=name,
                        attrs={"action": "stop" if status in ("stopped", "completed", "cancelled") else "continue",
                               "dose": dm.group(1) if dm else "", "unit": dm.group(2) if dm else "", "frequency": ""},
                        date=d, extractor="fhir")
        elif rt == "Observation":
            name = _cc_text(r.get("code"))
            vq = r.get("valueQuantity") or {}
            if "value" not in vq:
                continue
            d = _fhir_date(r.get("effectiveDateTime"), r.get("issued"))
            line = f"Observation: {name} = {vq.get('value')} {vq.get('unit', '')}; date: {d or 'unknown'}"
            hits = lx.lab.find(name)
            canon = hits[0].canonical if hits else name
            try:
                flag = lx.lab_flag(canon, float(vq["value"]))
            except (TypeError, ValueError):
                flag = ""
            fact = Fact(patient_id=pid, type="lab", name=canon, surface=name,
                        attrs={"value": str(vq.get("value")), "unit": vq.get("unit", ""), "flag": flag}, date=d, extractor="fhir")
        elif rt == "Procedure":
            name = _cc_text(r.get("code"))
            d = _fhir_date((r.get("performedPeriod") or {}).get("start"), r.get("performedDateTime"))
            line = f"Procedure: {name}; date: {d or 'unknown'}"
            fact = Fact(patient_id=pid, type="procedure", name=name.lower(), surface=name, attrs={"result": ""}, date=d, extractor="fhir")
        elif rt == "Encounter":
            name = _cc_text((r.get("type") or [{}])[0]) or "Encounter"
            d = _fhir_date((r.get("period") or {}).get("start"))
            line = f"Encounter: {name}; date: {d or 'unknown'}"
            fact = Fact(patient_id=pid, type="encounter", name=name, surface=name, attrs={"provider": ""}, date=d, extractor="fhir")
        if line:
            lines.append(line)
            dates.append(d)
            pending.append(fact)
    doc, evs = _rows_document(pid, doc_id, "fhir", "Structured record (FHIR)", lines, dates, start_idx, path.name)
    facts = []
    for ev, f in zip(evs, pending):
        if f is not None:
            f.doc_id, f.evidence_ids = doc_id, [ev.evidence_id]
            facts.append(f)
    return doc, evs, facts


def _upload_prov(doc: Document, side: dict[str, Any]) -> None:
    if side.get("uploaded_by"):
        doc.uploaded, doc.uploaded_by = True, side["uploaded_by"]
        doc.uploaded_at, doc.original_name = side.get("uploaded_at", ""), side.get("original_name", "")


def load_patient(pdir: Path, overlay: Optional[Path] = None) -> tuple[dict[str, Any], list[Document], list[Evidence], list[Fact]]:
    """Returns (meta, documents, evidence, structured_facts). Evidence IDs are E1.. per patient, in document order.

    `overlay` is the patient's upload folder (same layout); its files are merged with the base folder's.
    """
    dirs = [d for d in dict.fromkeys([pdir, overlay]) if d is not None and d.exists()]
    meta: dict[str, Any] = {}
    for d in dirs:
        if (d / "patient.json").exists():
            meta = {**json.loads((d / "patient.json").read_text(encoding="utf-8")), **meta}
    meta.setdefault("patient_id", pdir.name)
    pid = meta["patient_id"]
    docs: list[Document] = []
    evidence: list[Evidence] = []
    facts: list[Fact] = []

    note_files = sorted((p for d in dirs if (d / "notes").exists() for p in (d / "notes").iterdir()
                         if p.is_file() and p.suffix.lower() in NOTE_EXT and not p.name.endswith(".source.json")),
                        key=lambda p: p.name)
    notes = []
    for f in note_files:
        side = load_sidecar(f)
        if side.get("pending"):  # upload still being processed
            continue
        side = ensure_ocr(f, side)
        notes.append((note_document(pid, f.stem if f.stem.startswith(pid) else f"{pid}-{f.stem}", f, side=side), side))
    notes.sort(key=lambda t: (t[0].date or "9999", t[0].doc_id))
    for d, side in notes:
        evs = segment(d, len(evidence) + 1)
        mark_ocr_evidence(evs, side)
        docs.append(d)
        evidence.extend(evs)

    lab_files = [(pdir / "labs.csv", f"{pid}-LABS")] if (pdir / "labs.csv").exists() else []
    for d in dirs:
        if (d / "labs").exists():
            lab_files += [(p, p.stem) for p in sorted((d / "labs").glob("*.csv"))]
    for path, doc_id in lab_files:
        if load_sidecar(path).get("pending"):
            continue
        d, evs, fs = load_lab_csv(pid, doc_id, path, len(evidence) + 1)
        _upload_prov(d, load_sidecar(path))
        docs.append(d); evidence.extend(evs); facts.extend(fs)

    fhir_files = []
    for d in dirs:
        if (d / "fhir_bundle.json").exists() and d == pdir:
            fhir_files.append((d / "fhir_bundle.json", f"{pid}-FHIR"))
        fhir_files += [(p, p.name[: -len(".fhir.json")]) for p in sorted(d.glob("*.fhir.json"))]
    for path, doc_id in fhir_files:
        if load_sidecar(path).get("pending"):
            continue
        d, evs, fs = load_fhir(pid, doc_id, path, len(evidence) + 1)
        _upload_prov(d, load_sidecar(path))
        docs.append(d); evidence.extend(evs); facts.extend(fs)
    for d in docs:
        if d.kind in ("csv", "fhir"):
            d.source_type = "structured"
    return meta, docs, evidence, facts
