"""Optional LLM extraction pass (strict JSON). Adds facts the rules missed.

Every LLM fact must cite one evidence ID and pass the same fact verifier as rule facts
(entity and values must literally appear in the cited sentence), so an invented fact is
rejected before it reaches the store.
"""

from __future__ import annotations

import json
from typing import Any

from clinitrace.llm.client import LLMUnavailable, generate_json
from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Document, Evidence, Fact

SYSTEM = """You extract clinical facts from numbered sentences of ONE note. Output JSON only.
For each fact give: evidence_id (the sentence it comes from), type, name (as written), assertion, and attributes.
Types: medication, problem, allergy, lab, test_order.
assertion: present | negated | historical | family | hypothetical.
medication attrs: action (start|continue|change|stop), dose (number only), unit, frequency (OD|BD|TDS|QID|HS|SOS).
lab attrs: value (number only), unit.  allergy attrs: reaction.
Do not infer anything that is not written in the sentence."""

SCHEMA = {"type": "OBJECT", "properties": {"facts": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
    "evidence_id": {"type": "STRING"},
    "type": {"type": "STRING", "enum": ["medication", "problem", "allergy", "lab", "test_order"]},
    "name": {"type": "STRING"},
    "assertion": {"type": "STRING", "enum": ["present", "negated", "historical", "family", "hypothetical"]},
    "action": {"type": "STRING"}, "dose": {"type": "STRING"}, "unit": {"type": "STRING"},
    "frequency": {"type": "STRING"}, "value": {"type": "STRING"}, "reaction": {"type": "STRING"}},
    "required": ["evidence_id", "type", "name", "assertion"]}}}, "required": ["facts"]}


def _canonical(type_: str, name: str) -> str:
    lx = lexicon()
    matcher = {"medication": lx.drug, "allergy": lx.drug, "problem": lx.problem, "lab": lx.lab, "test_order": lx.test}[type_]
    hits = matcher.find(name)
    return hits[0].canonical if hits else name.strip().lower()


def extract_with_llm(docs: list[Document], evidence: list[Evidence], existing: list[Fact]) -> list[Fact]:
    have = {(f.evidence_ids[0] if f.evidence_ids else "", f.type, f.name) for f in existing}
    ev_by_id = {e.evidence_id: e for e in evidence}
    out: list[Fact] = []
    for doc in docs:
        if doc.kind in ("csv", "fhir"):
            continue
        sents = [e for e in evidence if e.doc_id == doc.doc_id and e.section != "header"]
        prompt = "\n".join(f"[{e.evidence_id}] ({e.section}) {e.text}" for e in sents)
        try:
            res = generate_json(SYSTEM, prompt, SCHEMA)
        except LLMUnavailable:
            return out
        for r in res["facts"]:
            ev = ev_by_id.get(r["evidence_id"])
            if ev is None or ev.doc_id != doc.doc_id:
                # keep it so the verifier rejects it visibly (citation check fails)
                ev_id, date = r["evidence_id"], doc.date
            else:
                ev_id, date = ev.evidence_id, ev.date
            name = _canonical(r["type"], r["name"])
            if (ev_id, r["type"], name) in have:
                continue
            attrs: dict[str, Any] = {}
            if r["type"] == "medication":
                attrs = {"action": r.get("action", "continue") or "continue", "dose": r.get("dose", ""), "unit": r.get("unit", ""),
                         "frequency": r.get("frequency", ""), "route": ""}
            elif r["type"] == "lab":
                attrs = {"value": r.get("value", ""), "unit": r.get("unit", ""), "flag": ""}
            elif r["type"] == "allergy":
                attrs = {"reaction": r.get("reaction", "")}
            elif r["type"] == "problem":
                attrs = {"icd10": lexicon().problem_icd(name)}
            out.append(Fact(patient_id=doc.patient_id, type=r["type"], name=name, surface=r["name"], attrs=attrs,
                            assertion=r["assertion"], date=date, doc_id=doc.doc_id, evidence_ids=[ev_id],
                            extractor="llm", confidence=0.7))
            have.add((ev_id, r["type"], name))
    return out


def debug_dump(facts: list[Fact]) -> str:
    return json.dumps([f.model_dump() for f in facts], indent=1)
