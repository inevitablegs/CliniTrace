"""L4: derive the current clinical state from verified facts.

Current drug state is computed by replaying medication events in date order
(start / continue / change / stop, fixed-length courses). Problems, allergies,
pending tests, latest labs and the timeline are derived the same way.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from typing import Any, Optional

from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Evidence, Fact, MedState, ProblemState, TimelineEvent


def _order_key(f: Fact, ev_order: dict[str, int]) -> tuple[str, int]:
    first = min((ev_order.get(e, 10**9) for e in f.evidence_ids), default=10**9)
    return (f.date or "0000-00-00", first)


def medication_state(facts: list[Fact], ev_order: dict[str, int], as_of: Optional[str]) -> list[MedState]:
    by_name: dict[str, list[Fact]] = defaultdict(list)
    for f in facts:
        if f.type == "medication" and f.assertion == "present":
            by_name[f.name].append(f)
    out: list[MedState] = []
    for name, fs in by_name.items():
        fs.sort(key=lambda f: _order_key(f, ev_order))
        st = MedState(name=name, status="unclear")
        for f in fs:
            a = f.attrs
            action = a.get("action", "continue")
            st.history.append({"date": f.date, "action": action, "dose": a.get("dose", ""), "unit": a.get("unit", ""),
                               "frequency": a.get("frequency", ""), "fact_id": f.fact_id, "evidence_ids": f.evidence_ids,
                               "reason": a.get("reason", "")})
            st.fact_ids.append(f.fact_id)
            st.last_seen = f.date
            if action == "stop":
                st.status, st.stopped_on, st.reason = "stopped", f.date, a.get("reason", "")
                st.evidence_ids = list(f.evidence_ids)
                continue
            restarted = st.status in ("stopped", "completed", "unclear")
            if restarted:
                st.since = f.date
            st.status = "active"
            st.stopped_on, st.reason = None, ""
            if a.get("dose"):
                st.dose = f"{a['dose']} {a.get('unit', '')}".strip()
            elif restarted:
                st.dose = ""
            if a.get("frequency"):
                st.frequency = a["frequency"]
            if a.get("route"):
                st.route = a["route"]
            st.surface = f.surface
            st.evidence_ids = list(f.evidence_ids)
            dur = a.get("duration_days")
            st.history[-1]["course_end"] = None
            if dur and f.date:
                end = (date.fromisoformat(f.date) + timedelta(days=int(dur))).isoformat()
                st.history[-1]["course_end"] = end
        # fixed-length course finished before the latest record?
        last = st.history[-1] if st.history else {}
        if st.status == "active" and last.get("course_end") and as_of and last["course_end"] <= as_of:
            st.status = "completed"
            st.stopped_on = last["course_end"]
        out.append(st)
    order = {"active": 0, "unclear": 1, "stopped": 2, "completed": 3}
    out.sort(key=lambda m: (order[m.status], m.name))
    return out


def problem_state(facts: list[Fact], ev_order: dict[str, int]) -> list[ProblemState]:
    by: dict[str, list[Fact]] = defaultdict(list)
    for f in facts:
        if f.type == "problem" and f.assertion in ("present", "historical"):
            by[f.name].append(f)
    out = []
    for name, fs in by.items():
        fs.sort(key=lambda f: _order_key(f, ev_order))
        ps = ProblemState(name=name, icd10=fs[0].attrs.get("icd10", ""), first_seen=fs[0].date, last_seen=fs[-1].date,
                          fact_ids=[f.fact_id for f in fs], evidence_ids=[e for f in fs for e in f.evidence_ids])
        latest = fs[-1]
        if latest.attrs.get("status") == "resolved":
            ps.status = "resolved"
        elif all(f.assertion == "historical" for f in fs):
            ps.status = "historical"
        else:
            ps.status = "active"
        out.append(ps)
    order = {"active": 0, "historical": 1, "resolved": 2}
    out.sort(key=lambda p: (order[p.status], p.first_seen or "", p.name))
    return out


def allergy_state(facts: list[Fact], ev_order: dict[str, int]) -> dict[str, Any]:
    allergies: dict[str, dict[str, Any]] = {}
    nkda: list[Fact] = []
    for f in sorted((f for f in facts if f.type == "allergy"), key=lambda f: _order_key(f, ev_order)):
        if f.attrs.get("none"):
            nkda.append(f)
            continue
        a = allergies.setdefault(f.name, {"substance": f.name, "surface": f.surface, "reaction": "", "recorded": f.date,
                                          "fact_ids": [], "evidence_ids": []})
        if f.attrs.get("reaction"):
            a["reaction"] = f.attrs["reaction"]
        a["fact_ids"].append(f.fact_id)
        a["evidence_ids"].extend(f.evidence_ids)
    status = "documented" if allergies else ("nkda" if nkda else "not_documented")
    return {
        "status": status,
        "allergies": list(allergies.values()),
        "nkda": [{"date": f.date, "fact_id": f.fact_id, "evidence_ids": f.evidence_ids} for f in nkda],
        # NKDA recorded earlier but an allergy recorded later (or vice versa) -> worth showing
        "conflict": bool(allergies and nkda),
    }


def latest_by_name(facts: list[Fact], type_: str, ev_order: dict[str, int]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for f in sorted((f for f in facts if f.type == type_), key=lambda f: _order_key(f, ev_order)):
        entry = out.setdefault(f.name, {"name": f.name, "series": []})
        point = {"date": f.date, "value": f.attrs.get("value", f.attrs.get("result", "")), "unit": f.attrs.get("unit", ""),
                 "flag": f.attrs.get("flag", ""), "fact_id": f.fact_id, "evidence_ids": f.evidence_ids}
        # the same lab often appears in the CSV and is copied into the note: keep one point per (date, value)
        if not any(p["date"] == point["date"] and p["value"] == point["value"] for p in entry["series"]):
            entry["series"].append(point)
        else:
            for p in entry["series"]:
                if p["date"] == point["date"] and p["value"] == point["value"]:
                    p["evidence_ids"] = sorted(set(p["evidence_ids"]) | set(point["evidence_ids"]), key=lambda x: int(x[1:]))
        entry["latest"] = entry["series"][-1]
    return out


def pending_tests(facts: list[Fact], ev_order: dict[str, int]) -> list[dict[str, Any]]:
    """A test order is pending until a result for it appears with a later date."""
    lx = lexicon()
    results = [(f.name, f.date or "") for f in facts if f.type in ("lab", "procedure")]
    orders: dict[str, Fact] = {}
    for f in sorted((f for f in facts if f.type == "test_order"), key=lambda f: _order_key(f, ev_order)):
        orders[f.name] = f  # keep the latest order per test
    out = []
    for name, f in orders.items():
        targets = set(lx.test_results(name))
        done = any(r in targets and d > (f.date or "") for r, d in results)
        if not done:
            out.append({"test": name, "ordered_on": f.date, "fact_id": f.fact_id, "evidence_ids": f.evidence_ids})
    return sorted(out, key=lambda x: (x["ordered_on"] or "", x["test"]))


def social_state(facts: list[Fact], ev_order: dict[str, int]) -> dict[str, Any]:
    sm = sorted((f for f in facts if f.type == "social" and f.name == "smoking status"), key=lambda f: _order_key(f, ev_order))
    if not sm:
        return {"smoking": None}
    f = sm[-1]
    return {"smoking": {"value": f.attrs.get("value"), "date": f.date, "fact_id": f.fact_id, "evidence_ids": f.evidence_ids}}


def timeline(facts: list[Fact], meds: list[MedState], problems: list[ProblemState], ev_order: dict[str, int]) -> list[TimelineEvent]:
    ev: list[TimelineEvent] = []
    for f in facts:
        if f.type == "encounter":
            ev.append(TimelineEvent(date=f.date, kind="encounter", label=f"{f.attrs.get('title', f.name)}"
                                    + (f" ({f.attrs.get('provider')})" if f.attrs.get("provider") else ""),
                                    fact_ids=[f.fact_id], evidence_ids=f.evidence_ids, doc_id=f.doc_id))
    for m in meds:
        prev_dose = None
        for h in m.history:
            dose = " ".join(x for x in [f"{h['dose']} {h['unit']}".strip(), h["frequency"]] if x)
            if h["action"] == "stop":
                label = f"Stopped {m.name}" + (f" ({h['reason']})" if h.get("reason") else "")
            elif h["action"] == "start":
                label = f"Started {m.name} {dose}".strip()
            elif prev_dose is None:
                # first mention without a start verb ("Continue T. Metformin"): already being taken
                label = (f"Changed {m.name} to {dose}" if h["action"] == "change" else f"Continued {m.name} {dose}").strip()
            elif h["action"] == "change" or (h["dose"] and prev_dose and h["dose"] != prev_dose):
                label = f"Changed {m.name} to {dose}".strip()
            else:
                prev_dose = h["dose"] or prev_dose
                continue
            prev_dose = h["dose"] or prev_dose
            ev.append(TimelineEvent(date=h["date"], kind="medication", label=label, fact_ids=[h["fact_id"]],
                                    evidence_ids=h["evidence_ids"]))
    for p in problems:
        ev.append(TimelineEvent(date=p.first_seen, kind="problem", label=f"{p.name} first documented"
                                + (" (historical)" if p.status == "historical" else ""),
                                fact_ids=p.fact_ids[:1], evidence_ids=p.evidence_ids[:1]))
    seen_lab = set()
    for f in sorted(facts, key=lambda f: _order_key(f, ev_order)):
        if f.type == "lab":
            key = (f.name, f.date, f.attrs.get("value"))
            if key in seen_lab:
                continue
            seen_lab.add(key)
            flag = f.attrs.get("flag", "")
            ev.append(TimelineEvent(date=f.date, kind="lab", label=f"{f.name} {f.attrs.get('value')} {f.attrs.get('unit', '')}".strip()
                                    + (f" ({flag})" if flag and flag != "normal" else ""), fact_ids=[f.fact_id], evidence_ids=f.evidence_ids))
        elif f.type == "procedure":
            ev.append(TimelineEvent(date=f.date, kind="result", label=f"{f.name}: {f.attrs.get('result', '')}", fact_ids=[f.fact_id], evidence_ids=f.evidence_ids))
        elif f.type == "test_order":
            ev.append(TimelineEvent(date=f.date, kind="order", label=f"{f.name} ordered", fact_ids=[f.fact_id], evidence_ids=f.evidence_ids))
        elif f.type == "allergy" and not f.attrs.get("none"):
            ev.append(TimelineEvent(date=f.date, kind="allergy", label=f"Allergy recorded: {f.name}"
                                    + (f" ({f.attrs['reaction']})" if f.attrs.get("reaction") else ""), fact_ids=[f.fact_id], evidence_ids=f.evidence_ids))
    kind_order = {"encounter": 0, "allergy": 1, "problem": 2, "medication": 3, "lab": 4, "result": 5, "order": 6}
    ev.sort(key=lambda e: (e.date or "0000", kind_order.get(e.kind, 9)))
    return ev


def build_state(facts: list[Fact], evidence: list[Evidence], docs_dates: list[Optional[str]]) -> dict[str, Any]:
    ev_order = {e.evidence_id: i for i, e in enumerate(evidence)}
    as_of = max((d for d in docs_dates if d), default=None)
    meds = medication_state(facts, ev_order, as_of)
    probs = problem_state(facts, ev_order)
    note_dates = sorted({f.date for f in facts if f.type == "encounter" and f.date})
    latest_note = note_dates[-1] if note_dates else None
    return {
        "as_of": as_of,
        "latest_note": latest_note,
        "medications": [m.model_dump() for m in meds],
        "problems": [p.model_dump() for p in probs],
        "allergies": allergy_state(facts, ev_order),
        "labs": latest_by_name(facts, "lab", ev_order),
        "results": latest_by_name(facts, "procedure", ev_order),
        "vitals": latest_by_name(facts, "vital", ev_order),
        "pending_tests": pending_tests(facts, ev_order),
        "social": social_state(facts, ev_order),
        "timeline": [t.model_dump() for t in timeline(facts, meds, probs, ev_order)],
    }
