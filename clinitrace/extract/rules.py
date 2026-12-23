"""L3: deterministic, negation-aware extraction from note sentences.

One pass per Evidence sentence. Every fact cites the sentence it came from.
"""

from __future__ import annotations

import re
from typing import Optional

from clinitrace.nlp.context import assertion_for
from clinitrace.nlp.lexicon import Lexicon, Match, lexicon
from clinitrace.schemas import Document, Evidence, Fact

FORM_RE = re.compile(r"(?<![A-Za-z])(Tab|T|Cap|Inj|Inh|Syp|Susp|Oint|Drops?)\.?\s*$", re.IGNORECASE)
DOSE_RE = re.compile(r"(?<![\w.])(\d+(?:\.\d+)?)\s*(mg|mcg|µg|g|gm|IU|units?|ml|mL)\b", re.IGNORECASE)
BARE_DOSE_RE = re.compile(r"^\s*(\d+(?:\.\d+)?)(?!\s*(?:days?|weeks?|months?|puffs?|x\b))\b")
DURATION_RE = re.compile(r"(?:x|for)\s*(\d+)\s*(day|days|week|weeks|month|months)\b", re.IGNORECASE)
QTY_RE = re.compile(r"(\d+)\s*puffs?", re.IGNORECASE)
STOP_RE = re.compile(r"\b(stop|stopped|discontinue|discontinued|withdraw|withdrawn|hold|withheld|omit|d/c)\b", re.IGNORECASE)
START_RE = re.compile(r"\b(start|started|add|added|initiate|initiated|begin|commence|new)\b", re.IGNORECASE)
CHANGE_RE = re.compile(r"\b(increase|increased|reduce|reduced|decrease|decreased|titrate|change|changed|switch|switched|taper)\b", re.IGNORECASE)
CONT_RE = re.compile(r"\b(continue|continued|cont\.?|same)\b", re.IGNORECASE)
AVOID_RE = re.compile(r"\b(avoid|avoided|contraindicated)\b", re.IGNORECASE)
REASON_RE = re.compile(r"\b(?:due to|in view of|because of|as|for)\s+(.+?)\s*$|\(([^)]+)\)\s*$", re.IGNORECASE)
NKDA_RE = re.compile(r"\b(NKDA|NKA|no known (drug )?allerg(y|ies)|nil known|no drug allerg(y|ies)|allergies?\s*:\s*(nil|none|no))\b", re.IGNORECASE)
ALLERGY_LINE_RE = re.compile(r"^\s*(drug\s+)?allerg(y|ies)\s*:|allergic to|allergy to", re.IGNORECASE)
ORDER_RE = re.compile(r"^\s*(adv\.?|advised|advise|investigations advised|plan|ordered|order|repeat|get|send|to do)\b", re.IGNORECASE)
BP_RE = re.compile(r"\bBP\s*[:\-]?\s*(\d{2,3})\s*/\s*(\d{2,3})", re.IGNORECASE)
RESULT_HEAD_RE = re.compile(r"^\s*([A-Za-z0-9 \-]+?)\s*(?:\(([^)]*)\))?\s*:\s*(.+)$")
SMOKING = [
    (re.compile(r"\b(non[- ]?smoker|never smoker|never smoked|does not smoke|doesn't smoke|no smoking|not a smoker)\b", re.I), "never"),
    (re.compile(r"\b(smok(?:ing|er)\s*(?:status)?\s*[:\-]\s*(?:never|no|nil|none|non[- ]?smoker))\b", re.I), "never"),
    (re.compile(r"\b(smok(?:ing|er)\s*(?:status)?\s*[:\-]\s*(?:ex|former|quit|stopped))\b", re.I), "former"),
    (re.compile(r"\b(smok(?:ing|er)\s*(?:status)?\s*[:\-]\s*(?:yes|current|active))\b", re.I), "current"),
    (re.compile(r"\b(ex[- ]?smoker|former smoker|quit smoking|stopped smoking|quit \d+ years?)\b", re.I), "former"),
    (re.compile(r"\b(smoker|smokes|smoking \d+|cigarettes?/day|bidis?|pack[- ]years?)\b", re.I), "current"),
]
DX_SECTIONS = ("diagnosis", "impression", "assessment", "final diagnosis", "provisional diagnosis")
MED_SECTIONS = ("rx", "plan", "current medications", "discharge medications", "medications", "treatment", "advice on discharge")
SKIP_SECTIONS = ("header",)


def _clause_bounds(text: str, mentions: list[Match], i: int) -> tuple[int, int]:
    """Text window that belongs to drug mention i: from the previous drug's end to the next drug's start."""
    lo = mentions[i - 1].end if i > 0 else 0
    hi = mentions[i + 1].start if i + 1 < len(mentions) else len(text)
    # a comma/semicolon list separator ends the clause before the next drug
    if i + 1 < len(mentions):
        seg = text[mentions[i].end:hi]
        cut = max(seg.rfind(","), seg.rfind(";"))
        if cut >= 0:
            hi = mentions[i].end + cut
    if i > 0:
        seg = text[lo:mentions[i].start]
        cut = max(seg.rfind(","), seg.rfind(";"))
        if cut >= 0:
            lo = lo + cut + 1
    return lo, hi


def _med_fact(ev: Evidence, doc: Document, m: Match, before: str, after: str, lx: Lexicon) -> Optional[Fact]:
    if AVOID_RE.search(before):
        return None
    if m.is_brand and len(m.surface) <= 4 and not FORM_RE.search(before) and not DOSE_RE.match(after.strip()):
        return None  # short brands (Pan, Mox) need context
    if m.canonical in ("penicillin", "sulfa", "sulfonamide", "nsaid"):
        return None  # classes, not prescribable products
    action = "continue"
    if STOP_RE.search(before) or STOP_RE.search(after):
        action = "stop"
    elif CHANGE_RE.search(before) or CHANGE_RE.search(after.split(",")[0]):
        action = "change"
    elif START_RE.search(before) or re.search(r"\(new\)|\bnew\b", after, re.I):
        action = "start"
    elif CONT_RE.search(before) or CONT_RE.search(after):
        action = "continue"
    attrs: dict[str, object] = {"action": action, "dose": "", "unit": "", "frequency": "", "route": ""}
    dm = DOSE_RE.search(after)
    if dm:
        attrs["dose"], attrs["unit"] = dm.group(1), dm.group(2).lower().replace("µg", "mcg").replace("gm", "g")
        if attrs["unit"] == "units":
            attrs["unit"] = "IU"
    fm = lx.freq_re.search(after)
    if fm:
        attrs["frequency"] = lx.freq_code(fm.group(1))
    du = DURATION_RE.search(after)
    if du:
        n = int(du.group(1))
        mult = {"day": 1, "week": 7, "month": 30}[du.group(2).lower().rstrip("s")]
        attrs["duration_days"] = n * mult
    qm = QTY_RE.search(after)
    if qm:
        attrs["qty"] = f"{qm.group(1)} puffs"
    for tok, code in lx.route_terms.items():
        if re.search(rf"(?<![A-Za-z]){re.escape(tok)}(?![A-Za-z])", after, re.I):
            attrs["route"] = code
            break
    if action == "stop":
        rm = REASON_RE.search(after)
        if rm:
            attrs["reason"] = (rm.group(1) or rm.group(2) or "").strip().rstrip(".")
    surface = m.surface
    if m.fuzzy:
        attrs["spelling"] = f"read '{m.surface}' as {m.canonical} (one-letter typo)"
    return Fact(patient_id=ev.patient_id, type="medication", name=m.canonical, surface=surface, attrs=attrs,
                date=ev.date, doc_id=ev.doc_id, evidence_ids=[ev.evidence_id], extractor="rules",
                confidence=(0.7 if m.fuzzy else 0.95) if (attrs["dose"] or action == "stop") else 0.8)


def _looks_like_drug(text: str, lx) -> bool:
    """A bracketed word is a brand, not a reaction, if it is a drug name or one typo away from one."""
    if lx.drug.find(text):
        return True
    w = text.strip().lower()
    if " " in w or len(w) < 6:
        return False
    from clinitrace.nlp.lexicon import osa_distance
    return any(len(k) >= 6 and " " not in k and abs(len(k) - len(w)) <= 1 and osa_distance(w, k) <= 1
               for k in lx.drug.lookup_ci)


def extract_sentence(ev: Evidence, doc: Document, lx: Optional[Lexicon] = None) -> list[Fact]:
    lx = lx or lexicon()
    text = ev.text
    sec = (ev.section or "").lower()
    facts: list[Fact] = []
    if sec in SKIP_SECTIONS:
        dm = re.search(r"Age/Sex\s*:\s*(\d{1,3})\s*(?:y(?:rs?)?)?\s*/\s*([MF])\b", text, re.I)
        if dm:
            facts.append(Fact(patient_id=ev.patient_id, type="demographic", name="age/sex", surface=dm.group(0),
                              attrs={"age": dm.group(1), "sex": dm.group(2).upper()}, date=ev.date, doc_id=ev.doc_id,
                              evidence_ids=[ev.evidence_id], extractor="rules"))
        return facts

    def mk(type_: str, name: str, surface: str, conf: float = 0.9, assertion: str = "present", **attrs: object) -> Fact:
        return Fact(patient_id=ev.patient_id, type=type_, name=name, surface=surface, attrs=dict(attrs),
                    assertion=assertion, date=ev.date, doc_id=ev.doc_id, evidence_ids=[ev.evidence_id],
                    extractor="rules", confidence=conf)

    # ---- allergies (own sentence type: no meds/problems from these lines) ----
    if ALLERGY_LINE_RE.search(text) or sec.startswith("allerg") or sec == "drug allergy":
        if NKDA_RE.search(text):
            facts.append(mk("allergy", "no known drug allergies", NKDA_RE.search(text).group(0), 0.95, none=True))
            return facts
        drugs = lx.drug.find(text)
        seen = set()
        for d in drugs:
            if d.canonical in seen:
                continue
            seen.add(d.canonical)
            after = text[d.end:]
            rm = re.search(r"\(([^)]*)\)", after)
            reaction = rm.group(1).strip() if rm else ""
            if reaction and _looks_like_drug(reaction, lx):  # "(Augmentin)" is a brand, look for the next parenthesis
                rm2 = re.search(r"\(([^)]*)\)", after[rm.end():])
                reaction = rm2.group(1).strip() if rm2 else ""
            facts.append(mk("allergy", d.canonical, d.surface, 0.9, reaction=reaction))
        if not drugs:
            m = re.search(r"(?:allerg(?:y|ies)\s*:|allergic to|allergy to)\s*([A-Za-z][\w\- ]{1,40})", text, re.I)
            if m:
                facts.append(mk("allergy", m.group(1).strip().lower(), m.group(1).strip(), 0.6, reaction=""))
        return facts

    # ---- smoking ----
    for rx, status in SMOKING:
        if "cessation" in text.lower() or "counsel" in text.lower():
            break
        sm = rx.search(text)
        if sm:
            facts.append(mk("social", "smoking status", sm.group(0), 0.9, value=status))
            break

    # ---- vitals ----
    bp = BP_RE.search(text)
    if bp:
        facts.append(mk("vital", "blood pressure", bp.group(0), 0.95, value=f"{bp.group(1)}/{bp.group(2)}", unit="mmHg"))

    # ---- medications ----
    drug_mentions = [d for d in lx.drug.find(text)]
    med_spans: list[tuple[int, int]] = []
    for i, m in enumerate(drug_mentions):
        lo, hi = _clause_bounds(text, drug_mentions, i)
        before, after = text[lo:m.start], text[m.end:hi]
        if sec in DX_SECTIONS and not (STOP_RE.search(before + after) or START_RE.search(before) or CONT_RE.search(before)):
            continue  # "Drug rash - amoxicillin-clavulanate" names a drug, it does not prescribe it
        f = _med_fact(ev, doc, m, before, after, lx)
        if f:
            facts.append(f)
            med_spans.append((m.start, hi))

    def in_med(s: int, e: int) -> bool:
        return any(s >= a and e <= b for a, b in med_spans)

    # ---- test orders ----
    is_order = bool(ORDER_RE.search(text)) or sec in ("adv", "advised", "investigations advised")
    if is_order:
        for t in lx.test.find(text):
            facts.append(mk("test_order", t.canonical, t.surface, 0.9))

    # ---- procedure / imaging results ("2D Echo: EF 40%, ...") ----
    rh = RESULT_HEAD_RE.match(text)
    if rh and not is_order:
        tests = lx.test.find(rh.group(1))
        if tests and tests[0].canonical not in lx.labs and tests[0].canonical in {"2D echo", "ECG", "chest X-ray", "USG abdomen", "TMT", "fundus examination", "urine routine"}:
            facts.append(mk("procedure", tests[0].canonical, tests[0].surface, 0.9, result=rh.group(3).strip()))

    # ---- labs with values ----
    if not is_order:
        for lm in lx.lab.find(text):
            if in_med(lm.start, lm.end):
                continue
            tail = text[lm.end:lm.end + 40]
            vm = re.match(r"\s*(?:\([^)]*\))?\s*(?:[:=\-]|is|of|was|level)?\s*(\d+(?:\.\d+)?)\s*(%|mg/dl|mg/dL|g/dl|g/dL|mmol/l|mmol/L|mIU/L|mIU/ml|ng/mL|ng/ml|U/L|mL/min(?:/1\.73m2)?)?",
                          tail, re.IGNORECASE)
            if not vm:
                continue
            val = vm.group(1)
            unit = vm.group(2) or lx.labs[lm.canonical].get("unit", "")
            try:
                flag = lx.lab_flag(lm.canonical, float(val))
            except ValueError:
                flag = ""
            facts.append(mk("lab", lm.canonical, lm.surface, 0.9, value=val, unit=unit, flag=flag))

    # ---- problems ----
    if not is_order:
        lab_hits = lx.lab.find(text)
        for pm in lx.problem.find(text):
            if in_med(pm.start, pm.end) and not re.search(r"(due to|in view of|\()", text[max(0, pm.start - 12):pm.start], re.I):
                continue
            if any(pm.start >= l.start and pm.end <= l.end for l in lab_hits):
                continue
            assertion, resolved = assertion_for(text, pm.start, pm.end, ev.section)
            attrs: dict[str, object] = {"icd10": lx.problem_icd(pm.canonical)}
            if resolved:
                attrs["status"] = "resolved"
            facts.append(mk("problem", pm.canonical, pm.surface, 0.85 if len(pm.surface) > 3 else 0.75, assertion, **attrs))
    return facts


def encounter_fact(doc: Document, evidence: list[Evidence]) -> Optional[Fact]:
    date_ev = next((e for e in evidence if e.doc_id == doc.doc_id and re.match(r"\s*Date", e.text)), None)
    first = next((e for e in evidence if e.doc_id == doc.doc_id), None)
    ev = date_ev or first
    if ev is None:
        return None
    return Fact(patient_id=doc.patient_id, type="encounter", name=doc.kind, surface=doc.title,
                attrs={"title": doc.title, "provider": doc.author}, date=doc.date, doc_id=doc.doc_id,
                evidence_ids=[ev.evidence_id], extractor="rules", confidence=1.0)


def extract_document(doc: Document, evidence: list[Evidence]) -> list[Fact]:
    lx = lexicon()
    facts: list[Fact] = []
    enc = encounter_fact(doc, evidence)
    if enc:
        facts.append(enc)
    for ev in evidence:
        if ev.doc_id == doc.doc_id:
            facts.extend(extract_sentence(ev, doc, lx))
    return facts
