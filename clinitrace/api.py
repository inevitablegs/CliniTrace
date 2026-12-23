"""FastAPI backend for the clinician UI.

Run:  .venv\\Scripts\\python -m uvicorn clinitrace.api:app --port 8000
Auth (prototype): header `X-User: dr.mehta | nurse.asha | qa.admin`.
"""

from __future__ import annotations

import json
from contextlib import asynccontextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Literal, Optional

from fastapi import Depends, FastAPI, File, Form, Header, HTTPException, Query, Request, UploadFile
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool
from pydantic import BaseModel

from clinitrace import audit, ratelimit
from clinitrace.compose.llm import compose_llm
from clinitrace.compose.template import compose_template
from clinitrace.config import OCR_MIN_CONF, PUBLIC_DEMO, ROOT, SAMPLE_DIR
from clinitrace.llm.client import LLMUnavailable, available, model_name
from clinitrace.ingest import ocr as ocr_mod
from clinitrace.ingest import upload as up
from clinitrace.ingest.segment import parse_date
from clinitrace.pipeline import build_all, build_one
from clinitrace.qa import answer
from clinitrace.schemas import Summary
from clinitrace.store import db
from clinitrace.verify.claims import coverage, verify_claims
from clinitrace.verify.nli import get_nli

DISCLAIMER = ("Decision support only. CliniTrace summarises what the records say; a qualified clinician must review "
              "every output. Prototype on SYNTHETIC data; not clinically validated.")

def _warm_up() -> None:
    """Load the NLI verifier and the OCR engine before the first visitor needs them."""
    try:
        get_nli()
        ocr_mod.preload()
    except Exception as e:  # never stop the server over a warm-up failure
        print("warm-up failed:", e)


@asynccontextmanager
async def _lifespan(_: FastAPI):
    if PUBLIC_DEMO:  # finish before serving: hosts like Cloud Run give full CPU only during startup and requests
        await run_in_threadpool(_warm_up)
    yield


app = FastAPI(title="CliniTrace API", version="0.1.0", lifespan=_lifespan)
app.add_middleware(CORSMiddleware, allow_origins=["http://localhost:3000", "http://127.0.0.1:3000"],
                   allow_methods=["*"], allow_headers=["*"])


def user(x_user: Optional[str] = Header(default=None)) -> str:
    if not x_user or x_user not in audit.USERS:
        raise HTTPException(401, "Unknown user. Send X-User: dr.mehta | nurse.asha | qa.admin")
    return x_user


def need(u: str, perm: str) -> None:
    if not audit.allowed(u, perm):
        audit.log(u, "denied", detail={"permission": perm})
        raise HTTPException(403, f"Role '{audit.USERS[u]['role']}' lacks permission '{perm}'")


def record(pid: str) -> dict[str, Any]:
    rec = db.load_record(pid)
    if rec is None:
        raise HTTPException(404, f"Patient {pid} not found. Run the pipeline first.")
    return rec


@app.get("/api/health")
def health() -> dict[str, Any]:
    eng = ocr_mod.engines()
    return {"ok": True, "llm": model_name(), "nli": get_nli() is not None,
            "ocr": {"local": eng["local"]["available"], "vertex": eng["vertex"]["available"]}, "disclaimer": DISCLAIMER,
            "public_demo": PUBLIC_DEMO}


@app.get("/api/me")
def me(u: str = Depends(user)) -> dict[str, Any]:
    role = audit.USERS[u]["role"]
    return {"user": u, **audit.USERS[u], "permissions": sorted(audit.PERMISSIONS[role])}


@app.get("/api/users")
def users() -> list[dict[str, Any]]:
    return [{"user": k, **v} for k, v in audit.USERS.items()]


@app.get("/api/patients")
def patients(u: str = Depends(user)) -> list[dict[str, Any]]:
    need(u, "patient:read")
    audit.log(u, "list_patients")
    return db.list_patients()


@app.get("/api/patients/{pid}")
def patient(pid: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    rec = record(pid)
    audit.log(u, "view_patient", pid)
    st = {k: v for k, v in rec["state"].items() if k != "timeline"}
    return {"meta": rec["meta"], "state": st, "alerts": rec["alerts"],
            "documents": [{k: v for k, v in d.items() if k != "text"} for d in rec["documents"]],
            "counts": {"evidence": len(rec["evidence"]), "facts": len(rec["facts"]), "rejected_facts": len(rec["rejected_facts"])},
            "disclaimer": DISCLAIMER}


@app.get("/api/patients/{pid}/documents/{doc_id}")
def document(pid: str, doc_id: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    rec = record(pid)
    doc = next((d for d in rec["documents"] if d["doc_id"] == doc_id), None)
    if doc is None:
        raise HTTPException(404, "document not found")
    audit.log(u, "view_source", pid, {"doc_id": doc_id})
    f = up.find_file(pid, doc_id)
    original = None
    if f is not None and f.suffix.lower() in ocr_mod.IMAGE_EXT | {".pdf"}:
        original = {"url": f"/api/patients/{pid}/documents/{doc_id}/original", "mime": _MIME.get(f.suffix.lower(), "application/octet-stream")}
    return {"document": doc, "evidence": [e for e in rec["evidence"] if e["doc_id"] == doc_id], "original": original,
            "deletable": f is not None and up.UPLOAD_DIR.resolve() in f.resolve().parents}


@app.get("/api/patients/{pid}/evidence/{eid}")
def evidence(pid: str, eid: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    rec = record(pid)
    ev = next((e for e in rec["evidence"] if e["evidence_id"] == eid), None)
    if ev is None:
        raise HTTPException(404, "evidence not found")
    doc = next(d for d in rec["documents"] if d["doc_id"] == ev["doc_id"])
    facts = [f for f in rec["facts"] if eid in f["evidence_ids"]]
    audit.log(u, "view_source", pid, {"evidence_id": eid})
    return {"evidence": ev, "document": {k: v for k, v in doc.items() if k != "text"}, "facts": facts}


@app.get("/api/patients/{pid}/facts")
def facts(pid: str, type: Optional[str] = None, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    rec = record(pid)
    fs = [f for f in rec["facts"] if not type or f["type"] == type]
    return {"facts": fs, "rejected": rec["rejected_facts"]}


@app.get("/api/patients/{pid}/timeline")
def timeline(pid: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    rec = record(pid)
    audit.log(u, "view_timeline", pid)
    return {"events": rec["state"]["timeline"]}


@app.get("/api/patients/{pid}/summary")
def summary(request: Request, pid: str, view: Literal["30s", "2min", "full"] = "2min",
            mode: Literal["template", "llm"] = "template", refresh: bool = False, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "summary:read")
    if mode == "llm":
        need(u, "summary:llm")
    rec = record(pid)
    key = f"summary:{mode}:{view}"
    cached = None if refresh else db.load_output(pid, key)
    if cached is None:
        if mode == "llm" and available():  # a new LLM summary costs a call: count it against the demo's limits
            msg = ratelimit.take_llm(_client_ip(request))
            if msg:
                raise HTTPException(429, msg)
        try:
            claims = compose_llm(rec, view) if mode == "llm" else compose_template(rec, view)
        except LLMUnavailable as e:
            raise HTTPException(503, f"LLM unavailable: {e}. Use mode=template.")
        checked = verify_claims(claims, rec)
        shown = [c for c in checked if c.status == "verified"]
        held = [c for c in checked if c.status != "verified"]
        cov = coverage(checked, rec) if view != "30s" else None
        s = Summary(patient_id=pid, mode=mode, view=view, claims=shown, rejected=held,
                    model=model_name() if mode == "llm" else "template",
                    generated_at=datetime.now(timezone.utc).isoformat(timespec="seconds"))
        cached = {**s.model_dump(), "coverage": cov}
        db.save_output(pid, key, cached)
    audit.log(u, "view_summary", pid, {"mode": mode, "view": view, "shown": len(cached["claims"]),
                                        "held_for_review": len(cached["rejected"]),
                                        "claims": [{"id": c["claim_id"], "text": c["text"], "facts": c["fact_ids"]} for c in cached["claims"]]})
    return {**cached, "disclaimer": DISCLAIMER}


class Ask(BaseModel):
    question: str


@app.post("/api/patients/{pid}/ask")
def ask(request: Request, pid: str, body: Ask, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "qa:ask")
    rec = record(pid)
    ip = _client_ip(request)
    # Most questions are answered by the structured router; only free-text ones reach the LLM. Over the limit,
    # those fall back to retrieval-only answers instead of failing.
    res = answer(rec, body.question[:500], use_llm=ratelimit.llm_check(ip) is None)
    if res["mode"].startswith("rag:"):
        ratelimit.take_llm(ip)
    audit.log(u, "ask", pid, {"question": body.question[:500], "intent": res["intent"], "mode": res["mode"],
                              "abstained": res["abstained"], "answer": [c["text"] for c in res["claims"]]})
    return {**res, "disclaimer": DISCLAIMER}


@app.get("/api/eval")
def eval_report(u: str = Depends(user)) -> dict[str, Any]:
    need(u, "eval:read")
    p = ROOT / "out" / "eval" / "report.json"
    if not p.exists():
        raise HTTPException(404, "No evaluation report yet. Run: python -m clinitrace.eval.run")
    audit.log(u, "view_eval")
    return json.loads(p.read_text(encoding="utf-8"))


@app.get("/api/audit")
def audit_log(patient_id: Optional[str] = None, limit: int = Query(200, le=2000), u: str = Depends(user)) -> dict[str, Any]:
    need(u, "audit:read")
    return {"chain": audit.verify_chain(), "entries": audit.read(patient_id, limit)}


@app.post("/api/rebuild")
def rebuild(u: str = Depends(user)) -> dict[str, Any]:
    need(u, "rebuild")
    recs = build_all()
    audit.log(u, "rebuild", detail={"patients": [r["meta"]["patient_id"] for r in recs]})
    return {"rebuilt": len(recs)}


# ------------------------------------------------------------------ uploads & OCR
_MIME = {".png": "image/png", ".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".webp": "image/webp", ".tif": "image/tiff",
         ".tiff": "image/tiff", ".bmp": "image/bmp", ".pdf": "application/pdf", ".txt": "text/plain; charset=utf-8",
         ".csv": "text/csv; charset=utf-8", ".json": "application/json", ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


@app.get("/api/ocr")
def ocr_engines(u: str = Depends(user)) -> dict[str, Any]:
    return {**ocr_mod.engines(), "min_confidence": OCR_MIN_CONF,
            "accepted": sorted(up.ALLOWED_EXT), "max_mb": up.UPLOAD_MAX_MB,
            "public_demo": PUBLIC_DEMO, "samples": _samples()}


_SAMPLE_INFO = {
    "01_lab_report_printed.png": "Printed lab report (photo)",
    "02_prescription_photo.jpg": "Prescription photographed on a phone",
    "03_discharge_summary_scanned.pdf": "Scanned discharge summary (PDF)",
    "04_prescription_handwritten.jpg": "Handwritten-style prescription",
}


def _samples() -> list[dict[str, str]]:
    """Synthetic sample documents a visitor can download and upload to try OCR."""
    if not SAMPLE_DIR.exists():
        return []
    return [{"name": p.name, "label": _SAMPLE_INFO.get(p.name, p.stem), "url": f"/api/samples/{p.name}"}
            for p in sorted(SAMPLE_DIR.iterdir()) if p.suffix.lower() in up.ALLOWED_EXT and p.suffix.lower() != ".md"]


@app.get("/api/samples/{name}")
def sample_file(name: str) -> FileResponse:
    p = SAMPLE_DIR / Path(name).name
    if p.suffix.lower() == ".md" or not p.is_file():
        raise HTTPException(404, "No such sample")
    return FileResponse(p, filename=p.name)


def _alert_keys(rec: Optional[dict[str, Any]]) -> set[tuple[str, str]]:
    return {(a["rule"], a.get("subject", "")) for a in (rec or {}).get("alerts", [])}


def _client_ip(request: Request) -> str:
    # Cloud Run (and most proxies) put the visitor first in X-Forwarded-For
    fwd = request.headers.get("x-forwarded-for", "")
    return fwd.split(",")[0].strip() or (request.client.host if request.client else "unknown")


def _vertex_quota(request: Request, ocr: str, files: list[UploadFile]) -> None:
    """Online OCR costs money per call: refuse the whole upload (HTTP 429) if it would pass the demo's limits."""
    if ocr != "vertex":
        return
    n = sum(Path(f.filename or "").suffix.lower() in (ocr_mod.IMAGE_EXT | {".pdf"}) for f in files)
    msg = ratelimit.take_vertex(_client_ip(request), n)
    if msg:
        raise HTTPException(429, msg)


async def _ingest(pid: str, files: list[UploadFile], u: str, ocr: str, doc_date: Optional[str], title: Optional[str]) -> dict[str, Any]:
    if ocr not in ("local", "vertex"):
        raise HTTPException(400, "ocr must be 'local' or 'vertex'")
    if doc_date:
        doc_date = parse_date(doc_date) or (doc_date if len(doc_date) == 10 and doc_date[4] == "-" else None)
        if not doc_date:
            raise HTTPException(400, "doc_date must be a date like 2026-12-23 or 23/12/2026")
    before = db.load_record(pid)
    report = []
    for f in files:
        data = await f.read()
        try:
            r = await run_in_threadpool(up.add_file, pid, f.filename or "upload", data, u, ocr, doc_date,
                                        title if len(files) == 1 else None)
            report.append({"status": "ok", **r})
            audit.log(u, "upload", pid, {"doc_id": r["doc_id"], "file": r["file"], "kind": r["kind"],
                                         "ocr_engine": (r["ocr"] or {}).get("engine"),
                                         **({"sent_to": "Vertex AI (Google Cloud)"} if r["ocr"] and r["ocr"]["engine"] == "vertex" else {})})
        except up.UploadError as e:
            report.append({"status": "error", "file": f.filename, "message": str(e)})
            audit.log(u, "upload_failed", pid, {"file": f.filename, "error": str(e)[:200]})
    rec = await run_in_threadpool(build_one, pid)
    new = [a for a in rec["alerts"] if (a["rule"], a.get("subject", "")) not in _alert_keys(before)]
    pl = next((p for p in db.list_patients() if p["patient_id"] == pid), {"patient_id": pid})
    return {"patient": pl, "files": report, "new_alerts": new,
            "ok": sum(r["status"] == "ok" for r in report), "failed": sum(r["status"] == "error" for r in report)}


@app.post("/api/patients")
async def create_patient(request: Request, name: str = Form(...), age: Optional[int] = Form(None), sex: str = Form(""),
                         uhid: str = Form(""), ocr: str = Form("local"), doc_date: Optional[str] = Form(None),
                         files: list[UploadFile] = File(default=[]), u: str = Depends(user)) -> dict[str, Any]:
    need(u, "records:write")
    _vertex_quota(request, ocr, files)  # before creating anything, so a refused upload leaves no empty patient
    try:
        pid = up.create_patient(name, age, sex, uhid, u)
    except up.UploadError as e:
        raise HTTPException(400, str(e))
    audit.log(u, "create_patient", pid, {"files": len(files)})
    return await _ingest(pid, files, u, ocr, doc_date or None, None)


@app.delete("/api/patients/{pid}")
def delete_patient(pid: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "records:write")
    try:
        up.delete_patient(pid)
    except up.UploadError as e:
        raise HTTPException(400, str(e))
    db.delete_record(pid)
    audit.log(u, "delete_patient", pid)
    return {"deleted": pid}


@app.post("/api/patients/{pid}/documents")
async def add_documents(request: Request, pid: str, files: list[UploadFile] = File(...), ocr: str = Form("local"),
                        doc_date: Optional[str] = Form(None), title: Optional[str] = Form(None),
                        u: str = Depends(user)) -> dict[str, Any]:
    need(u, "records:write")
    if not up.patient_exists(pid):
        raise HTTPException(404, f"Patient {pid} not found")
    if not files:
        raise HTTPException(400, "No files")
    _vertex_quota(request, ocr, files)
    return await _ingest(pid, files, u, ocr, doc_date or None, title or None)


@app.delete("/api/patients/{pid}/documents/{doc_id}")
def delete_document(pid: str, doc_id: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "records:write")
    try:
        name = up.delete_document(pid, doc_id)
    except up.UploadError as e:
        raise HTTPException(400, str(e))
    rec = build_one(pid)
    audit.log(u, "delete_document", pid, {"doc_id": doc_id, "file": name})
    return {"deleted": doc_id, "documents": len(rec["documents"])}


@app.get("/api/patients/{pid}/documents/{doc_id}/original", response_model=None)
def original(pid: str, doc_id: str, u: Optional[str] = Query(None, alias="user"),
             x_user: Optional[str] = Header(default=None)) -> FileResponse:
    who = x_user or u  # <img src> cannot send headers, so ?user= is accepted here
    if not who or who not in audit.USERS:
        raise HTTPException(401, "Unknown user")
    need(who, "patient:read")
    f = up.find_file(pid, doc_id)
    if f is None:
        raise HTTPException(404, "original not found")
    audit.log(who, "view_original", pid, {"doc_id": doc_id})
    return FileResponse(f, media_type=_MIME.get(f.suffix.lower(), "application/octet-stream"),
                        headers={"Cache-Control": "private, max-age=300"})


@app.get("/api/patients/{pid}/documents/{doc_id}/transcript")
def get_transcript(pid: str, doc_id: str, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "patient:read")
    t = up.transcript(pid, doc_id)
    if t is None:
        raise HTTPException(404, "no OCR transcript for this document")
    return {**t, "min_confidence": OCR_MIN_CONF}


class Transcript(BaseModel):
    text: str


@app.put("/api/patients/{pid}/documents/{doc_id}/transcript")
def put_transcript(pid: str, doc_id: str, body: Transcript, u: str = Depends(user)) -> dict[str, Any]:
    need(u, "records:write")
    try:
        up.set_transcript(pid, doc_id, body.text[:200_000], u)
    except up.UploadError as e:
        raise HTTPException(400, str(e))
    before = db.load_record(pid)
    rec = build_one(pid)
    audit.log(u, "edit_transcript", pid, {"doc_id": doc_id, "chars": len(body.text)})
    return {"saved": True, "new_alerts": [a for a in rec["alerts"] if (a["rule"], a.get("subject", "")) not in _alert_keys(before)]}


# Serve the built UI (frontend/out) at / when present: one process for an offline-safe demo.
_UI = ROOT / "frontend" / "out"
if _UI.exists():
    app.mount("/_next", StaticFiles(directory=_UI / "_next"), name="next-static")

    @app.api_route("/{path:path}", methods=["GET", "HEAD"], include_in_schema=False)
    def ui(path: str) -> FileResponse:
        if path == "api" or path.startswith("api/"):
            raise HTTPException(404, "Not found")
        root = _UI.resolve()
        cand = (_UI / path).resolve()
        if path and cand.is_file() and root in cand.parents:
            return FileResponse(cand)
        html = (_UI / f"{path.rstrip('/')}.html").resolve() if path else None
        if html and html.is_file() and root in html.parents:
            return FileResponse(html)
        return FileResponse(_UI / "index.html")
