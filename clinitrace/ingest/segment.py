"""L1: split documents into sections and sentences, each with a stable Evidence ID."""

from __future__ import annotations

import re
from datetime import datetime
from typing import Optional

from clinitrace.schemas import Document, Evidence

SECTION_HEAD = re.compile(r"^\s*([A-Za-z][A-Za-z /&()-]{1,40}):\s*$")
INLINE_SECTION = re.compile(
    r"^\s*(Allerg(?:y|ies)|Drug allergy|Personal history|Family history|Past history|Social history|Current medications|"
    r"Diagnosis|Impression|Assessment|Plan|Rx|Adv|Advised|Investigations advised|Complaints|C/O|History|Medications)\s*:",
    re.IGNORECASE,
)
HEADER_KEYS = re.compile(r"^\s*(Patient|Date|Consultant|UHID|Age/Sex|Doctor|Admission date|Discharge date)\s*:", re.IGNORECASE)
# Abbreviations that end with a period but do not end a sentence.
NO_SPLIT_BEFORE = {"tab", "t", "cap", "inj", "inh", "syp", "dr", "s", "sr", "no", "vs", "mr", "mrs", "ms", "approx", "e.g", "i.e", "st", "nos"}
SENT_END = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9(])")


def parse_date(text: str) -> Optional[str]:
    text = text.strip().rstrip(".")
    for fmt in ("%d/%m/%Y", "%d-%m-%Y", "%d-%b-%Y", "%d %b %Y", "%d %B %Y", "%Y-%m-%d", "%d.%m.%Y", "%d/%m/%y"):
        try:
            return datetime.strptime(text, fmt).date().isoformat()
        except ValueError:
            continue
    return None


DATE_ANY = re.compile(r"\b(\d{1,2}[/.-]\d{1,2}[/.-]\d{2,4}|\d{1,2}[- ][A-Za-z]{3,9}[- ]\d{4}|\d{4}-\d{2}-\d{2})\b")


def find_date(text: str) -> Optional[str]:
    for m in DATE_ANY.finditer(text):
        d = parse_date(m.group(1))
        if d:
            return d
    return None


def _split_sentences(line: str, offset: int) -> list[tuple[int, int]]:
    spans, start = [], 0
    for m in SENT_END.finditer(line):
        prev = line[:m.start()].rstrip(".!?").split()
        last = prev[-1].lower() if prev else ""
        if last in NO_SPLIT_BEFORE or (len(last) == 1 and last.isalpha()) or last.isdigit():
            continue
        spans.append((start, m.start()))
        start = m.end()
    spans.append((start, len(line)))
    out = []
    for s, e in spans:
        seg = line[s:e]
        ls = len(seg) - len(seg.lstrip())
        rs = len(seg.rstrip())
        if rs > ls:
            out.append((offset + s + ls, offset + s + rs))
    return out


def segment(doc: Document, start_index: int) -> list[Evidence]:
    """Split a text document into Evidence rows. IDs continue from start_index (per patient)."""
    evs: list[Evidence] = []
    section = "header"
    pos = 0
    idx = start_index
    for raw in doc.text.splitlines(keepends=True):
        line = raw.rstrip("\r\n")
        line_start = pos
        pos += len(raw)
        if not line.strip():
            continue
        m = SECTION_HEAD.match(line)
        if m and not HEADER_KEYS.match(line):
            section = m.group(1).strip()
            continue
        im = INLINE_SECTION.match(line)
        if HEADER_KEYS.match(line) or (section == "header" and line.strip().isupper()):
            sec = "header"
        else:
            if section == "header":
                section = "body"
            sec = im.group(1) if im else section
        if doc.kind in ("csv", "fhir"):
            spans = [(line_start, line_start + len(line))]
        else:
            spans = _split_sentences(line, line_start)
        for s, e in spans:
            evs.append(Evidence(evidence_id=f"E{idx}", doc_id=doc.doc_id, patient_id=doc.patient_id, start=s, end=e,
                                text=doc.text[s:e], section=sec, date=doc.date))
            idx += 1
    return evs
