"""Uploads: create patients and add records (notes, photos, scans, lab CSVs, FHIR) from the UI.

Files land in data/uploads/<patient_id>/ with the same layout the loader reads:
    patient.json             only for patients created here
    notes/<pid>-U<n>.<ext>   typed notes, PDFs, photos/scans
    labs/<pid>-U<n>.csv      lab tables (columns: date, test, value[, unit])
    <pid>-U<n>.fhir.json     FHIR bundles (e.g. Synthea)
    *.source.json            sidecar: who uploaded it, when, optional date/title, and the OCR result

OCR runs once here, at upload time; the sidecar keeps the text so rebuilds are deterministic and offline.
The original file is kept so a clinician can compare the transcript with the image.
"""

from __future__ import annotations

import csv
import io
import json
import re
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from clinitrace.config import DATA_DIR, UPLOAD_DIR, UPLOAD_MAX_FILES, UPLOAD_MAX_MB, UPLOAD_MAX_PATIENTS
from clinitrace.ingest.loaders import NOTE_EXT, load_sidecar, read_text_file, save_sidecar, sidecar_path
from clinitrace.ingest.ocr import IMAGE_EXT, OCRError, needs_ocr, run_ocr

ALLOWED_EXT = NOTE_EXT | {".csv", ".json"}
_lock = threading.Lock()


class UploadError(ValueError):
    pass


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def _existing_ids() -> set[str]:
    ids = set()
    for root in (DATA_DIR, UPLOAD_DIR):
        if root.exists():
            ids |= {p.name for p in root.iterdir() if p.is_dir()}
    return ids


def new_patient_id() -> str:
    nums = [int(m.group(1)) for i in _existing_ids() if (m := re.fullmatch(r"P(\d+)", i))]
    return f"P{(max(nums) if nums else 0) + 1:03d}"


def patient_exists(pid: str) -> bool:
    return (DATA_DIR / pid).is_dir() or (UPLOAD_DIR / pid / "patient.json").exists() or (UPLOAD_DIR / pid).is_dir()


def create_patient(name: str, age: Optional[int], sex: str, uhid: str, user: str) -> str:
    name = re.sub(r"\s+", " ", name or "").strip()[:80]
    if not name:
        raise UploadError("Patient name is required")
    if age is not None and not (0 <= age <= 120):
        raise UploadError("Age must be between 0 and 120")
    sex = (sex or "").strip().upper()[:1]
    if sex and sex not in "MFO":
        raise UploadError("Sex must be M, F or O")
    with _lock:
        if UPLOAD_MAX_PATIENTS and UPLOAD_DIR.exists() and \
                sum((p / "patient.json").exists() for p in UPLOAD_DIR.iterdir()) >= UPLOAD_MAX_PATIENTS:
            raise UploadError(f"This demo holds at most {UPLOAD_MAX_PATIENTS} new patients. "
                              "Delete one you added, or add records to an existing patient.")
        pid = new_patient_id()
        d = UPLOAD_DIR / pid
        (d / "notes").mkdir(parents=True, exist_ok=True)
        meta = {"patient_id": pid, "name": name, "age": age, "sex": sex, "uhid": (uhid or "").strip()[:40],
                "synthetic": False, "source": "uploaded", "created_by": user, "created_at": _now()}
        (d / "patient.json").write_text(json.dumps(meta, indent=1, ensure_ascii=False), encoding="utf-8")
    return pid


def _all_files(pid: str) -> list[Path]:
    out = []
    for root in (DATA_DIR / pid, UPLOAD_DIR / pid):
        if root.exists():
            out += [p for p in root.rglob("*") if p.is_file() and not p.name.endswith(".source.json")]
    return out


def _next_n(pid: str) -> int:
    nums = [int(m.group(1)) for p in _all_files(pid) if (m := re.match(rf"{re.escape(pid)}-U(\d+)", p.name))]
    return (max(nums) if nums else 0) + 1


def _decode_text(data: bytes) -> str:
    for enc in ("utf-8-sig", "utf-16", "cp1252"):
        try:
            t = data.decode(enc)
            if enc != "utf-16" or t.count("\x00") == 0:
                return t
        except UnicodeDecodeError:
            continue
    return data.decode("latin-1")


def _check_csv(text: str) -> int:
    rows = list(csv.DictReader(io.StringIO(text)))
    cols = {c.strip().lower() for c in (rows[0].keys() if rows else [])}
    missing = {"date", "test", "value"} - cols
    if not rows or missing:
        raise UploadError(f"Lab CSV needs columns date, test, value (and optionally unit); missing: {', '.join(sorted(missing)) or 'rows'}")
    return len(rows)


def _check_fhir(text: str) -> int:
    try:
        b = json.loads(text)
    except json.JSONDecodeError as e:
        raise UploadError(f"Not valid JSON: {e}") from e
    if not isinstance(b, dict) or b.get("resourceType") != "Bundle":
        raise UploadError("JSON files must be FHIR Bundles (resourceType: Bundle)")
    return len(b.get("entry", []))


def add_file(pid: str, filename: str, data: bytes, user: str, ocr_engine: str = "local",
             doc_date: Optional[str] = None, title: Optional[str] = None) -> dict[str, Any]:
    """Saves one uploaded file for a patient, runs OCR if it is a photo/scan. Returns a per-file report."""
    name = Path(filename or "upload").name[:200]
    suf = Path(name).suffix.lower()
    if suf not in ALLOWED_EXT:
        raise UploadError(f"{name}: unsupported file type. Use PDF, Word, text, an image (JPG/PNG/WEBP/TIFF), "
                          "a lab CSV or a FHIR JSON bundle.")
    if len(data) > UPLOAD_MAX_MB * 1024 * 1024:
        raise UploadError(f"{name}: larger than {UPLOAD_MAX_MB:.0f} MB")
    if not data:
        raise UploadError(f"{name}: file is empty")
    if not patient_exists(pid):
        raise UploadError(f"Unknown patient {pid}")
    side: dict[str, Any] = {"original_name": name, "uploaded_by": user, "uploaded_at": _now()}
    if doc_date:
        side["doc_date"] = doc_date
    if title:
        side["title"] = title.strip()[:80]
    up = UPLOAD_DIR / pid
    with _lock:
        if UPLOAD_MAX_FILES and up.exists() and \
                sum(1 for p in up.rglob("*") if p.is_file() and p.name.endswith(".source.json")) >= UPLOAD_MAX_FILES:
            raise UploadError(f"{name}: this demo allows at most {UPLOAD_MAX_FILES} uploaded files per patient")
        stem = f"{pid}-U{_next_n(pid)}"
        if suf == ".csv":
            text = _decode_text(data)
            rows = _check_csv(text)
            dest = up / "labs" / f"{stem}.csv"
            kind, info = "labs", f"{rows} lab rows"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        elif suf == ".json":
            text = _decode_text(data)
            n = _check_fhir(text)
            dest = up / f"{stem}.fhir.json"
            kind, info = "fhir", f"{n} FHIR resources"
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_text(text, encoding="utf-8")
        else:
            dest = up / "notes" / f"{stem}{'.jpg' if suf == '.jpeg' else suf}"
            kind, info = "note", ""
            dest.parent.mkdir(parents=True, exist_ok=True)
            if suf == ".txt":
                dest.write_text(_decode_text(data), encoding="utf-8")
            else:
                dest.write_bytes(data)
        save_sidecar(dest, {**side, "pending": True})  # reserve the id; the loader skips pending files

    ocr_info = None
    try:
        if kind == "note":
            if suf in IMAGE_EXT or (suf == ".pdf" and needs_ocr(dest)):
                side["ocr"] = run_ocr(dest, ocr_engine)
                o = side["ocr"]
                ocr_info = {k: o.get(k) for k in ("engine", "model", "pages", "mean_conf", "low_conf_lines", "seconds", "handwritten")}
                ocr_info["chars"] = len(o["text"])
                info = f"{len(o['text'])} characters read by OCR"
            else:
                try:
                    text = read_text_file(dest)
                except Exception as e:  # noqa: BLE001
                    raise UploadError(f"{name}: could not read the file ({type(e).__name__})") from e
                if not text.strip():
                    raise UploadError(f"{name}: no text found")
                info = f"{len(text)} characters of text"
        save_sidecar(dest, side)
    except (OCRError, UploadError) as e:
        _remove(dest)
        raise UploadError(f"{name}: {e}" if not str(e).startswith(name) else str(e)) from e
    except Exception:
        _remove(dest)
        raise
    return {"doc_id": stem, "file": name, "kind": kind, "info": info, "ocr": ocr_info}


def _remove(path: Path) -> None:
    for p in (path, sidecar_path(path)):
        if p.exists():
            p.unlink()


def find_file(pid: str, doc_id: str) -> Optional[Path]:
    """The stored original behind a document id (base data or uploads)."""
    for p in _all_files(pid):
        stem = p.name[: -len(".fhir.json")] if p.name.endswith(".fhir.json") else p.stem
        if stem == doc_id or (not stem.startswith(pid) and f"{pid}-{stem}" == doc_id):
            return p
    return None


def delete_document(pid: str, doc_id: str) -> str:
    p = find_file(pid, doc_id)
    if p is None:
        raise UploadError("Document not found")
    if UPLOAD_DIR.resolve() not in p.resolve().parents:
        raise UploadError("Only uploaded documents can be deleted; built-in demo records are read-only")
    with _lock:
        _remove(p)
    return p.name


def set_transcript(pid: str, doc_id: str, text: str, user: str) -> None:
    """Saves a clinician-corrected OCR transcript. The original OCR output is kept in the sidecar."""
    p = find_file(pid, doc_id)
    if p is None:
        raise UploadError("Document not found")
    side = load_sidecar(p)
    if not side.get("ocr"):
        raise UploadError("Only OCR'd documents have an editable transcript")
    text = text.replace("\r\n", "\n").strip("\n")
    if not text.strip():
        raise UploadError("Transcript is empty")
    ocr = dict(side["ocr"])
    side.setdefault("ocr_original", {k: ocr[k] for k in ("engine", "model", "lines", "mean_conf") if k in ocr})
    ocr["lines"] = [{"text": l, "conf": None} for l in text.split("\n")]
    ocr["text"] = text + "\n"
    ocr["mean_conf"], ocr["low_conf_lines"] = None, 0
    side.update(ocr=ocr, reviewed_by=user, reviewed_at=_now())
    with _lock:
        save_sidecar(p, side)


def transcript(pid: str, doc_id: str) -> Optional[dict[str, Any]]:
    p = find_file(pid, doc_id)
    if p is None:
        return None
    side = load_sidecar(p)
    if not side.get("ocr"):
        return None
    return {"lines": side["ocr"]["lines"], "engine": side["ocr"].get("engine"), "model": side["ocr"].get("model"),
            "reviewed_by": side.get("reviewed_by", ""), "reviewed_at": side.get("reviewed_at", ""),
            "ocr_before_review": side.get("ocr_original")}


def delete_patient(pid: str) -> None:
    """Removes a patient created by upload (its whole upload folder). Demo patients cannot be deleted."""
    import shutil

    if (DATA_DIR / pid).is_dir():
        raise UploadError("Demo patients cannot be deleted; remove their uploaded documents instead")
    d = UPLOAD_DIR / pid
    if not d.is_dir() or not re.fullmatch(r"P\d+", pid):
        raise UploadError("Patient not found")
    with _lock:
        shutil.rmtree(d)
