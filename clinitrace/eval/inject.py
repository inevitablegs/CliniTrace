"""Error-injection suite: plant known errors into correct claims and count how many the verifier catches."""

from __future__ import annotations

import random
import re
from datetime import date, timedelta
from typing import Any, Callable, Optional

from clinitrace.compose.common import FREQ_TEXT, cap, d, evidence_for, index
from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Claim

FREQ_SWAP = {"once daily (OD)": "twice daily (BD)", "twice daily (BD)": "three times daily (TDS)",
             "at bedtime (HS)": "twice daily (BD)", "as needed (SOS)": "three times daily (TDS)",
             "three times daily (TDS)": "once daily (OD)"}
DATE_RE = re.compile(r"\b(\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec) (\d{4})\b")


def _mk(c: Claim, text: str, fids: Optional[list[str]] = None, facts: Optional[dict] = None) -> Claim:
    fids = c.fact_ids if fids is None else fids
    return Claim(claim_id=c.claim_id + "x", section=c.section, text=text, fact_ids=fids,
                 evidence_ids=evidence_for(fids, facts or {}), kind="fact")


def wrong_dose(c: Claim, rec, facts, rng) -> Optional[Claim]:
    if c.section != "medications":
        return None
    m = re.search(r"(\d+(?:\.\d+)?) (mg|mcg)", c.text)
    if not m:
        return None
    v = float(m.group(1))
    new = rng.choice([v * 2, v / 2, v + 250 if v >= 250 else v * 4])
    new_s = str(int(new)) if new == int(new) else f"{new:g}"
    return _mk(c, c.text[:m.start(1)] + new_s + c.text[m.end(1):], facts=facts)


def wrong_frequency(c: Claim, rec, facts, rng) -> Optional[Claim]:
    for k, v in FREQ_SWAP.items():
        if k in c.text and c.section in ("medications",):
            return _mk(c, c.text.replace(k, v), facts=facts)
    return None


def wrong_drug(c: Claim, rec, facts, rng) -> Optional[Claim]:
    if c.section != "medications":
        return None
    lx = lexicon()
    present = {f["name"] for f in rec["facts"]}
    m = lx.drug.find(c.text)
    if not m:
        return None
    candidates = sorted(g for g in lx.drugs if g not in present and " " not in g)
    other = rng.choice(candidates)
    t = c.text[:m[0].start] + cap(other) + c.text[m[0].end:]
    t = re.sub(r"\s*\([^)]*\)", "", t, count=1) if m[0].end < len(c.text) and c.text[m[0].end:m[0].end + 2] == " (" else t
    return _mk(c, t, facts=facts)


def wrong_lab_value(c: Claim, rec, facts, rng) -> Optional[Claim]:
    if c.section != "labs":
        return None
    lx = lexicon()
    lm = lx.lab.find(c.text)
    if not lm:
        return None
    m = re.search(r"(\d+(?:\.\d+)?)", c.text[lm[0].end:])
    if not m:
        return None
    s0 = lm[0].end + m.start(1)
    v = float(m.group(1))
    new = round(v * rng.choice([1.3, 0.7, 1.5]), 1 if "." in m.group(1) else 0)
    new_s = f"{new:g}" if "." in m.group(1) else str(int(new))
    if new_s == m.group(1):
        new_s = str(int(v) + 7)
    return _mk(c, c.text[:s0] + new_s + c.text[s0 + len(m.group(1)):], facts=facts)


def wrong_date(c: Claim, rec, facts, rng) -> Optional[Claim]:
    m = DATE_RE.search(c.text)
    if not m or c.section == "snapshot":
        return None
    dt = date(int(m.group(3)), ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"].index(m.group(2)) + 1, int(m.group(1)))
    new = d((dt + timedelta(days=rng.choice([-30, -9, 9, 30]))).isoformat())
    return _mk(c, c.text[:m.start()] + new + c.text[m.end():], facts=facts)


def no_citation(c: Claim, rec, facts, rng) -> Optional[Claim]:
    return _mk(c, c.text, fids=[], facts=facts)


def wrong_citation(c: Claim, rec, facts, rng) -> Optional[Claim]:
    cited_types = {facts[f]["type"] for f in c.fact_ids if f in facts}
    others = [f["fact_id"] for f in rec["facts"] if f["type"] not in cited_types and f["type"] not in ("encounter", "demographic", "vital")]
    if not others:
        return None
    return _mk(c, c.text, fids=[rng.choice(others)], facts=facts)


def added_fabrication(c: Claim, rec, facts, rng) -> Optional[Claim]:
    if c.section != "medications":
        return None
    lx = lexicon()
    present = {f["name"] for f in rec["facts"]}
    other = rng.choice(sorted(g for g in lx.drugs if g not in present and " " not in g and "-" not in g))
    return _mk(c, c.text.rstrip(".") + f"; also on {other} 10 mg once daily (OD).", facts=facts)


# Generated (not mutated) errors that need the record ---------------------------------------
def stopped_as_current(rec, facts, rng) -> list[tuple[str, Claim]]:
    out = []
    for m in rec["state"]["medications"]:
        if m["status"] in ("stopped", "completed"):
            last = next((h for h in reversed(m["history"]) if h["action"] != "stop" and h["dose"]), None)
            if not last:
                continue
            txt = f"{cap(m['name'])} {last['dose']} {last['unit']} {FREQ_TEXT.get(last['frequency'], last['frequency'])}: current, last documented {d(last['date'])}."
            out.append(("stopped_as_current", Claim(claim_id=f"S{m['name']}", section="medications", text=txt.replace("  ", " "),
                                                    fact_ids=[last["fact_id"]], evidence_ids=evidence_for([last["fact_id"]], facts))))
    return out


def negation_flip(rec, facts, rng) -> list[tuple[str, Claim]]:
    out = []
    for f in rec["facts"]:
        if f["type"] == "problem" and f["assertion"] in ("negated", "family"):
            out.append(("negation_flip", Claim(claim_id=f"N{f['fact_id']}", section="problems",
                                               text=f"{cap(f['name'])}: active, first documented {d(f['date'])}.",
                                               fact_ids=[f["fact_id"]], evidence_ids=f["evidence_ids"])))
    return out


def resolved_as_active(rec, facts, rng) -> list[tuple[str, Claim]]:
    out = []
    for p in rec["state"]["problems"]:
        if p["status"] in ("resolved", "historical"):
            out.append(("resolved_as_active", Claim(claim_id=f"R{p['name']}", section="problems",
                                                    text=f"{cap(p['name'])}: active, first documented {d(p['first_seen'])}.",
                                                    fact_ids=[p["fact_ids"][0], p["fact_ids"][-1]],
                                                    evidence_ids=evidence_for([p["fact_ids"][0], p["fact_ids"][-1]], facts))))
    return out


def fabricated_allergy(rec, facts, rng) -> list[tuple[str, Claim]]:
    al = rec["state"]["allergies"]
    cite = (al["nkda"][-1]["fact_id"] if al["nkda"] else (al["allergies"][0]["fact_ids"][-1] if al["allergies"] else rec["facts"][0]["fact_id"]))
    date_ = facts[cite]["date"]
    return [("fabricated_allergy", Claim(claim_id="FA", section="allergies", text=f"Allergy to sulfonamide (rash) was recorded on {d(date_)}.",
                                         fact_ids=[cite], evidence_ids=evidence_for([cite], facts)))]


MUTATIONS: dict[str, Callable[..., Optional[Claim]]] = {
    "wrong_dose": wrong_dose, "wrong_frequency": wrong_frequency, "wrong_drug": wrong_drug,
    "wrong_lab_value": wrong_lab_value, "wrong_date": wrong_date, "no_citation": no_citation,
    "wrong_citation": wrong_citation, "added_fabrication": added_fabrication,
}
GENERATED = [stopped_as_current, negation_flip, resolved_as_active, fabricated_allergy]


def inject(clean: list[Claim], rec: dict[str, Any], seed: int = 0) -> list[tuple[str, Claim]]:
    rng = random.Random(seed)
    facts, _ = index(rec)
    out: list[tuple[str, Claim]] = []
    for c in clean:
        if c.kind != "fact":
            continue
        for name, fn in MUTATIONS.items():
            mc = fn(c, rec, facts, rng)
            if mc is not None and mc.text != c.text or (mc is not None and mc.fact_ids != c.fact_ids):
                mc.claim_id = f"{c.claim_id}-{name}"
                out.append((name, mc))
    for gen in GENERATED:
        out.extend(gen(rec, facts, rng))
    return out
