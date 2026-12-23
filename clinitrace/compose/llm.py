"""LLM composer: writes fluent atomic claims, each citing fact IDs. Output is then verified.

The LLM sees only verified facts and derived state, never the raw chart, and must cite a fact ID
for every sentence. Anything it cannot cite must be written as "Not documented: ...".
"""

from __future__ import annotations

import json
from typing import Any

from clinitrace.compose.common import FREQ_TEXT, d, evidence_for, index
from clinitrace.compose.template import VIEWS
from clinitrace.llm.client import generate_json
from clinitrace.schemas import Claim

SYSTEM = """You write concise patient summaries for qualified clinicians (decision support, not diagnosis).
Rules:
- Use ONLY the facts provided. Never add drugs, doses, values, dates, diagnoses or advice that are not in them.
- Each claim is ONE short atomic statement (one drug, one problem, one result, one allergy, one change).
- Every claim must cite the fact_ids it is based on (e.g. ["F12"]). Cite the most recent relevant fact.
- Use current_state to decide what is current. Never present a stopped or completed drug as current.
- If allergy status or smoking status is absent from the facts, write a claim "Not documented: allergy status" (or smoking status) with kind "not_documented" and no fact_ids.
- Keep generic drug names; you may add the brand in brackets if the fact shows it.
- Use dd Mon yyyy dates, exactly as in the facts.
- Write every claim as ONE complete, plain English sentence with a subject and a verb, never a fragment or a label.
  Use full drug and problem names (no abbreviations like DM, HTN). Write frequencies as "twice daily (BD)" etc.
  Good examples:
    "Metformin 1000 mg twice daily (BD) is a current medication."
    "Type 2 diabetes mellitus is an active problem."
    "The patient has a recorded allergy to penicillin (urticaria)."
    "No known drug allergies (NKDA) were recorded on 12 Jun 2026."
    "HbA1c was 9.0 % on 12 Jun 2026, which is high."
    "Aceclofenac was stopped on 18 Aug 2026 because of gastritis."
    "HbA1c was ordered on 8 Oct 2026 and no result is found in the record."
    "The patient is a former smoker."
  Bad examples (fragments): "Type 2 DM", "Smoker", "HbA1c 9.0 %", "Penicillin: urticaria"."""

SCHEMA = {
    "type": "OBJECT",
    "properties": {
        "claims": {
            "type": "ARRAY",
            "items": {
                "type": "OBJECT",
                "properties": {
                    "section": {"type": "STRING", "enum": ["snapshot", "allergies", "problems", "medications", "changes",
                                                            "labs", "pending", "social", "history"]},
                    "text": {"type": "STRING"},
                    "fact_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
                    "kind": {"type": "STRING", "enum": ["fact", "not_documented"]},
                },
                "required": ["section", "text", "fact_ids", "kind"],
            },
        }
    },
    "required": ["claims"],
}


def fact_table(rec: dict[str, Any]) -> list[dict[str, Any]]:
    rows = []
    for f in rec["facts"]:
        if f["type"] in ("vital",):
            continue
        if f["type"] == "problem" and f["assertion"] != "present" and f["assertion"] != "historical":
            continue
        rows.append({"id": f["fact_id"], "type": f["type"], "name": f["name"], "as_written": f["surface"],
                     "date": d(f["date"]), "assertion": f["assertion"],
                     **{k: v for k, v in f["attrs"].items() if v not in ("", None) and k not in ("icd10",)}})
    return rows


def state_digest(rec: dict[str, Any]) -> dict[str, Any]:
    st = rec["state"]
    return {
        "medications": [{"name": m["name"], "status": m["status"], "dose": m["dose"],
                         "frequency": FREQ_TEXT.get(m["frequency"], m["frequency"]), "last_fact_id": m["fact_ids"][-1] if m["fact_ids"] else "",
                         "stopped_on": d(m["stopped_on"]) if m["stopped_on"] else None, "reason": m["reason"]} for m in st["medications"]],
        "problems": [{"name": p["name"], "status": p["status"], "fact_ids": [p["fact_ids"][0], p["fact_ids"][-1]]} for p in st["problems"]],
        "allergy_status": st["allergies"]["status"],
        "pending_tests": [{"test": p["test"], "ordered_on": d(p["ordered_on"]), "fact_id": p["fact_id"]} for p in st["pending_tests"]],
        "smoking": st["social"]["smoking"]["value"] if st["social"]["smoking"] else None,
    }


def compose_llm(rec: dict[str, Any], view: str = "2min") -> list[Claim]:
    facts, _ = index(rec)
    sections = VIEWS.get(view, VIEWS["2min"])
    prompt = (
        f"Write the '{view}' summary using these sections in order: {sections}.\n"
        + ("Keep it very short: only the most important items.\n" if view == "30s" else "")
        + "FACTS (verified, each with an id):\n" + json.dumps(fact_table(rec), ensure_ascii=False)
        + "\n\nCURRENT_STATE (derived from the facts):\n" + json.dumps(state_digest(rec), ensure_ascii=False)
    )
    out = generate_json(SYSTEM, prompt, SCHEMA)
    claims = []
    for i, c in enumerate(out["claims"], 1):
        fids = [f for f in c.get("fact_ids", []) if isinstance(f, str)]
        claims.append(Claim(claim_id=f"L{i}", section=c["section"], text=c["text"].strip(), fact_ids=fids,
                            evidence_ids=evidence_for(fids, facts), kind=c.get("kind", "fact")))
    return claims
