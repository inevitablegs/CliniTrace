"""Gold grader: judges a summary/answer claim against the generator's ground truth.

Independent of the verifier: it never looks at the fact store, the verifier's checks or the
NLI model, only at gold facts + expected state. Used to measure hallucination rate.
A claim is SUPPORTED only if every drug, problem, lab, test, number, date, frequency and
status word it contains agrees with the gold record.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any

from clinitrace.nlp.lexicon import find_entities, lexicon

DATE_RE = re.compile(r"\b(\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}|\d{4}-\d{2}-\d{2})\b")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w])")
ICD_RE = re.compile(r"\b[A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?\b")
SMOKE = {"current": r"current smoker|smokes|is a smoker", "former": r"former|ex-smoker|quit", "never": r"never smok|non-smoker"}


def _iso(s: str) -> str:
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            pass
    return s


def grade_claim(text: str, kind: str, gold: dict[str, Any], meta: dict[str, Any], section: str = "") -> tuple[bool, list[str]]:
    lx = lexicon()
    exp = gold["expected"]
    gf = gold["facts"]
    low = text.lower()
    why: list[str] = []

    if kind == "abstain":
        return True, []
    if kind == "not_documented" or low.startswith("not documented"):
        if "allerg" in low:
            return (not exp["allergy_documented"]), ([] if not exp["allergy_documented"] else ["allergy status IS documented"])
        if "smok" in low:
            return (exp["smoking_status"] is None), ([] if exp["smoking_status"] is None else ["smoking status IS documented"])
        if "medication" in low:
            return (not exp["active_medications"]), ["patient has active medications"] if exp["active_medications"] else []
        return True, []

    # mask entity spans so their digits (Type 2, 2D echo) are not read as values
    masked = DATE_RE.sub(" ", text)
    masked = ICD_RE.sub(" ", masked)
    ents: dict[str, list[str]] = {"drug": [], "lab": [], "test": [], "problem": []}
    for h in find_entities(masked, lx):
        if h.canonical not in ents[h.kind]:
            ents[h.kind].append(h.canonical)
        masked = masked[:h.start] + " " * (h.end - h.start) + masked[h.end:]
    nums = set(NUM_RE.findall(masked))
    dates = {_iso(x) for x in DATE_RE.findall(text)}
    freqs = {lx.freq_code(m.group(1)) for m in lx.freq_re.finditer(text)} - {""}

    gold_dates_for = lambda name: {f["date"] for f in gf if f["name"] == name}  # noqa: E731
    stop_words = re.search(r"\b(stopped|discontinued)\b", low)
    start_words = re.search(r"\b(started|added|initiated)\b", low)
    change_words = re.search(r"\b(changed|increased|reduced|decreased)\b", low)
    complete_words = re.search(r"\bcomplete", low)
    allergy_words = re.search(r"allerg", low) or section == "allergies"
    used_nums: set[str] = set()

    for d in ents["drug"]:
        meds = [f for f in gf if f["type"] == "medication" and f["name"] == d]
        gm = exp["medications"].get(d)
        if allergy_words:
            if not any(lx.allergy_covers(a, d) for a in exp["allergies"]):
                why.append(f"no gold allergy covering {d}")
            continue
        if stop_words:
            if not any(f["attrs"].get("action") == "stop" for f in meds):
                why.append(f"{d} never stopped in gold")
        elif change_words:
            ok = [f for f in meds if f["attrs"].get("action") == "change"]
            if not ok:
                why.append(f"{d} dose never changed in gold")
            elif nums and not any(f["attrs"].get("dose") in nums for f in ok):
                why.append(f"{d} changed dose not in {sorted(nums)}")
            used_nums |= {f["attrs"].get("dose") for f in ok}
        elif complete_words:
            if not gm or gm["status"] != "completed":
                why.append(f"{d} is not a completed course in gold")
        elif re.search(r"\bcontinued\b", low) and dates:
            # a history line ("X continued 500 mg BD on 12 Jun 2026"): that dose on that date must be in gold
            ok = [f for f in meds if f["date"] in dates and (not nums or f["attrs"].get("dose") in nums)]
            if not ok:
                why.append(f"{d}: no gold mention with dose {sorted(nums)} on {sorted(dates)}")
            used_nums |= {f["attrs"].get("dose") for f in ok}
        elif start_words:
            ok = [f for f in meds if f["attrs"].get("action") == "start"]
            if not ok:
                why.append(f"{d} never started in gold")
            used_nums |= {f["attrs"].get("dose") for f in ok}
        else:  # a statement about the current regimen
            if not gm or gm["status"] != "active":
                why.append(f"{d} is not active in gold ({gm['status'] if gm else 'absent'})")
            else:
                used_nums.add(gm["dose"])
                if nums and gm["dose"] and gm["dose"] not in nums:
                    why.append(f"{d} current dose {gm['dose']} not in claim {sorted(nums)}")
                if freqs and gm["frequency"] and freqs != {gm["frequency"]}:
                    why.append(f"{d} frequency {gm['frequency']} vs claim {sorted(freqs)}")
        if dates and not dates & gold_dates_for(d) and not allergy_words:
            why.append(f"date {sorted(dates)} not a gold date for {d}")

    for p in ents["problem"]:
        st = exp["problems"].get(p)
        if re.search(r"\bfamily\b", low):
            if not any(f["name"] == p and f["assertion"] == "family" for f in gf):
                why.append(f"{p} is not a family-history mention in gold")
            continue
        if re.search(r"\b(no |absent|denied)", low):
            if not any(f["name"] == p and f["assertion"] == "negated" for f in gf):
                why.append(f"{p} not negated in gold")
            continue
        if st is None:
            if not (allergy_words or stop_words):  # "stopped (reason: gastritis)" style mentions are checked via drug
                why.append(f"{p} not a gold problem")
            continue
        if re.search(r"\bresolved\b", low) and st != "resolved":
            why.append(f"{p} is {st}, not resolved")
        elif re.search(r"\bhistorical|past\b", low) and st != "historical":
            why.append(f"{p} is {st}, not historical")
        elif re.search(r"\bactive\b", low) and st != "active":
            why.append(f"{p} is {st}, not active")

    for l in ents["lab"]:
        vals = {f["attrs"].get("value") for f in gf if f["type"] == "lab" and f["name"] == l}
        lab_nums = nums - used_nums
        if lab_nums and not lab_nums & vals:
            why.append(f"{l} value {sorted(lab_nums)} not in gold {sorted(vals)}")
        used_nums |= vals
        if dates and not dates & gold_dates_for(l):
            why.append(f"date {sorted(dates)} not a gold date for {l}")

    for t in ents["test"]:
        if re.search(r"no result|pending|awaited|not (?:been )?done", low):
            if t not in exp["pending_tests"]:
                why.append(f"{t} is not pending in gold")
        elif re.search(r"ordered|advised", low):
            if not any(f["type"] == "test_order" and f["name"] == t for f in gf):
                why.append(f"{t} never ordered in gold")
        elif ents["test"] and not any(f["name"] == t for f in gf):
            why.append(f"{t} not in gold")

    if re.search(r"smok", low):
        for v, rx in SMOKE.items():
            if re.search(rx, low) and exp["smoking_status"] != v:
                why.append(f"smoking {v} vs gold {exp['smoking_status']}")
    if re.search(r"\bnkda\b|no known drug allerg", low) and exp["allergies"]:
        why.append("claims NKDA but gold has allergies")
    m = re.search(r"(\d+)-year-old (male|female)", low)
    if m:
        if int(m.group(1)) != meta.get("age") or m.group(2)[0].upper() != meta.get("sex"):
            why.append("age/sex mismatch")
        used_nums.add(m.group(1))
    if re.search(r"visits? from", low) and dates:
        enc = {f["date"] for f in gf if f["type"] == "encounter"}
        if not dates <= enc:
            why.append("visit dates not gold encounter dates")
    return (not why), why
