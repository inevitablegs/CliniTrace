"""Upload + OCR: runs offline (local OCR only) against a throwaway data/db/audit folder."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SAMPLES = ROOT / "data" / "sample_uploads"


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    work = tmp_path_factory.mktemp("upload")
    os.environ.update(CLINITRACE_UPLOAD_DIR=str(work / "uploads"), CLINITRACE_DB=str(work / "db.sqlite"),
                      CLINITRACE_AUDIT=str(work / "audit.jsonl"))
    for m in [m for m in list(sys.modules) if m.startswith("clinitrace")]:
        del sys.modules[m]  # re-read config with the temp paths
    from fastapi.testclient import TestClient

    api = importlib.import_module("clinitrace.api")
    yield TestClient(api.app), work
    for k in ("CLINITRACE_UPLOAD_DIR", "CLINITRACE_DB", "CLINITRACE_AUDIT"):
        os.environ.pop(k, None)
    for m in [m for m in list(sys.modules) if m.startswith("clinitrace")]:
        del sys.modules[m]


DR = {"X-User": "dr.mehta"}


def _files(*names):
    return [("files", (n, (SAMPLES / n).read_bytes())) for n in names]


def test_tidy_line_only_fixes_spacing():
    from clinitrace.ingest.ocr import tidy_line

    assert tidy_line("Tab.Telma 40 mgOD- continue") == "Tab. Telma 40 mg OD - continue"
    assert tidy_line("HbA1c | 8.4 | %") == "HbA1c  8.4  %"
    assert tidy_line("Serum creatinine 1.6 mg/dL") == "Serum creatinine 1.6 mg/dL"


def test_new_patient_from_scans_local_ocr(client):
    c, work = client
    r = c.post("/api/patients", headers=DR, data={"name": "Test Patient", "age": "58", "sex": "F", "ocr": "local"},
               files=_files("01_lab_report_printed.png", "02_prescription_photo.jpg", "03_discharge_summary_scanned.pdf"))
    assert r.status_code == 200, r.text
    res = r.json()
    assert res["ok"] == 3 and res["failed"] == 0
    assert all(f["ocr"]["engine"] == "local" for f in res["files"])
    pid = res["patient"]["patient_id"]
    assert (work / "uploads" / pid / "patient.json").exists()
    assert ("hyperkalemia_on_raas", "telmisartan") in {(a["rule"], a["subject"]) for a in res["new_alerts"]}

    p = c.get(f"/api/patients/{pid}", headers=DR).json()
    meds = {m["name"]: m for m in p["state"]["medications"]}
    assert meds["telmisartan"]["dose"] == "40 mg" and meds["telmisartan"]["frequency"] == "OD"
    assert meds["amoxicillin-clavulanate"]["status"] == "completed"
    assert [a["substance"] for a in p["state"]["allergies"]["allergies"]] == ["sulfa"]
    assert all(d["source_type"] == "ocr" and d["uploaded"] for d in p["documents"])

    s = c.get(f"/api/patients/{pid}/summary?view=2min", headers=DR).json()
    assert s["claims"] and not s["rejected"]  # every claim verified against the OCR text
    assert any(ch["name"] == "ocr_quality" for cl in s["claims"] for ch in cl["checks"])

    doc = p["documents"][0]["doc_id"]
    d = c.get(f"/api/patients/{pid}/documents/{doc}", headers=DR).json()
    assert d["original"] and d["deletable"]
    assert c.get(d["original"]["url"] + "?user=nurse.asha").status_code == 200


def test_low_confidence_line_holds_claim_and_review_releases_it(client):
    c, _ = client
    pid = c.post("/api/patients", headers=DR, data={"name": "Low Conf"}, files=_files("02_prescription_photo.jpg")).json()["patient"]["patient_id"]
    from clinitrace.ingest import upload as up
    from clinitrace.ingest.loaders import load_sidecar, save_sidecar

    f = up.find_file(pid, f"{pid}-U1")
    side = load_sidecar(f)
    for l in side["ocr"]["lines"]:
        if "Telma" in l["text"]:
            l["conf"] = 0.4  # simulate a weak read of the telmisartan line
    save_sidecar(f, side)
    from clinitrace.pipeline import build_one

    build_one(pid)
    s = c.get(f"/api/patients/{pid}/summary?view=2min&refresh=true", headers=DR).json()
    held = [x for x in s["rejected"] if "Telmisartan" in x["text"]]
    assert held and held[0]["status"] == "needs_review"
    assert any(ch["name"] == "ocr_quality" and not ch["passed"] for ch in held[0]["checks"])

    t = c.get(f"/api/patients/{pid}/documents/{pid}-U1/transcript", headers=DR).json()
    text = "\n".join(l["text"] for l in t["lines"])
    r = c.put(f"/api/patients/{pid}/documents/{pid}-U1/transcript", headers=DR, json={"text": text})
    assert r.status_code == 200
    s = c.get(f"/api/patients/{pid}/summary?view=2min&refresh=true", headers=DR).json()
    assert any("Telmisartan" in x["text"] for x in s["claims"])  # clinician-reviewed text is trusted
    assert c.get(f"/api/patients/{pid}/documents/{pid}-U1/transcript", headers=DR).json()["reviewed_by"] == "dr.mehta"


def test_add_to_demo_patient_overlay_and_delete(client):
    c, work = client
    csv = b"date,test,value,unit\n2026-12-01,Serum Potassium,6.1,mmol/L\n"
    r = c.post("/api/patients/P005/documents", headers={"X-User": "nurse.asha"}, files=[("files", ("k.csv", csv))])
    assert r.status_code == 200 and r.json()["ok"] == 1
    assert not (ROOT / "data" / "patients" / "P005" / "labs").exists()  # demo data untouched
    p = c.get("/api/patients/P005", headers=DR).json()
    up_docs = [d for d in p["documents"] if d["uploaded"]]
    assert len(up_docs) == 1
    assert c.delete(f"/api/patients/P005/documents/P005-N1", headers=DR).status_code == 400  # demo record
    assert c.delete(f"/api/patients/P005/documents/{up_docs[0]['doc_id']}", headers=DR).status_code == 200
    assert not [d for d in c.get("/api/patients/P005", headers=DR).json()["documents"] if d["uploaded"]]


def test_upload_validation_and_permissions(client):
    c, _ = client
    assert c.post("/api/patients", headers={"X-User": "qa.admin"}, data={"name": "x"}).status_code == 403
    r = c.post("/api/patients/P001/documents", headers=DR,
               files=[("files", ("evil.exe", b"MZ")), ("files", ("bad.csv", b"a,b\n1,2\n")), ("files", ("x.json", b"{}"))])
    res = r.json()
    assert res["ok"] == 0 and res["failed"] == 3
    assert "unsupported file type" in res["files"][0]["message"]
    assert "Lab CSV needs columns" in res["files"][1]["message"]
    assert "FHIR" in res["files"][2]["message"]


def test_delete_patient_only_uploaded(client):
    c, work = client
    pid = c.post("/api/patients", headers=DR, data={"name": "To Delete"}).json()["patient"]["patient_id"]
    assert c.delete("/api/patients/P001", headers=DR).status_code == 400
    assert c.delete(f"/api/patients/{pid}", headers={"X-User": "qa.admin"}).status_code == 403
    assert c.delete(f"/api/patients/{pid}", headers=DR).status_code == 200
    assert not (work / "uploads" / pid).exists()
    assert c.get(f"/api/patients/{pid}", headers=DR).status_code == 404


def test_samples_are_downloadable(client):
    c, _ = client
    info = c.get("/api/ocr", headers=DR).json()
    names = {s["name"] for s in info["samples"]}
    assert "02_prescription_photo.jpg" in names and "README.md" not in names
    r = c.get("/api/samples/02_prescription_photo.jpg")
    assert r.status_code == 200 and r.content == (SAMPLES / "02_prescription_photo.jpg").read_bytes()
    assert c.get("/api/samples/README.md").status_code == 404
    assert c.get("/api/samples/..%2F..%2Fclinitrace%2Fconfig.py").status_code == 404


def test_public_demo_caps(client, monkeypatch):
    c, _ = client
    from clinitrace.ingest import upload as up

    monkeypatch.setattr(up, "UPLOAD_MAX_FILES", 1)
    r = c.post("/api/patients", headers=DR, data={"name": "Cap Test", "ocr": "local"}, files=_files("01_lab_report_printed.png"))
    pid = r.json()["patient"]["patient_id"]
    r = c.post(f"/api/patients/{pid}/documents", headers=DR, data={"ocr": "local"}, files=_files("02_prescription_photo.jpg"))
    assert r.json()["failed"] == 1 and "at most 1 uploaded file" in r.json()["files"][0]["message"]
    n = sum((p / "patient.json").exists() for p in up.UPLOAD_DIR.iterdir())
    monkeypatch.setattr(up, "UPLOAD_MAX_PATIENTS", n)
    r = c.post("/api/patients", headers=DR, data={"name": "One Too Many"})
    assert r.status_code == 400 and "at most" in r.json()["detail"]
    c.delete(f"/api/patients/{pid}", headers=DR)


def test_vertex_rate_limit_refuses_before_creating(client, monkeypatch):
    from clinitrace import ratelimit

    c, _ = client
    monkeypatch.setattr(ratelimit, "VERTEX_LIMIT_PER_IP_HOUR", 1)
    ratelimit.reset()
    before = len(c.get("/api/patients", headers=DR).json())
    r = c.post("/api/patients", headers={**DR, "X-Forwarded-For": "9.9.9.9"}, data={"name": "Too Many", "ocr": "vertex"},
               files=_files("01_lab_report_printed.png", "02_prescription_photo.jpg"))
    assert r.status_code == 429 and "per visitor per hour" in r.json()["detail"]
    assert len(c.get("/api/patients", headers=DR).json()) == before
    # local OCR is never limited
    r = c.post("/api/patients/P005/documents", headers={**DR, "X-Forwarded-For": "9.9.9.9"}, data={"ocr": "local"},
               files=[("files", ("k.csv", b"test,value,unit,date\nK,4.1,mmol/L,2026-12-01\n"))])
    assert r.status_code == 200
    ratelimit.reset()
