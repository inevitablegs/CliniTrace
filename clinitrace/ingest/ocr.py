"""OCR for photos and scanned PDFs.

Two engines, chosen per upload:
  local  - RapidOCR (PP-OCR models on onnxruntime). Runs on this machine; nothing leaves it.
           Gives a confidence per line, so weak lines can be flagged.
  vertex - Gemini on Vertex AI (project in config). Better on handwriting and messy layouts, but the
           file is sent to Google Cloud. No confidence scores: the model marks unsure words with [?].

The result is stored next to the original as a sidecar, so rebuilding a patient never re-runs OCR
(and never calls the network). Every line keeps its confidence; the loader maps it to evidence rows,
and the claim verifier holds claims that cite a low-confidence line.
"""

from __future__ import annotations

import base64
import io
import json
import re
import threading
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from clinitrace.config import OCR_MAX_PAGES, OCR_PDF_DPI, VERTEX_MAX_PAGES, VERTEX_MODEL

IMAGE_EXT = {".png", ".jpg", ".jpeg", ".webp", ".tif", ".tiff", ".bmp"}
UNSURE_MARKERS = ("[?]", "[illegible]")

_engine = None
_engine_lock = threading.Lock()


class OCRError(RuntimeError):
    pass


# ---------------------------------------------------------------- availability
def local_available() -> bool:
    try:
        import rapidocr  # noqa: F401

        return True
    except Exception:  # noqa: BLE001
        return False


def vertex_limits() -> dict[str, int]:
    from clinitrace.config import VERTEX_LIMIT_PER_DAY, VERTEX_LIMIT_PER_IP_HOUR, VERTEX_MAX_PAGES

    return {"per_visitor_hour": VERTEX_LIMIT_PER_IP_HOUR, "per_day": VERTEX_LIMIT_PER_DAY, "max_pages": VERTEX_MAX_PAGES}


def engines() -> dict[str, Any]:
    from clinitrace import gcp

    return {
        "default": "local",
        "local": {"available": local_available(), "name": "RapidOCR (on this machine)",
                  "note": "Nothing leaves this computer. Best on printed text; weak on handwriting."},
        "vertex": {"available": gcp.configured(), "name": f"Vertex AI {VERTEX_MODEL}",
                   "note": "Sends the file to Google Cloud (Vertex AI). Better on handwriting and "
                           "photos; use only synthetic or de-identified records.",
                   "limits": vertex_limits()},
    }


# ---------------------------------------------------------------- helpers
def pdf_text_layer(path: Path) -> str:
    from pypdf import PdfReader

    try:
        return "\n".join((pg.extract_text() or "") for pg in PdfReader(str(path)).pages)
    except Exception:  # noqa: BLE001
        return ""


def pdf_needs_ocr(path: Path) -> bool:
    """A PDF is treated as scanned when its text layer has almost no text."""
    from pypdf import PdfReader

    try:
        n = max(1, len(PdfReader(str(path)).pages))
    except Exception:  # noqa: BLE001
        return True
    return len(pdf_text_layer(path).strip()) < 40 * n


def needs_ocr(path: Path) -> bool:
    suf = path.suffix.lower()
    return suf in IMAGE_EXT or (suf == ".pdf" and pdf_needs_ocr(path))


def _page_images(path: Path) -> list[Any]:
    """PIL images: one per photo, or one per rendered PDF page (capped)."""
    from PIL import Image, ImageOps

    if path.suffix.lower() == ".pdf":
        import pymupdf as fitz

        out = []
        with fitz.open(str(path)) as pdf:
            for i, page in enumerate(pdf):
                if i >= OCR_MAX_PAGES:
                    break
                pix = page.get_pixmap(dpi=OCR_PDF_DPI)
                out.append(Image.open(io.BytesIO(pix.tobytes("png"))).convert("RGB"))
        return out
    with Image.open(path) as im:
        frames = []
        for i in range(min(getattr(im, "n_frames", 1), OCR_MAX_PAGES)):  # multi-page TIFF
            im.seek(i)
            frames.append(ImageOps.exif_transpose(im.copy()).convert("RGB"))
    return frames


def _shrink(img: Any, max_side: int = 3000) -> Any:
    w, h = img.size
    s = max(w, h)
    if s <= max_side:
        return img
    return img.resize((round(w * max_side / s), round(h * max_side / s)))


def _lines_from_boxes(boxes: Any, txts: Any, scores: Any) -> list[dict[str, Any]]:
    """Group RapidOCR word/phrase boxes into reading-order lines (by vertical overlap), left to right."""
    items = []
    for b, t, s in zip(boxes, txts, scores):
        ys = [p[1] for p in b]
        xs = [p[0] for p in b]
        items.append({"y0": min(ys), "y1": max(ys), "x": min(xs), "text": str(t).strip(), "conf": float(s)})
    items = [i for i in items if i["text"]]
    items.sort(key=lambda i: ((i["y0"] + i["y1"]) / 2, i["x"]))
    lines: list[list[dict[str, Any]]] = []
    for it in items:
        cy = (it["y0"] + it["y1"]) / 2
        if lines:
            last = lines[-1]
            ly0 = sum(i["y0"] for i in last) / len(last)
            ly1 = sum(i["y1"] for i in last) / len(last)
            if ly0 <= cy <= ly1:
                last.append(it)
                continue
        lines.append([it])
    out = []
    for ln in lines:
        ln.sort(key=lambda i: i["x"])
        out.append({"text": " ".join(i["text"] for i in ln), "conf": round(min(i["conf"] for i in ln), 3)})
    return out


# ---------------------------------------------------------------- engines
def _load_engine() -> Any:
    """Loads RapidOCR once (slow: several seconds). Call with _engine_lock held."""
    global _engine
    if _engine is None:
        import logging

        from rapidocr import RapidOCR

        logging.getLogger("RapidOCR").setLevel(logging.WARNING)
        _engine = RapidOCR()
    return _engine


def preload() -> None:
    """Load the local OCR engine ahead of the first upload (used at server start)."""
    if local_available():
        with _engine_lock:
            _load_engine()


def _local(path: Path) -> dict[str, Any]:
    if not local_available():
        raise OCRError("Local OCR is not installed (pip install rapidocr)")
    import numpy as np

    with _engine_lock:
        eng = _load_engine()
        lines: list[dict[str, Any]] = []
        pages = _page_images(path)
        for pi, img in enumerate(pages):
            r = eng(np.array(_shrink(img)))
            if r is None or r.boxes is None or r.txts is None:
                continue
            if pi > 0 and lines:
                lines.append({"text": "", "conf": None})  # page break
            lines.extend(_lines_from_boxes(r.boxes, r.txts, r.scores))
    return {"engine": "local", "model": "RapidOCR PP-OCR", "pages": len(pages), "lines": lines}


VERTEX_PROMPT = """You are transcribing a scanned or photographed clinical document (prescription, OPD note, lab report, discharge summary).
Copy the text EXACTLY as written, line by line, top to bottom, in reading order.
- Keep the original spelling, abbreviations, numbers and units. Do not correct, expand, translate or summarise.
- Tables: one row per line, cells separated by two spaces (no "|" characters, no markdown).
- Two columns: transcribe the left column fully, then the right column.
- If you are unsure of a word or number, write your best reading followed by " [?]". If it cannot be read at all, write "[illegible]".
- Do not add anything that is not on the page (no headings, no comments, no markdown)."""

VERTEX_SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "lines": {"type": "ARRAY", "items": {"type": "STRING"}},
        "handwritten": {"type": "BOOLEAN"},
    },
    "required": ["lines"],
}


def _vertex(path: Path) -> dict[str, Any]:
    from clinitrace import gcp

    if not gcp.configured():
        raise OCRError("Vertex AI is not configured (needs gcloud login or VERTEX_ACCESS_TOKEN)")
    suf = path.suffix.lower()
    parts: list[dict[str, Any]] = []
    n_pages = 1
    if suf == ".pdf":
        raw = path.read_bytes()
        if len(raw) > 18 * 1024 * 1024:
            raise OCRError("PDF too large for online OCR (max 18 MB); use local OCR")
        parts.append({"inlineData": {"mimeType": "application/pdf", "data": base64.b64encode(raw).decode()}})
        try:
            from pypdf import PdfReader

            n_pages = len(PdfReader(str(path)).pages)
        except Exception:  # noqa: BLE001
            pass
        if VERTEX_MAX_PAGES and n_pages > VERTEX_MAX_PAGES:
            raise OCRError(f"Online OCR in this demo reads PDFs of up to {VERTEX_MAX_PAGES} pages "
                           f"(this one has {n_pages}); use local OCR")
    else:
        pages = _page_images(path)
        if VERTEX_MAX_PAGES and len(pages) > VERTEX_MAX_PAGES:
            raise OCRError(f"Online OCR in this demo reads up to {VERTEX_MAX_PAGES} pages per file; use local OCR")
        n_pages = len(pages)
        for img in pages:
            buf = io.BytesIO()
            _shrink(img, 2400).save(buf, format="JPEG", quality=90)
            parts.append({"inlineData": {"mimeType": "image/jpeg", "data": base64.b64encode(buf.getvalue()).decode()}})
    parts.append({"text": VERTEX_PROMPT})
    body = {"contents": [{"role": "user", "parts": parts}],
            "generationConfig": {"temperature": 0, "responseMimeType": "application/json", "responseSchema": VERTEX_SCHEMA}}
    try:
        text, model = gcp.generate(body)
        data = json.loads(text)
    except gcp.VertexError as e:
        raise OCRError(str(e)) from e
    except (json.JSONDecodeError, TypeError) as e:
        raise OCRError(f"Vertex AI returned unreadable output: {e}") from e
    lines = []
    for ln in data.get("lines", []):
        s = str(ln).rstrip()
        # no per-line scores from an LLM: lines it marked unsure get a low score, others none
        lines.append({"text": s, "conf": 0.5 if any(m in s for m in UNSURE_MARKERS) else None})
    return {"engine": "vertex", "model": f"Vertex AI {model}", "pages": n_pages,
            "handwritten": bool(data.get("handwritten")), "lines": lines}


_FREQ = r"(?:OD|BD|TDS|TID|QID|HS|SOS|STAT|BID|QHS)"
_TIDY = [
    (re.compile(r"\b(Tab|Cap|Inj|Syp|Syr|Oint)\.(?=[A-Za-z])", re.I), r"\1. "),          # "Tab.Telma" -> "Tab. Telma"
    (re.compile(rf"(\d)\s*(mg|mcg|ml|g|IU)(?={_FREQ}\b)", re.I), r"\1 \2 "),             # "40 mgOD"  -> "40 mg OD"
    (re.compile(rf"\b({_FREQ})-(?=\s*[A-Za-z])"), r"\1 -"),                                # "BD- continue" -> "BD - continue"
    (re.compile(r"\s*\|\s*"), "  "),                                                      # table cell separators
]


def tidy_line(text: str) -> str:
    """Undo spacing that OCR commonly drops in prescriptions. Only spacing changes; the raw line is kept."""
    for rx, rep in _TIDY:
        text = rx.sub(rep, text)
    return text


def run_ocr(path: Path, engine: str = "local") -> dict[str, Any]:
    """OCR one file. Returns a sidecar dict: engine, model, pages, lines[{text, conf}], text, mean_conf, seconds."""
    t = time.time()
    if engine == "vertex":
        res = _vertex(path)
    elif engine == "local":
        res = _local(path)
    else:
        raise OCRError(f"unknown OCR engine {engine!r}")
    for l in res["lines"]:
        tidy = tidy_line(l["text"])
        if tidy != l["text"]:
            l["raw"], l["text"] = l["text"], tidy
    confs = [l["conf"] for l in res["lines"] if l.get("conf") is not None and l["text"]]
    res["text"] = "\n".join(l["text"] for l in res["lines"]) + "\n"
    res["mean_conf"] = round(sum(confs) / len(confs), 3) if confs else None
    res["low_conf_lines"] = sum(1 for c in confs if c < _min_conf())
    res["seconds"] = round(time.time() - t, 1)
    res["transcribed_at"] = datetime.now(timezone.utc).isoformat(timespec="seconds")
    if not res["text"].strip():
        raise OCRError("No text found in the file (blank page, or the image is too blurry)")
    return res


def _min_conf() -> float:
    from clinitrace.config import OCR_MIN_CONF

    return OCR_MIN_CONF


def line_spans(lines: list[dict[str, Any]]) -> list[tuple[int, int, Optional[float]]]:
    """(start, end, conf) of each OCR line inside text = '\\n'.join(lines)."""
    spans, pos = [], 0
    for l in lines:
        n = len(l["text"])
        spans.append((pos, pos + n, l.get("conf")))
        pos += n + 1
    return spans
