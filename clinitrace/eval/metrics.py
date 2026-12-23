"""Extraction, state and alert metrics against gold labels (labels known by construction).

Gold grading is independent of the verifier: the verifier never grades itself.
"""

from __future__ import annotations

import math
from collections import Counter, defaultdict
from typing import Any, Iterable

TYPES = ["medication", "problem", "allergy", "lab", "test_order", "procedure", "vital", "social", "encounter"]


def prf(tp: int, fp: int, fn: int) -> dict[str, Any]:
    p = tp / (tp + fp) if tp + fp else 1.0
    r = tp / (tp + fn) if tp + fn else 1.0
    f = 2 * p * r / (p + r) if p + r else 0.0
    return {"tp": tp, "fp": fp, "fn": fn, "precision": round(p, 4), "recall": round(r, 4), "f1": round(f, 4)}


def wilson(k: int, n: int, z: float = 1.96) -> list[float]:
    """95% Wilson score interval for a proportion k/n."""
    if n == 0:
        return [0.0, 1.0]
    p = k / n
    d = 1 + z * z / n
    c = (p + z * z / (2 * n)) / d
    h = z * math.sqrt(p * (1 - p) / n + z * z / (4 * n * n)) / d
    return [round(max(0.0, c - h), 4), round(min(1.0, c + h), 4)]


def _gold_key(f: dict[str, Any]) -> tuple[str, str, str, str]:
    return (f["doc_id"], f["type"], f["name"], f.get("assertion", "present"))


def extraction(rec: dict[str, Any], gold: dict[str, Any]) -> dict[str, Any]:
    """Mention-level P/R per type, keyed by (document, type, canonical name, assertion)."""
    g = {_gold_key(f) for f in gold["facts"]}
    x = {(f["doc_id"], f["type"], f["name"], f["assertion"]) for f in rec["facts"] if f["type"] in TYPES}
    out: dict[str, Any] = {"by_type": {}, "errors": []}
    for t in TYPES:
        gt = {k for k in g if k[1] == t}
        xt = {k for k in x if k[1] == t}
        out["by_type"][t] = prf(len(gt & xt), len(xt - gt), len(gt - xt))
        for k in sorted(gt - xt):
            out["errors"].append({"kind": "missed", "key": list(k)})
        for k in sorted(xt - gt):
            out["errors"].append({"kind": "spurious", "key": list(k)})
    out["overall"] = prf(len(g & x), len(x - g), len(g - x))

    # medication attributes on matched mentions (action, dose, frequency)
    gm = defaultdict(list)
    for f in gold["facts"]:
        if f["type"] == "medication":
            gm[(f["doc_id"], f["name"])].append(f["attrs"])
    xm = defaultdict(list)
    for f in rec["facts"]:
        if f["type"] == "medication":
            xm[(f["doc_id"], f["name"])].append(f["attrs"])
    att = Counter()
    for k, gl in gm.items():
        for ga in gl:
            cands = xm.get(k, [])
            if not cands:
                continue
            best = max(cands, key=lambda xa: sum(str(xa.get(a, "")) == str(ga.get(a, "")) for a in ("action", "dose", "frequency")))
            for a in ("action", "dose", "frequency"):
                att[f"{a}_total"] += 1
                if str(best.get(a, "")) == str(ga.get(a, "")):
                    att[f"{a}_correct"] += 1
                else:
                    out["errors"].append({"kind": f"wrong_{a}", "key": [k[0], "medication", k[1]], "gold": ga.get(a), "got": best.get(a)})
    out["medication_attributes"] = {a: round(att[f"{a}_correct"] / att[f"{a}_total"], 4) if att[f"{a}_total"] else None
                                    for a in ("action", "dose", "frequency")}
    out["medication_attributes"]["n"] = att["action_total"]
    return out


def _set_prf(gold: Iterable[str], got: Iterable[str]) -> dict[str, Any]:
    g, x = set(gold), set(got)
    r = prf(len(g & x), len(x - g), len(g - x))
    r["missed"], r["spurious"] = sorted(g - x), sorted(x - g)
    return r


def state(rec: dict[str, Any], gold: dict[str, Any]) -> dict[str, Any]:
    exp = gold["expected"]
    st = rec["state"]
    meds = {m["name"]: m for m in st["medications"]}
    out: dict[str, Any] = {}
    out["active_medications"] = _set_prf(exp["active_medications"], [m for m, v in meds.items() if v["status"] == "active"])
    status_ok = dose_ok = freq_ok = n_active = 0
    errs = []
    for name, em in exp["medications"].items():
        got = meds.get(name)
        if got and got["status"] == em["status"]:
            status_ok += 1
        else:
            errs.append({"drug": name, "gold_status": em["status"], "got_status": got["status"] if got else None})
        if em["status"] == "active":
            n_active += 1
            gdose = f"{em['dose']} {em['unit']}".strip()
            if got and got["dose"] == gdose:
                dose_ok += 1
            else:
                errs.append({"drug": name, "gold_dose": gdose, "got_dose": got["dose"] if got else None})
            if got and got["frequency"] == em["frequency"]:
                freq_ok += 1
            else:
                errs.append({"drug": name, "gold_freq": em["frequency"], "got_freq": got["frequency"] if got else None})
    out["medication_status_accuracy"] = {"correct": status_ok, "n": len(exp["medications"])}
    out["active_dose_accuracy"] = {"correct": dose_ok, "n": n_active}
    out["active_frequency_accuracy"] = {"correct": freq_ok, "n": n_active}
    out["medication_errors"] = errs
    out["active_problems"] = _set_prf(exp["active_problems"], [p["name"] for p in st["problems"] if p["status"] == "active"])
    out["allergies"] = _set_prf(exp["allergies"].keys(), [a["substance"] for a in st["allergies"]["allergies"]])
    out["allergy_documented"] = {"gold": exp["allergy_documented"], "got": st["allergies"]["status"] != "not_documented"}
    sm = st["social"]["smoking"]
    out["smoking_status"] = {"gold": exp["smoking_status"], "got": sm["value"] if sm else None}
    out["pending_tests"] = _set_prf(exp["pending_tests"], [p["test"] for p in st["pending_tests"]])
    return out


def alerts(rec: dict[str, Any], gold: dict[str, Any]) -> dict[str, Any]:
    planted = {(p["rule"], p["subject"]) for p in gold["expected"]["planted"]}
    got = {(a["rule"], a["subject"]) for a in rec["alerts"]}
    detected = planted & got
    return {"planted": len(planted), "detected": len(detected), "missed": sorted(planted - got),
            "other_alerts": sorted(got - planted)}
