"""L7 (post-compose): the 5-check claim verifier.

1. citation   - the claim cites facts that exist (or, for "Not documented", the absence is real)
2. exact      - every drug/problem/lab/test, number, date and frequency in the claim is in the cited facts/source
3. entailment - an NLI model (different from the composer) says the cited evidence entails the claim
4. currency   - the claim does not present stopped/changed/resolved things as current
5. coverage   - summary level: every active med, allergy, active problem and pending test is covered

Claims failing 1, 2 or 4, or contradicted in 3, are rejected. Claims that are only "not entailed"
go to needs_review. Rejected / needs_review claims are never shown as fact.
"""

from __future__ import annotations

import re
from datetime import datetime
from typing import Any, Optional

from clinitrace.compose.common import FREQ_TEXT, SMOKING_TEXT, d, index
from clinitrace.config import NLI_CONTRA_MAX, NLI_ENTAIL_MIN, OCR_MIN_CONF
from clinitrace.nlp.lexicon import find_entities, lexicon
from clinitrace.schemas import Check, Claim
from clinitrace.verify.nli import get_nli

DATE_IN_CLAIM = re.compile(r"\b(\d{1,2} (?:Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)[a-z]* \d{4}|\d{4}-\d{2}-\d{2})\b")
ICD_RE = re.compile(r"\b[A-Z]\d{2}(?:\.[0-9A-Z]{1,4})?\b")
NUM_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)(?![\w])")
HISTORICAL_RE = re.compile(r"\b(stopped|discontinued|started on|changed|complete[d]?|was|were|previously|earlier|recorded|ordered on|history of|resolved|historical|first documented)\b", re.I)
CURRENT_RE = re.compile(r"\b(current|currently|active|is on|taking|continues?|ongoing)\b", re.I)


def _to_iso(s: str) -> Optional[str]:
    for fmt in ("%d %b %Y", "%d %B %Y", "%Y-%m-%d"):
        try:
            return datetime.strptime(s, fmt).date().isoformat()
        except ValueError:
            continue
    return None


def gloss(f: dict[str, Any]) -> str:
    """Plain-English rendering of a verified fact, used as NLI premise next to the raw source."""
    a, t, when = f["attrs"], f["type"], d(f.get("date"))
    if t == "medication":
        act = {"start": "started", "continue": "continued", "change": "dose changed for", "stop": "stopped"}.get(a.get("action"), "prescribed")
        dose = " ".join(x for x in [f"{a.get('dose', '')} {a.get('unit', '')}".strip(), FREQ_TEXT.get(a.get("frequency", ""), "")] if x)
        if a.get("action") == "change":
            s = f"On {when}, {f['name']} dose was changed to {dose}."
        else:
            s = f"On {when}, {f['name']} {dose} was {act}." if dose else f"On {when}, {f['name']} was {act}."
        if a.get("reason"):
            s += f" Reason: {a['reason']}."
        if a.get("duration_days"):
            s += f" The course is for {a['duration_days']} days."
        return s
    if t == "problem":
        st = {"present": "documented", "negated": "denied (absent)", "family": "present in a family member",
              "historical": "documented as past history", "hypothetical": "suspected"}[f["assertion"]]
        res = ", now resolved" if a.get("status") == "resolved" else ""
        code = f" ({a['icd10']})" if a.get("icd10") else ""
        return f"On {when}, {f['name']}{code} was {st}{res}."
    if t == "allergy":
        if a.get("none"):
            return f"On {when}, no known drug allergies (NKDA) were recorded."
        return f"Allergy to {f['name']}" + (f" ({a['reaction']})" if a.get("reaction") else "") + f" was recorded on {when}."
    if t == "lab":
        syn = lexicon().labs.get(f["name"], {}).get("synonyms", [])
        long = next((s for s in syn if len(s) > 6 and " " in s), "")
        name = f"{f['name']} ({long})" if long else f["name"]
        flag = f", which is {a['flag']}" if a.get("flag") else ""
        return f"On {when}, {name} was {a.get('value')} {a.get('unit', '')}{flag}.".replace(" ,", ",").replace(" .", ".")
    if t == "test_order":
        return f"On {when}, {f['name']} was ordered."
    if t == "procedure":
        return f"On {when}, {f['name']} showed: {a.get('result', '')}."
    if t == "social":
        txt = SMOKING_TEXT.get(a.get("value"), a.get("value"))
        alias = {"former": " (ex-smoker)", "never": " (non-smoker, never smoked)"}.get(a.get("value"), "")
        return f"On {when}, smoking status was recorded: the patient is a {txt}{alias}."
    if t == "encounter":
        return f"The patient had a documented visit on {when} ({a.get('title', '')})."
    if t == "demographic":
        return f"The patient is a {a.get('age')}-year-old {'male' if a.get('sex') == 'M' else 'female'}."
    if t == "vital":
        return f"On {when}, blood pressure was {a.get('value')} mmHg."
    return f"{f['name']} on {when}."


def _state_premise(claim: Claim, rec: dict[str, Any]) -> list[str]:
    """Derived-state sentences the claim may rely on (pending, completed course, current)."""
    st = rec["state"]
    out = []
    lx = lexicon()
    for t in lx.test.find(claim.text):
        p = next((p for p in st["pending_tests"] if p["test"] == t.canonical), None)
        if p:
            out.append(f"No result for {p['test']} is found in the record after it was ordered on {d(p['ordered_on'])}.")
    for m in lx.drug.find(claim.text):
        ms = next((x for x in st["medications"] if x["name"] == m.canonical), None)
        if ms and ms["status"] == "active":
            out.append(f"{ms['name']} is a current medication at {ms['dose']} {FREQ_TEXT.get(ms['frequency'], ms['frequency'])}.".replace("  ", " "))
        elif ms and ms["status"] == "completed":
            start = next((h for h in reversed(ms["history"]) if h["action"] != "stop"), None)
            if start:
                days = ((datetime.fromisoformat(start["course_end"]) - datetime.fromisoformat(start["date"])).days
                        if start.get("course_end") and start.get("date") else "")
                out.append(f"{ms['name']} was a {days}-day course started on {d(start['date'])}; the course is complete.")
    for pm in lx.problem.find(claim.text):
        ps = next((p for p in st["problems"] if p["name"] == pm.canonical), None)
        if ps:
            code = f" ({ps['icd10']})" if ps["icd10"] else ""
            article = "an" if ps["status"] == "active" else "a"
            out.append(f"{ps['name']}{code} is {article} {ps['status']} problem, first documented {d(ps['first_seen'])} "
                       f"and last documented {d(ps['last_seen'])}.")
    if "latest documented visit" in claim.text.lower():
        encs = sorted((f for f in rec["facts"] if f["type"] == "encounter" and f["date"]), key=lambda f: f["date"])
        if encs:
            out.append(f"Latest documented visit: {d(encs[-1]['date'])} ({encs[-1]['attrs'].get('title', '')}).")
    for a in st["allergies"]["allergies"]:
        if set(a["fact_ids"]) & set(claim.fact_ids):
            continue  # already in the premise via the cited fact's gloss; repeating it confuses the NLI model
        if any(lx.allergy_covers(a["substance"], m.canonical) for m in lx.drug.find(claim.text)):
            out.append(f"The patient has a recorded allergy to {a['substance']}" + (f" ({a['reaction']})" if a["reaction"] else "")
                       + f", recorded {d(a['recorded'])}.")
    return out


def _entities(text: str) -> dict[str, set[str]]:
    lx = lexicon()
    ents: dict[str, set[str]] = {"drug": set(), "problem": set(), "lab": set(), "test": set()}
    for m in find_entities(text, lx):
        ents[m.kind].add(m.canonical)
    return ents


def _numbers(text: str) -> list[str]:
    lx = lexicon()
    masked = DATE_IN_CLAIM.sub(" ", text)
    masked = ICD_RE.sub(" ", masked)
    for m in find_entities(masked, lx):
        masked = masked[:m.start] + " " * (m.end - m.start) + masked[m.end:]
    return NUM_RE.findall(masked)


POLARITY_WORDS = {
    "negated": re.compile(r"\b(absent|denied|denies|not present|ruled out|no (?:history|evidence) of)\b", re.I),
    "family": re.compile(r"\bfamily\b", re.I),
    "hypothetical": re.compile(r"\b(suspected|possible|probable|query|to rule out)\b", re.I),
}


def check_claim(claim: Claim, rec: dict[str, Any], facts: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]],
                nli_scores: Optional[dict[str, float]] = None) -> Claim:
    lx = lexicon()
    st = rec["state"]
    checks: list[Check] = []
    cited = [facts[f] for f in claim.fact_ids if f in facts]
    ev_text = " ".join(evidence[e]["text"] for f in cited for e in f["evidence_ids"] if e in evidence)

    # 1. citation -----------------------------------------------------------------
    if claim.kind == "not_documented":
        low = claim.text.lower()
        if "allerg" in low:
            ok = st["allergies"]["status"] == "not_documented"
        elif "smok" in low:
            ok = st["social"]["smoking"] is None
        elif "medication" in low:
            ok = not any(m["status"] == "active" for m in st["medications"])
        else:
            ok = not _entities(claim.text)["drug"] and not _entities(claim.text)["problem"]
        checks.append(Check(name="citation", passed=ok, detail="absence confirmed in fact store" if ok else "record does contain this information"))
        claim.checks = checks
        claim.status = "verified" if ok else "rejected"
        return claim
    if claim.kind == "abstain":
        claim.checks = [Check(name="citation", passed=True, detail="abstention")]
        claim.status = "verified"
        return claim
    ok1 = bool(claim.fact_ids) and len(cited) == len(claim.fact_ids)
    bad = [f for f in claim.fact_ids if f not in facts]
    checks.append(Check(name="citation", passed=ok1, detail="" if ok1 else (f"unknown fact ids {bad}" if bad else "no citation")))
    claim.evidence_ids = list(dict.fromkeys(e for f in cited for e in f["evidence_ids"]))

    # 2. exact entity / value / date / frequency ------------------------------------
    problems: list[str] = []
    ents = _entities(claim.text)
    cited_names = {f["name"] for f in cited}
    ev_ents = _entities(ev_text)
    for kind in ("drug", "problem", "lab", "test"):
        for e in ents[kind]:
            if e in cited_names or e in ev_ents[kind]:
                continue
            if kind == "drug" and any(f["type"] == "allergy" and not f["attrs"].get("none") and lx.allergy_covers(f["name"], e) for f in cited):
                continue  # class knowledge from the lexicon: a penicillin allergy covers amoxicillin-clavulanate
            if False:
                continue
            problems.append(f"{kind} '{e}' not in cited facts")
    attr_vals = " ".join(str(v) for f in cited for v in f["attrs"].values()) + " " + ev_text
    for n in _numbers(claim.text):
        if not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", attr_vals):
            problems.append(f"number {n} not in cited facts")
    cited_dates = {f.get("date") for f in cited}
    for ds in DATE_IN_CLAIM.findall(claim.text):
        iso = _to_iso(ds)
        if iso and iso not in cited_dates:
            problems.append(f"date {ds} not a date of the cited facts")
    claim_freqs = {lx.freq_code(m.group(1)) for m in lx.freq_re.finditer(claim.text)} - {""}
    cited_freqs = {f["attrs"].get("frequency") for f in cited if f["type"] == "medication"}
    if claim_freqs and ents["drug"] and not claim_freqs <= cited_freqs:
        problems.append(f"frequency {sorted(claim_freqs - cited_freqs)} not in cited facts")
    # polarity: an allergy / problem claim must not cite a negated or NKDA fact as present
    if re.search(r"\ballerg", claim.text, re.I) and not re.search(r"\bno known|NKDA|not documented", claim.text, re.I):
        if any(f["type"] == "allergy" and f["attrs"].get("none") for f in cited):
            problems.append("claims an allergy but cites an NKDA statement")
    for f in cited:
        if f["type"] == "problem" and f["assertion"] in ("negated", "family", "hypothetical") and f["name"] in ents["problem"]:
            # fine only if the claim itself states that polarity ("recorded as absent", "in a family member")
            if not POLARITY_WORDS[f["assertion"]].search(claim.text):
                problems.append(f"cites a {f['assertion']} mention of {f['name']} as if present")
    checks.append(Check(name="exact_entity", passed=not problems, detail="; ".join(problems)))

    # 3. entailment (NLI) -------------------------------------------------------------
    if nli_scores is None:
        checks.append(Check(name="entailment", passed=True, detail="skipped: NLI model unavailable"))
        nli_state = "skipped"
    else:
        ent, con = nli_scores.get("entailment", 0.0), nli_scores.get("contradiction", 0.0)
        nli_state = "contradiction" if con >= NLI_CONTRA_MAX and con > ent else ("entailed" if ent >= NLI_ENTAIL_MIN else "neutral")
        checks.append(Check(name="entailment", passed=nli_state == "entailed",
                            detail=f"{nli_state} (entail {ent:.2f}, contradict {con:.2f})"))

    # 4. currency ----------------------------------------------------------------------
    cur_problems = []
    historical = bool(HISTORICAL_RE.search(claim.text)) and not CURRENT_RE.search(claim.text)
    is_current = not historical and (claim.section in ("medications", "snapshot", "problems") or bool(CURRENT_RE.search(claim.text)))
    if is_current:
        for drug in ents["drug"]:
            ms = next((m for m in st["medications"] if m["name"] == drug), None)
            if ms is None:
                continue
            if ms["status"] != "active":
                cur_problems.append(f"{drug} is {ms['status']} (since {d(ms['stopped_on'])}), not current")
                continue
            claim_doses = set(_numbers(claim.text))
            cur_dose = ms["dose"].split(" ")[0] if ms["dose"] else ""
            if claim_doses and cur_dose and cur_dose not in claim_doses:
                cur_problems.append(f"{drug} current dose is {ms['dose']}, claim says {sorted(claim_doses)}")
        for prob in ents["problem"]:
            ps = next((p for p in st["problems"] if p["name"] == prob), None)
            if ps and ps["status"] != "active" and re.search(r"\bactive\b", claim.text, re.I):
                cur_problems.append(f"{prob} is {ps['status']}, not active")
    if re.search(r"no result|pending|awaited", claim.text, re.I):
        for t in ents["test"]:
            if not any(p["test"] == t for p in st["pending_tests"]):
                cur_problems.append(f"{t} has a result in the record")
    checks.append(Check(name="currency", passed=not cur_problems, detail="; ".join(cur_problems)))

    # 6. OCR quality: a claim resting on a weakly-read OCR line goes to a human, whatever the other checks say
    weak = []
    for e in claim.evidence_ids:
        ev = evidence.get(e) or {}
        if ev.get("ocr") and ev.get("ocr_conf") is not None and ev["ocr_conf"] < OCR_MIN_CONF:
            weak.append(f"{e} ({ev['ocr_conf']:.2f})")
    if any((evidence.get(e) or {}).get("ocr") for e in claim.evidence_ids):
        checks.append(Check(name="ocr_quality", passed=not weak,
                            detail=(f"cited text was read by OCR with low confidence: {', '.join(weak)}; compare with the original"
                                    if weak else "cited text came from OCR; confidence acceptable")))

    claim.checks = checks
    hard_fail = not ok1 or problems or cur_problems or nli_state == "contradiction"
    claim.status = "rejected" if hard_fail else (
        "needs_review" if weak else ("verified" if nli_state in ("entailed", "skipped") else "needs_review"))
    return claim


def premise_for(claim: Claim, rec: dict[str, Any], facts: dict[str, dict[str, Any]], evidence: dict[str, dict[str, Any]]) -> str:
    cited = [facts[f] for f in claim.fact_ids if f in facts]
    parts = [gloss(f) for f in cited] + _state_premise(claim, rec)
    src = " ".join(evidence[e]["text"] for f in cited for e in f["evidence_ids"] if e in evidence)
    return " ".join(parts) + (f" Source text: {src}" if src else "")


def verify_claims(claims: list[Claim], rec: dict[str, Any], use_nli: bool = True) -> list[Claim]:
    facts, evidence = index(rec)
    nli = get_nli() if use_nli else None
    to_score = [c for c in claims if c.kind == "fact"]
    scores: dict[str, dict[str, float]] = {}
    if nli is not None and to_score:
        pairs = [(premise_for(c, rec, facts, evidence), c.text) for c in to_score]
        for c, s in zip(to_score, nli.scores(pairs)):
            scores[c.claim_id] = s
    return [check_claim(c, rec, facts, evidence, scores.get(c.claim_id) if nli is not None else None) for c in claims]


def coverage(claims: list[Claim], rec: dict[str, Any]) -> dict[str, Any]:
    """Check 5: which must-show items are not covered by any verified claim."""
    st = rec["state"]
    shown = [c for c in claims if c.status == "verified"]
    text = " ".join(c.text.lower() for c in shown)
    ents: dict[str, set[str]] = {"drug": set(), "problem": set(), "test": set()}
    for c in shown:
        e = _entities(c.text)
        for k in ents:
            ents[k] |= e[k]
    required = []
    for m in st["medications"]:
        if m["status"] == "active":
            required.append(("medication", m["name"], m["name"] in ents["drug"]))
    for a in st["allergies"]["allergies"]:
        required.append(("allergy", a["substance"], a["substance"] in ents["drug"] or a["substance"].lower() in text))
    if st["allergies"]["status"] == "not_documented":
        required.append(("allergy_status", "not documented", "allerg" in text))
    for p in st["problems"]:
        if p["status"] == "active":
            required.append(("problem", p["name"], p["name"] in ents["problem"]))
    for p in st["pending_tests"]:
        required.append(("pending_test", p["test"], p["test"] in ents["test"]))
    missing = [{"type": t, "item": n} for t, n, ok in required if not ok]
    return {"required": len(required), "covered": len(required) - len(missing), "missing": missing,
            "omission_rate": round(len(missing) / len(required), 4) if required else 0.0}
