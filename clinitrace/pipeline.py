"""End-to-end build: ingest -> extract -> verify facts -> state -> alerts -> store.

Usage:
    python -m clinitrace.pipeline                # build every patient under data/patients
    python -m clinitrace.pipeline --patient P001 --llm-extract
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Optional

from clinitrace.alerts.engine import run_alerts
from clinitrace.config import DATA_DIR, UPLOAD_DIR
from clinitrace.extract.rules import extract_document
from clinitrace.ingest.loaders import load_patient
from clinitrace.schemas import Fact
from clinitrace.store import db
from clinitrace.store.state import build_state
from clinitrace.verify.facts import verify_fact


def _fact_key(f: Fact) -> str:
    return json.dumps([f.type, f.name, f.assertion, f.evidence_ids, sorted((k, str(v)) for k, v in f.attrs.items())])


def patient_dirs(pid: str) -> tuple[Optional[Path], Path]:
    """(base folder or None, upload folder) for a patient id. The upload folder may not exist yet."""
    base = DATA_DIR / pid
    return (base if base.is_dir() else None), UPLOAD_DIR / pid


def build_one(pid: str, save: bool = True) -> dict[str, Any]:
    base, up = patient_dirs(pid)
    if base is None and not up.is_dir():
        raise FileNotFoundError(pid)
    rec = build_patient(base or up, overlay=up if base is not None else None)
    if save:
        db.save_record(rec)
    return rec


def build_patient(pdir: Path, llm_extract: bool = False, overlay: Optional[Path] = None) -> dict[str, Any]:
    meta, docs, evidence, facts = load_patient(pdir, overlay)
    for d in docs:
        if d.kind not in ("csv", "fhir"):
            facts.extend(extract_document(d, evidence))
    if llm_extract:
        from clinitrace.extract.llm import extract_with_llm

        facts.extend(extract_with_llm(docs, evidence, facts))

    # drop exact duplicates (e.g. rules and LLM agree), keep the first
    seen, uniq = set(), []
    for f in facts:
        k = _fact_key(f)
        if k not in seen:
            seen.add(k)
            uniq.append(f)

    ev_order = {e.evidence_id: i for i, e in enumerate(evidence)}
    uniq.sort(key=lambda f: (min((ev_order.get(e, 10**9) for e in f.evidence_ids), default=10**9), f.type, f.name))
    ev_index = {e.evidence_id: e for e in evidence}
    verified, rejected = [], []
    for i, f in enumerate(uniq, 1):
        f.fact_id = f"F{i}"
        verify_fact(f, ev_index)
        (verified if f.verified else rejected).append(f)

    rec: dict[str, Any] = {
        "meta": meta,
        "documents": [d.model_dump() for d in docs],
        "evidence": [e.model_dump() for e in evidence],
        "facts": [f.model_dump() for f in verified],
        "rejected_facts": [f.model_dump() for f in rejected],
    }
    rec["state"] = build_state(verified, evidence, [d.date for d in docs])
    rec["alerts"] = [a.model_dump() for a in run_alerts(rec)]
    return rec


def build_all(data_dir: Path = DATA_DIR, patient: Optional[str] = None, llm_extract: bool = False,
              save: bool = True) -> list[dict[str, Any]]:
    """Builds every patient under data_dir, merging upload folders; plus upload-only (new) patients."""
    recs = []
    dirs = sorted(p for p in data_dir.iterdir() if p.is_dir())
    with_uploads = data_dir.resolve() == DATA_DIR.resolve()
    if with_uploads and UPLOAD_DIR.exists():
        dirs += sorted(p for p in UPLOAD_DIR.iterdir() if p.is_dir() and not (data_dir / p.name).is_dir())
    for pdir in dirs:
        if patient and pdir.name != patient:
            continue
        overlay = UPLOAD_DIR / pdir.name if with_uploads and pdir.parent.resolve() == data_dir.resolve() else None
        rec = build_patient(pdir, llm_extract=llm_extract, overlay=overlay)
        if save:
            db.save_record(rec)
        recs.append(rec)
    return recs


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--data", default=str(DATA_DIR))
    ap.add_argument("--patient")
    ap.add_argument("--llm-extract", action="store_true", help="add an LLM extraction pass (facts still verified)")
    a = ap.parse_args()
    for rec in build_all(Path(a.data), a.patient, a.llm_extract):
        st = rec["state"]
        print(f"{rec['meta']['patient_id']}: {len(rec['documents'])} docs, {len(rec['evidence'])} evidence, "
              f"{len(rec['facts'])} facts ({len(rec['rejected_facts'])} rejected), "
              f"{sum(m['status'] == 'active' for m in st['medications'])} active meds, {len(rec['alerts'])} alerts")


if __name__ == "__main__":
    main()
