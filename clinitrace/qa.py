"""Natural-language clinical queries, answered only from the patient's verified facts.

1. A deterministic router answers common questions (current meds, allergies, a lab's values,
   when a drug was started/stopped, does the patient have X) straight from the fact store.
2. Anything else goes to retrieval (BM25 over facts + source sentences) and, if an LLM is
   configured, to an LLM that must cite retrieved fact IDs.
3. Every answer claim is verified. If nothing relevant is found the system abstains:
   "Not documented in the available records."
"""

from __future__ import annotations

import math
import re
from collections import Counter
from typing import Any

from clinitrace.compose.common import FREQ_TEXT, SMOKING_TEXT, cap, d, evidence_for, index
from clinitrace.compose.template import compose_template
from clinitrace.llm.client import LLMUnavailable, available, generate_json, model_name
from clinitrace.nlp.lexicon import lexicon
from clinitrace.schemas import Claim
from clinitrace.verify.claims import gloss, verify_claims

ABSTAIN = "Not documented in the available records."
HELD = ("The record has relevant statements, but they could not be automatically confirmed; "
        "see the statements held for review and check the cited source.")
TOKEN = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
STOP = set("a an the is are was were be been of on in at to for and or with what which who whom when why how does do did "
           "has have had any patient patients s his her their this that there it its by from as please tell me show list".split())


def _tokens(text: str) -> list[str]:
    lx = lexicon()
    toks = [t for t in TOKEN.findall(text.lower()) if t not in STOP]
    for matcher in (lx.drug, lx.problem, lx.lab, lx.test):
        toks += [m.canonical.replace(" ", "_") for m in matcher.find(text)]
    return toks


class BM25:
    def __init__(self, docs: list[str], k1: float = 1.4, b: float = 0.75):
        self.docs = [_tokens(t) for t in docs]
        self.k1, self.b = k1, b
        self.avg = sum(map(len, self.docs)) / max(1, len(self.docs))
        df = Counter(t for doc in self.docs for t in set(doc))
        n = len(self.docs)
        self.idf = {t: math.log(1 + (n - c + 0.5) / (c + 0.5)) for t, c in df.items()}

    def scores(self, query: str) -> list[float]:
        q = _tokens(query)
        out = []
        for doc in self.docs:
            tf = Counter(doc)
            s = 0.0
            for t in q:
                if t in tf:
                    s += self.idf.get(t, 0) * tf[t] * (self.k1 + 1) / (tf[t] + self.k1 * (1 - self.b + self.b * len(doc) / self.avg))
            out.append(s)
        return out


def _claim(cid: int, text: str, fids: list[str], facts: dict[str, Any], kind: str = "fact") -> Claim:
    return Claim(claim_id=f"Q{cid}", section="answer", text=text, fact_ids=fids, evidence_ids=evidence_for(fids, facts), kind=kind)


WHY_RE = re.compile(r"\s*(why|how come|explain|what (?:was|is) the reason|reason for)\b")


def route(rec: dict[str, Any], q: str) -> tuple[str, list[Claim]]:
    """Deterministic answers for common question types. Returns (intent, claims) or ("", [])."""
    facts, _ = index(rec)
    st = rec["state"]
    lx = lexicon()
    ql = q.lower()
    claims: list[Claim] = []

    def add(text: str, fids: list[str], kind: str = "fact") -> None:
        claims.append(_claim(len(claims) + 1, text, [f for f in fids if f], facts, kind))

    drugs = list(dict.fromkeys(m.canonical for m in lx.drug.find(q)))
    if not drugs:  # short form of a multi-word drug on this patient's list ("isosorbide" for isosorbide mononitrate)
        words = set(re.findall(r"[a-z]+", ql))
        drugs = [m["name"] for m in st["medications"]
                 if " " in m["name"] and len(first := m["name"].lower().split()[0]) >= 5 and first in words]
    labs = list(dict.fromkeys(m.canonical for m in lx.lab.find(q)))
    probs = list(dict.fromkeys(m.canonical for m in lx.problem.find(q)))
    tests = list(dict.fromkeys(m.canonical for m in lx.test.find(q)))
    is_why = bool(WHY_RE.match(ql))

    if re.search(r"allerg", ql):
        if drugs and not re.search(r"\ballergies\b", ql):
            for dname in drugs:
                hits = [a for a in st["allergies"]["allergies"] if lx.allergy_covers(a["substance"], dname)]
                for a in hits:
                    add(f"Allergy to {a['substance']}" + (f" ({a['reaction']})" if a["reaction"] else "") + f" is recorded ({d(a['recorded'])}); it applies to {dname}.", a["fact_ids"])
                if not hits:
                    break
            if claims:
                return "allergy_check", claims
        return "allergies", [c for c in compose_template(rec, "2min") if c.section == "allergies"]

    if drugs:
        for dname in drugs:
            m = next((x for x in st["medications"] if x["name"] == dname), None)
            if not m:
                add(f"{cap(dname)}: {ABSTAIN}", [], "abstain")
                continue
            for h in m["history"]:
                dose = " ".join(x for x in [f"{h['dose']} {h['unit']}".strip(), FREQ_TEXT.get(h["frequency"], h["frequency"])] if x)
                verb = {"start": "started", "stop": "stopped", "change": "dose changed to", "continue": "continued"}.get(h["action"], h["action"])
                txt = f"{cap(dname)} {verb}" + (f" {dose}" if dose and h["action"] != "stop" else "") + f" on {d(h['date'])}"
                if h.get("reason"):
                    txt += f" (reason: {h['reason']})"
                add(txt + ".", [h["fact_id"]])
            status = {"active": "is a current medication", "stopped": f"was stopped on {d(m['stopped_on'])}",
                      "completed": "was a fixed-duration course that is complete", "unclear": "has an unclear status"}[m["status"]]
            last = [h["fact_id"] for h in m["history"] if h["fact_id"]][-1:]
            add(f"{cap(dname)} {status}.", last)
            if is_why:
                asks_stop = re.search(r"stop|discontinu|withdr|held|cease", ql)
                reason_given = asks_stop and any(h.get("reason") for h in m["history"] if h["action"] == "stop")
                never_stopped = asks_stop and m["status"] == "active"  # the status line already answers it
                if not (reason_given or never_stopped):
                    what = ("for stopping" if asks_stop else "for changing the dose of" if re.search(r"dose|increas|reduc|chang", ql)
                            else "for starting")
                    add(f"The reason {what} {dname} is not explicitly documented in the available records.", [], "abstain")
        if claims:
            return "drug_history", claims

    if labs:
        for lname in labs:
            e = st["labs"].get(lname)
            if not e:
                continue
            for p in e["series"]:
                flag = f" ({p['flag']})" if p["flag"] and p["flag"] != "normal" else ""
                add(f"{lname} {p['value']} {p['unit']} on {d(p['date'])}{flag}.".replace("  ", " "), [p["fact_id"]])
        pend = [p for p in st["pending_tests"] if set(lx.test_results(p["test"])) & set(labs)]
        for p in pend:
            add(f"{p['test']} ordered on {d(p['ordered_on'])}; no result found in the record.", [p["fact_id"]])
        if claims:
            return "lab_values", claims

    if is_why:
        return "", []  # reasoning questions go to retrieval + cited LLM answer

    if re.search(r"\b(medication|medicine|meds|drugs|prescri|taking|treatment)", ql):
        if re.search(r"stop|discontinu|previous|past", ql):
            stopped = [c for c in compose_template(rec, "full") if c.section == "history" and "stopped" in c.text]
            return "stopped_medications", stopped or [_claim(1, "No stopped medications are documented.", [], facts, "abstain")]
        return "current_medications", [c for c in compose_template(rec, "2min") if c.section == "medications"]

    if re.search(r"pending|awaited|outstanding|not done|results? (?:missing|due)", ql) or (tests and re.search(r"order|done|result", ql)):
        cl = [c for c in compose_template(rec, "2min") if c.section == "pending"]
        if tests:
            cl = [c for c in cl if any(t.lower() in c.text.lower() for t in tests)] or cl
        return "pending_tests", cl or [_claim(1, "No pending tests found: every ordered test has a later result.", [], facts, "abstain")]

    if re.search(r"smok|tobacco|cigarette", ql):
        return "social", [c for c in compose_template(rec, "2min") if c.section == "social"]

    if probs:
        for pname in probs:
            ps = next((p for p in st["problems"] if p["name"] == pname), None)
            if ps:
                add(f"{cap(pname)} is documented ({ps['status']}), first on {d(ps['first_seen'])}, last on {d(ps['last_seen'])}.",
                    [ps["fact_ids"][0], ps["fact_ids"][-1]])
                continue
            neg = [f for f in rec["facts"] if f["type"] == "problem" and f["name"] == pname and f["assertion"] in ("negated", "family")]
            for f in neg:
                if f["assertion"] == "family":
                    add(f"On {d(f['date'])}, {pname} was recorded as present in a family member (family history).", [f["fact_id"]])
                else:
                    add(f"{cap(pname)} was recorded as absent (denied) on {d(f['date'])}.", [f["fact_id"]])
            if not neg:
                add(f"{cap(pname)}: {ABSTAIN}", [], "abstain")
        return "problem_check", claims

    if re.search(r"problem|diagnos|condition|comorbid|history", ql):
        return "problems", [c for c in compose_template(rec, "full") if c.section in ("problems", "history") and "stopped" not in c.text]

    return "", []


QA_SYSTEM = """You answer a clinician's question about ONE patient using ONLY the numbered facts given (each has a plain-English
statement and the exact source text).
- Each claim is one short statement and must cite the fact ids it uses.
- For "why" questions: if the reason is not written in the sources, give the relevant documented facts (e.g. the change and the
  results around it) as separate cited claims, then add one claim with kind "abstain": "The reason is not explicitly documented."
- If the facts do not answer the question at all, return a single claim with kind "abstain" and text "Not documented in the available records."
- Never guess, never give treatment advice, never infer causes, never use outside knowledge about this patient."""

QA_SCHEMA = {
    "type": "OBJECT",
    "properties": {"claims": {"type": "ARRAY", "items": {"type": "OBJECT", "properties": {
        "text": {"type": "STRING"}, "fact_ids": {"type": "ARRAY", "items": {"type": "STRING"}},
        "kind": {"type": "STRING", "enum": ["fact", "abstain"]}}, "required": ["text", "fact_ids", "kind"]}}},
    "required": ["claims"],
}


def retrieve(rec: dict[str, Any], q: str, k: int = 12) -> list[tuple[dict[str, Any], float]]:
    facts = [f for f in rec["facts"] if f["type"] not in ("vital", "demographic", "encounter")]
    ev = {e["evidence_id"]: e for e in rec["evidence"]}
    docs = [gloss(f) + " " + " ".join(ev[e]["text"] for e in f["evidence_ids"] if e in ev) for f in facts]
    if not docs:
        return []
    # expand the query with drugs/labs related to any condition it names (diabetes -> metformin, HbA1c)
    lx = lexicon()
    rel = lx.data.get("related", {})
    extra = []
    for m in lx.problem.find(q):
        r = rel.get(m.canonical, {})
        extra += [f["name"] for f in facts if f["type"] == "medication" and lx.drug_class(f["name"]) in r.get("classes", [])]
        extra += list(r.get("labs", []))
    if re.search(r"intensif|increase|escalat|chang|adjust|why", q, re.I):
        extra += ["dose changed", "started", "stopped"]
    scores = BM25(docs).scores(q + " " + " ".join(dict.fromkeys(extra)))
    ranked = sorted(zip(facts, scores), key=lambda x: -x[1])
    return [(f, s) for f, s in ranked[:k] if s > 0]


def answer(rec: dict[str, Any], question: str, use_llm: bool = True) -> dict[str, Any]:
    facts, _ = index(rec)
    intent, claims = route(rec, question)
    mode = "router"
    retrieved: list[tuple[dict[str, Any], float]] = []
    if not intent:
        retrieved = retrieve(rec, question)
        top = retrieved[0][1] if retrieved else 0.0
        if top < 1.0:
            claims, mode = [_claim(1, ABSTAIN, [], facts, "abstain")], "abstain"
        elif use_llm and available():
            try:
                ev = {e["evidence_id"]: e["text"] for e in rec["evidence"]}
                prompt = "QUESTION: " + question + "\nFACTS:\n" + "\n".join(
                    f"[{f['fact_id']}] {gloss(f)} | source: \"{' '.join(ev.get(e, '') for e in f['evidence_ids'])}\"" for f, _ in retrieved)
                out = generate_json(QA_SYSTEM, prompt, QA_SCHEMA)
                claims = [_claim(i, c["text"].strip(), c["fact_ids"], facts, c["kind"]) for i, c in enumerate(out["claims"], 1)]
                mode = f"rag:{model_name()}"
            except LLMUnavailable as e:
                claims, mode = [], f"retrieval_only ({e})"
        related: list[Claim] = []
        if not claims:
            claims = [_claim(1, ABSTAIN, [], facts, "abstain")]
            seen = set()
            for f, _ in retrieved:
                g = gloss(f)
                if g not in seen and len(related) < 5:
                    seen.add(g)
                    related.append(_claim(len(related) + 2, g, [f["fact_id"]], facts))
            mode = mode if mode.startswith("retrieval_only") else "retrieval_only"
        for c in related:
            c.section = "related"
        claims += related
    for i, c in enumerate(claims, 1):
        c.claim_id = f"Q{i}"
        if c.section != "related":
            c.section = "answer"
    verified = verify_claims(claims, rec)
    shown = [c for c in verified if c.status == "verified"]
    held = [c for c in verified if c.status != "verified"]
    if not shown:
        # Never answer "not documented" when the record has a relevant statement that only failed
        # automatic confirmation: that would hide, e.g., a documented allergy.
        msg = HELD if any(c.status == "needs_review" for c in held) else ABSTAIN
        shown = [_claim(1, msg, [], facts, "abstain")]
        shown[0].status = "verified"
    return {"question": question, "intent": intent or "open", "mode": mode,
            "abstained": all(c.kind == "abstain" or c.section == "related" for c in shown) and shown[0].text != HELD,
            "claims": [c.model_dump() for c in shown], "held_for_review": [c.model_dump() for c in held],
            "retrieved": [{"fact_id": f["fact_id"], "score": round(s, 3)} for f, s in retrieved]}
