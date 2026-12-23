"""Shared helpers for composing claims."""

from __future__ import annotations

from datetime import date
from typing import Any, Optional

FREQ_TEXT = {"OD": "once daily (OD)", "BD": "twice daily (BD)", "TDS": "three times daily (TDS)",
             "QID": "four times daily (QID)", "HS": "at bedtime (HS)", "SOS": "as needed (SOS)", "weekly": "weekly"}
SMOKING_TEXT = {"current": "current smoker", "former": "former smoker", "never": "never smoker"}
SECTION_TITLES = {
    "snapshot": "Snapshot", "allergies": "Allergies", "problems": "Problems", "medications": "Current medications",
    "changes": "Recent medication changes", "labs": "Key results", "pending": "Pending tests", "social": "Social history",
    "history": "Past and resolved", "answer": "Answer",
}


def d(iso: Optional[str]) -> str:
    if not iso:
        return "an unknown date"
    try:
        return date.fromisoformat(iso).strftime("%d %b %Y").lstrip("0")
    except ValueError:
        return iso


def cap(s: str) -> str:
    return s[:1].upper() + s[1:] if s else s


def index(rec: dict[str, Any]) -> tuple[dict[str, dict[str, Any]], dict[str, dict[str, Any]]]:
    facts = {f["fact_id"]: f for f in rec["facts"]}
    evidence = {e["evidence_id"]: e for e in rec["evidence"]}
    return facts, evidence


def evidence_for(fact_ids: list[str], facts: dict[str, dict[str, Any]]) -> list[str]:
    out: list[str] = []
    for fid in fact_ids:
        for e in facts.get(fid, {}).get("evidence_ids", []):
            if e not in out:
                out.append(e)
    return out
