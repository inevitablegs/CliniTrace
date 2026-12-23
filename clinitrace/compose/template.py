"""Deterministic composer: atomic cited claims built directly from the derived state.

Works fully offline. Every claim cites the fact(s) it was built from.
"""

from __future__ import annotations

from typing import Any

from clinitrace.compose.common import FREQ_TEXT, SMOKING_TEXT, cap, d, evidence_for, index
from clinitrace.schemas import Claim

VIEWS = {
    "30s": ["snapshot", "allergies", "problems", "medications", "pending"],
    "2min": ["snapshot", "allergies", "problems", "medications", "changes", "labs", "pending", "social"],
    "full": ["snapshot", "allergies", "problems", "medications", "changes", "labs", "pending", "social", "history"],
}


def _med_line(m: dict[str, Any]) -> str:
    bits = [cap(m["name"])]
    if m["surface"] and m["surface"].lower() != m["name"].lower():
        bits.append(f"({m['surface']})")
    if m["dose"]:
        bits.append(m["dose"])
    if m["frequency"]:
        bits.append(FREQ_TEXT.get(m["frequency"], m["frequency"]))
    return " ".join(bits)


def _dose_fact(m: dict[str, Any]) -> list[str]:
    """Latest mention, plus the mention that set the current dose if different."""
    ids = []
    for h in reversed(m["history"]):
        if h["action"] != "stop" and h["fact_id"]:
            ids.append(h["fact_id"])
            break
    for field in ("dose", "frequency"):
        for h in reversed(m["history"]):
            if h["action"] != "stop" and h.get(field) and h["fact_id"]:
                if h["fact_id"] not in ids:
                    ids.append(h["fact_id"])
                break
    return ids


def compose_template(rec: dict[str, Any], view: str = "2min") -> list[Claim]:
    facts, _ = index(rec)
    st = rec["state"]
    claims: list[Claim] = []

    def add(section: str, text: str, fids: list[str], kind: str = "fact") -> None:
        fids = [f for f in dict.fromkeys(fids) if f]
        claims.append(Claim(claim_id=f"C{len(claims) + 1}", section=section, text=text, fact_ids=fids,
                            evidence_ids=evidence_for(fids, facts), kind=kind))

    sections = VIEWS.get(view, VIEWS["2min"])
    active_probs = [p for p in st["problems"] if p["status"] == "active"]
    active_meds = [m for m in st["medications"] if m["status"] == "active"]

    if "snapshot" in sections:
        demo = next((f for f in rec["facts"] if f["type"] == "demographic"), None)
        if demo:
            sex = {"M": "male", "F": "female"}.get(demo["attrs"]["sex"], "")
            add("snapshot", f"{demo['attrs']['age']}-year-old {sex}.", [demo["fact_id"]])
        encs = [f for f in rec["facts"] if f["type"] == "encounter" and f["date"]]
        if encs:
            encs.sort(key=lambda f: f["date"])
            last = encs[-1]
            add("snapshot", f"Latest documented visit: {d(last['date'])} ({last['attrs'].get('title', '')}).", [last["fact_id"]])

    if "allergies" in sections:
        al = st["allergies"]
        if al["allergies"]:
            for a in al["allergies"]:
                rx = f" ({a['reaction']})" if a["reaction"] else ""
                add("allergies", f"Allergy to {a['substance']}{rx} was recorded on {d(a['recorded'])}.", a["fact_ids"])
        elif al["nkda"]:
            n = al["nkda"][-1]
            add("allergies", f"No known drug allergies (NKDA), documented {d(n['date'])}.", [n["fact_id"]])
        else:
            add("allergies", "Not documented: allergy status.", [], kind="not_documented")

    if "problems" in sections:
        for p in active_probs:
            code = f" ({p['icd10']})" if p["icd10"] else ""
            add("problems", f"{cap(p['name'])}{code} is an active problem, last documented {d(p['last_seen'])}.",
                [p["fact_ids"][-1]])

    if "medications" in sections:
        if not active_meds:
            add("medications", "Not documented: any current medication.", [], kind="not_documented")
        for m in active_meds:
            add("medications", f"{_med_line(m)} is a current medication, last documented {d(m['last_seen'])}.", _dose_fact(m))

    if "changes" in sections:
        latest_note = st.get("latest_note")
        enc_dates = sorted({f["date"] for f in rec["facts"] if f["type"] == "encounter" and f["date"]})
        window_start = enc_dates[-2] if len(enc_dates) >= 2 else (enc_dates[0] if enc_dates else None)
        for m in st["medications"]:
            prev_dose = None
            for h in m["history"]:
                dose_txt = " ".join(x for x in [f"{h['dose']} {h['unit']}".strip(), FREQ_TEXT.get(h["frequency"], h["frequency"])] if x)
                recent = window_start and (h["date"] or "") >= window_start
                if h["action"] == "stop" and recent:
                    rsn = f" (reason: {h['reason']})" if h.get("reason") else ""
                    add("changes", f"{cap(m['name'])} stopped on {d(h['date'])}{rsn}.", [h["fact_id"]])
                elif h["action"] == "start" and recent:
                    add("changes", f"{cap(m['name'])} started on {d(h['date'])}" + (f" at {dose_txt}" if dose_txt else "") + ".", [h["fact_id"]])
                elif h["action"] == "change" and recent:
                    add("changes", f"{cap(m['name'])} dose changed to {dose_txt} on {d(h['date'])}.", [h["fact_id"]])
                elif (h["action"] == "continue" and recent and h["dose"] and prev_dose
                      and h["dose"] != prev_dose[0]):
                    # written again at a different dose without saying "change" (common in handwritten Rx)
                    old_txt = f"{prev_dose[0]} {prev_dose[1]}".strip()
                    add("changes", f"{cap(m['name'])} dose changed from {old_txt} to {dose_txt} on {d(h['date'])}.",
                        [prev_dose[2], h["fact_id"]])
                if h["dose"]:
                    prev_dose = (h["dose"], h["unit"], h["fact_id"])
            if m["status"] == "completed":
                start = next((h for h in reversed(m["history"]) if h["action"] != "stop"), None)
                if start and start.get("course_end"):
                    days = facts[start["fact_id"]]["attrs"].get("duration_days", "")
                    add("changes", f"{cap(m['name'])} was a {days}-day course started on {d(start['date'])}; the course is complete.", [start["fact_id"]])
        _ = latest_note

    if "labs" in sections:
        for name, e in st["labs"].items():
            l = e["latest"]
            flag = f" ({l['flag']})" if l["flag"] and l["flag"] != "normal" else ""
            add("labs", f"{name} {l['value']} {l['unit']}".strip() + f" on {d(l['date'])}{flag}.", [l["fact_id"]])
        for name, e in st["results"].items():
            l = e["latest"]
            add("labs", f"{name} on {d(l['date'])}: {l['value']}.", [l["fact_id"]])

    if "pending" in sections:
        for p in st["pending_tests"]:
            add("pending", f"{p['test']} ordered on {d(p['ordered_on'])}; no result found in the record.", [p["fact_id"]])

    if "social" in sections:
        sm = st["social"]["smoking"]
        if sm:
            add("social", f"Smoking: {SMOKING_TEXT.get(sm['value'], sm['value'])}, documented {d(sm['date'])}.", [sm["fact_id"]])
        else:
            add("social", "Not documented: smoking status.", [], kind="not_documented")

    if "history" in sections:
        for p in st["problems"]:
            if p["status"] in ("resolved", "historical"):
                add("history", f"{cap(p['name'])} is a {p['status']} problem, last documented {d(p['last_seen'])}.", [p["fact_ids"][-1]])
        for m in st["medications"]:
            if m["status"] == "stopped":
                stop = next((h for h in reversed(m["history"]) if h["action"] == "stop"), None)
                rsn = f" (reason: {m['reason']})" if m["reason"] else ""
                add("history", f"{cap(m['name'])}: stopped on {d(m['stopped_on'])}{rsn}.", [stop["fact_id"]] if stop else [])
    return claims
