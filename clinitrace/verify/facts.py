"""L7 (pre-store): every extracted fact is checked against its cited evidence before it is stored.

Facts that fail are kept in a review list, never used for summaries.
"""

from __future__ import annotations

import re

from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Check, Evidence, Fact


def _norm(s: str) -> str:
    return re.sub(r"[\s\-]+", " ", s.lower()).strip()


def _num_in(value: str, text: str) -> bool:
    if not value:
        return True
    pat = re.escape(str(value))
    return re.search(rf"(?<![\d.]){pat}(?![\d])", text) is not None


def verify_fact(f: Fact, ev_index: dict[str, Evidence]) -> Fact:
    checks: list[Check] = []
    evs = [ev_index.get(e) for e in f.evidence_ids]
    ok_cite = bool(evs) and all(e is not None and e.patient_id == f.patient_id and e.doc_id == f.doc_id for e in evs)
    checks.append(Check(name="citation", passed=ok_cite, detail="" if ok_cite else "missing or foreign evidence id"))
    text = " ".join(e.text for e in evs if e is not None)
    nt = _norm(text)

    # entity: the surface form (or any lexicon alias of the canonical name) must occur in the evidence
    if f.type in ("encounter", "social", "vital", "demographic"):
        ok_ent = ok_cite
    else:
        lx = lexicon()
        aliases = {f.surface, f.name}
        if f.type in ("medication", "allergy") and f.name in lx.drugs:
            aliases |= set(lx.drugs[f.name].get("brands", [])) | set(lx.drugs[f.name].get("synonyms", []))
        if f.type == "problem" and f.name in lx.problems:
            aliases |= set(lx.problems[f.name].get("synonyms", []))
        if f.type == "lab" and f.name in lx.labs:
            aliases |= set(lx.labs[f.name].get("synonyms", []))
        if f.type in ("test_order", "procedure") and f.name in lx.tests:
            aliases |= set(lx.tests[f.name].get("synonyms", []))
        if f.type == "allergy" and f.attrs.get("none"):
            ok_ent = bool(re.search(r"nkda|nka|no known|nil|none|no drug", nt))
        else:
            ok_ent = any(a and _norm(a) in nt for a in aliases)
    checks.append(Check(name="entity_in_source", passed=ok_ent, detail="" if ok_ent else f"'{f.surface or f.name}' not in cited text"))

    # values: doses, lab values and vitals must appear verbatim
    vals: list[str] = []
    if f.type == "medication" and f.attrs.get("dose"):
        vals = [str(f.attrs["dose"])]
    elif f.type in ("lab", "vital") and f.attrs.get("value"):
        vals = [str(f.attrs["value"])]
    ok_val = all(_num_in(v, text) for v in vals)
    checks.append(Check(name="values_in_source", passed=ok_val, detail="" if ok_val else f"value(s) {vals} not in cited text"))

    dates = {e.date for e in evs if e is not None}
    ok_date = f.date in dates or (f.date is None and not dates - {None})
    checks.append(Check(name="date_matches_source", passed=ok_date, detail="" if ok_date else f"{f.date} vs source {sorted(d for d in dates if d)}"))

    f.checks = checks
    f.verified = all(c.passed for c in checks)
    return f
