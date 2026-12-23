"""Missing-information and safety alerts from YAML rules (deterministic)."""

from __future__ import annotations

from functools import lru_cache
from typing import Any, Callable, Iterator

import yaml

from clinitrace.config import PKG
from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Alert

Hit = tuple[dict[str, Any], list[str], list[str]]  # (format params, fact_ids, evidence_ids)
CHECKS: dict[str, Callable[..., Iterator[Hit]]] = {}


def check(fn: Callable[..., Iterator[Hit]]) -> Callable[..., Iterator[Hit]]:
    CHECKS[fn.__name__] = fn
    return fn


@lru_cache(maxsize=1)
def rules() -> list[dict[str, Any]]:
    with open(PKG / "alerts" / "rules.yaml", encoding="utf-8") as f:
        return [r for r in yaml.safe_load(f) if r.get("enabled", True)]


def _fmt_date(d: Any) -> str:
    return d or "unknown date"


@check
def allergy_not_documented(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    if rec["state"]["allergies"]["status"] == "not_documented":
        yield {}, [], []


@check
def allergy_conflict(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    lx = lexicon()
    for a in rec["state"]["allergies"]["allergies"]:
        for m in rec["state"]["medications"]:
            if not lx.allergy_covers(a["substance"], m["name"]):
                continue
            for h in m["history"]:
                if h["action"] == "stop":
                    continue
                after_allergy = a["recorded"] is None or (h["date"] or "") >= a["recorded"]
                if after_allergy or m["status"] == "active":
                    yield ({"_subject": m["name"], "drug": m["surface"] or m["name"], "date": _fmt_date(h["date"]), "allergen": a["surface"] or a["substance"],
                            "reaction": a["reaction"] or "reaction not stated"},
                           a["fact_ids"] + [h["fact_id"]], a["evidence_ids"] + h["evidence_ids"])
                    break


@check
def nkda_contradiction(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    al = rec["state"]["allergies"]
    if al["conflict"]:
        n = al["nkda"][-1]
        for a in al["allergies"]:
            yield ({"_subject": a["substance"], "nkda_date": _fmt_date(n["date"]), "allergen": a["surface"] or a["substance"], "allergy_date": _fmt_date(a["recorded"])},
                   [n["fact_id"]] + a["fact_ids"], n["evidence_ids"] + a["evidence_ids"])


@check
def pending_tests(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    for p in rec["state"]["pending_tests"]:
        yield {"_subject": p["test"], "test": p["test"], "date": _fmt_date(p["ordered_on"])}, [p["fact_id"]], p["evidence_ids"]


@check
def med_missing_field(rec: dict[str, Any], field: str = "dose", **_: Any) -> Iterator[Hit]:
    for m in rec["state"]["medications"]:
        for h in m["history"]:
            if h["action"] in ("start", "continue", "change") and not h.get(field):
                if field == "frequency" and h.get("dose") and m["name"] in ("salbutamol",):
                    continue
                yield {"_subject": m["name"], "drug": m["surface"] or m["name"], "date": _fmt_date(h["date"])}, [h["fact_id"]], h["evidence_ids"]


@check
def lab_with_drug_class(rec: dict[str, Any], lab: str, above: float, classes: list[str], **_: Any) -> Iterator[Hit]:
    lx = lexicon()
    entry = rec["state"]["labs"].get(lab)
    if not entry:
        return
    latest = entry["latest"]
    alerted: set[str] = set()
    for pt in reversed(entry["series"]):  # most recent high value first; one alert per drug
        try:
            v = float(pt["value"])
        except (TypeError, ValueError):
            continue
        if v <= above:
            continue
        for m in rec["state"]["medications"]:
            cls = lx.drug_class(m["name"])
            if cls not in classes:
                continue
            on_at_time = False
            for h in m["history"]:
                if (h["date"] or "") <= (pt["date"] or ""):
                    on_at_time = h["action"] != "stop"
            # also: the latest value is high and the drug is current now (e.g. lab dated just before the note
            # that says "continue")
            current_now = pt is entry["series"][-1] and m["status"] == "active"
            if (on_at_time or current_now) and m["name"] not in alerted:
                alerted.add(m["name"])
                yield ({"_subject": m["name"], "value": f"{pt['value']} {pt['unit']}".strip(), "date": _fmt_date(pt["date"]), "drug": m["surface"] or m["name"],
                        "drug_class": cls.upper(), "latest": f"{latest['value']} {latest['unit']} on {latest['date']}"},
                       [pt["fact_id"], *m["fact_ids"][-1:]], pt["evidence_ids"] + m["evidence_ids"])


@check
def drug_class_with_problem(rec: dict[str, Any], classes: list[str], problem: str, **_: Any) -> Iterator[Hit]:
    lx = lexicon()
    prob = next((p for p in rec["state"]["problems"] if p["name"] == problem and p["status"] == "active"), None)
    if not prob:
        return
    for m in rec["state"]["medications"]:
        if m["status"] == "active" and lx.drug_class(m["name"]) in classes:
            yield {"_subject": m["name"], "drug": m["surface"] or m["name"]}, m["fact_ids"][-1:] + prob["fact_ids"][-1:], m["evidence_ids"] + prob["evidence_ids"][-1:]


@check
def duplicate_class(rec: dict[str, Any], classes: list[str], **_: Any) -> Iterator[Hit]:
    lx = lexicon()
    by: dict[str, list[dict[str, Any]]] = {}
    for m in rec["state"]["medications"]:
        if m["status"] == "active":
            by.setdefault(lx.drug_class(m["name"]), []).append(m)
    for cls, ms in by.items():
        if cls in classes and len(ms) > 1:
            yield ({"_subject": cls, "drug_class": cls.upper(), "drugs": ", ".join(m["name"] for m in ms)},
                   [f for m in ms for f in m["fact_ids"][-1:]], [e for m in ms for e in m["evidence_ids"]])


@check
def med_not_in_latest_note(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    latest = rec["state"].get("latest_note")
    if not latest:
        return
    for m in rec["state"]["medications"]:
        if m["status"] == "active" and (m["last_seen"] or "") < latest:
            yield {"_subject": m["name"], "drug": m["surface"] or m["name"], "date": latest}, m["fact_ids"][-1:], m["evidence_ids"]


@check
def social_not_documented(rec: dict[str, Any], item: str = "smoking", **_: Any) -> Iterator[Hit]:
    if rec["state"]["social"].get(item) is None:
        yield {}, [], []


@check
def abnormal_lab_unaddressed(rec: dict[str, Any], labs: list[str], **_: Any) -> Iterator[Hit]:
    for name in labs:
        e = rec["state"]["labs"].get(name)
        if e and e["latest"]["flag"] in ("high", "low"):
            l = e["latest"]
            yield ({"lab": name, "value": l["value"], "unit": l["unit"], "flag": l["flag"], "date": _fmt_date(l["date"])},
                   [l["fact_id"]], l["evidence_ids"])


@check
def undated_documents(rec: dict[str, Any], **_: Any) -> Iterator[Hit]:
    for d in rec["documents"]:
        if not d.get("date") and d["kind"] not in ("fhir",):
            yield {"doc": d["title"] or d["doc_id"]}, [], []


def run_alerts(rec: dict[str, Any]) -> list[Alert]:
    out: list[Alert] = []
    for r in rules():
        fn = CHECKS[r["check"]]
        for params, fids, eids in fn(rec, **(r.get("params") or {})):
            out.append(Alert(alert_id=f"A{len(out) + 1}", rule=r["id"], severity=r["severity"], subject=params.get("_subject", ""),
                             message=r["message"].format(**params), fact_ids=[f for f in fids if f],
                             evidence_ids=list(dict.fromkeys(eids))))
    sev = {"high": 0, "medium": 1, "low": 2}
    out.sort(key=lambda a: sev[a.severity])
    for i, a in enumerate(out, 1):
        a.alert_id = f"A{i}"
    return out
