"""Regression tests for the safety-relevant behaviour. Run: .venv\\Scripts\\python -m pytest -q"""

from __future__ import annotations

from pathlib import Path

import pytest

from clinitrace.compose.template import compose_template
from clinitrace.ingest.segment import segment
from clinitrace.nlp.context import assertion_for
from clinitrace.nlp.lexicon import lexicon
from clinitrace.pipeline import build_patient
from clinitrace.schemas import Claim, Document
from clinitrace.verify.claims import verify_claims

ROOT = Path(__file__).resolve().parents[1]
DEV = ROOT / "data" / "patients"


def facts_of(text: str):
    from clinitrace.extract.rules import extract_document

    doc = Document(doc_id="T-N1", patient_id="T", text="OPD NOTE\nDate: 01/02/2026\n\n" + text + "\n", date="2026-02-01")
    return extract_document(doc, segment(doc, 1))


def test_indian_brand_and_dosing():
    fs = [f for f in facts_of("Rx:\n1. Tab. Glycomet 500 mg 1-0-1\n2. Continue T. Telma 40 mg OD") if f.type == "medication"]
    assert {(f.name, f.attrs["dose"], f.attrs["frequency"]) for f in fs} == {("metformin", "500", "BD"), ("telmisartan", "40", "OD")}


def test_stop_with_reason():
    f = next(f for f in facts_of("Rx:\nTab. Zerodol discontinued due to gastritis") if f.type == "medication")
    assert f.attrs["action"] == "stop" and f.attrs["reason"] == "gastritis"


def test_negation_and_family():
    fs = {f.name: f.assertion for f in facts_of("History:\nNo h/o TB or Bronchial asthma.\nFamily history: Father - CAD.") if f.type == "problem"}
    assert fs == {"tuberculosis": "negated", "bronchial asthma": "negated", "coronary artery disease": "family"}


def test_nkda_is_not_a_medication():
    fs = [f for f in facts_of("Allergies: Amoxicillin-clavulanate (Augmentin) (urticarial rash)") if f.type != "encounter"]
    assert [(f.type, f.name, f.attrs.get("reaction")) for f in fs] == [("allergy", "amoxicillin-clavulanate", "urticarial rash")]


def test_fuzzy_typo_only_in_rx_context():
    lx = lexicon()
    assert [m.canonical for m in lx.drug.find("Stop Tab. Augmetnin")] == ["amoxicillin-clavulanate"]
    assert lx.drug.find("Patient continues regularly") == []


def test_resolved_assertion():
    s = "2. Drug rash - resolved"
    assert assertion_for(s, 3, 12) == ("present", True)


@pytest.fixture(scope="module")
def p002():
    return build_patient(DEV / "P002")


def test_allergy_conflict_alert(p002):
    rules = {(a["rule"], a["subject"]) for a in p002["alerts"]}
    assert ("allergy_drug_conflict", "amoxicillin-clavulanate") in rules


def test_completed_course_not_current(p002):
    meds = {m["name"]: m["status"] for m in p002["state"]["medications"]}
    assert meds["amoxicillin-clavulanate"] == "completed" and meds["pantoprazole"] == "stopped"


def test_template_summary_all_verified(p002):
    claims = verify_claims(compose_template(p002, "full"), p002)
    assert all(c.status == "verified" for c in claims), [(c.text, c.checks) for c in claims if c.status != "verified"]


@pytest.mark.parametrize("text,fids", [
    ("Pantoprazole 40 mg once daily (OD) is a current medication, last documented 11 Aug 2026.", None),  # stopped drug as current
    ("Aspirin 150 mg once daily (OD) is a current medication, last documented 11 Aug 2026.", None),       # wrong dose
    ("Warfarin 5 mg once daily (OD) is a current medication, last documented 11 Aug 2026.", None),        # fabricated drug
    ("Aspirin 75 mg once daily (OD) is a current medication, last documented 11 Aug 2026.", []),          # no citation
])
def test_verifier_rejects_errors(p002, text, fids):
    asp = next(m for m in p002["state"]["medications"] if m["name"] == "aspirin")
    pan = next(m for m in p002["state"]["medications"] if m["name"] == "pantoprazole")
    cite = [pan["history"][0]["fact_id"]] if "Pantoprazole" in text else asp["fact_ids"][-1:]
    c = Claim(claim_id="X", section="medications", text=text, fact_ids=cite if fids is None else fids)
    assert verify_claims([c], p002)[0].status != "verified"


def test_deterministic_rebuild():
    import json

    a, b = build_patient(DEV / "P001"), build_patient(DEV / "P001")
    assert json.dumps(a, sort_keys=True) == json.dumps(b, sort_keys=True)


def test_audit_chain_detects_tampering(tmp_path):
    from clinitrace import audit

    p = tmp_path / "audit.jsonl"
    for i in range(3):
        audit.log("dr.mehta", "view_summary", "P001", {"i": i}, path=p)
    assert audit.verify_chain(p)["valid"]
    lines = p.read_text().splitlines()
    lines[1] = lines[1].replace('"i": 1', '"i": 9')
    p.write_text("\n".join(lines) + "\n")
    assert not audit.verify_chain(p)["valid"]


def test_misspelled_brand_is_not_reaction_and_held_answer_not_abstain():
    from clinitrace.extract.rules import _looks_like_drug
    from clinitrace.nlp.lexicon import lexicon
    from clinitrace import qa
    lx = lexicon()
    assert _looks_like_drug("Augmetnin", lx) and not _looks_like_drug("urticarial rash", lx)
    rec = build_patient(DEV / "P001")
    orig = qa.verify_claims
    def hold_all(claims, rec, **kw):
        out = orig(claims, rec, **kw)
        for c in out:
            c.status = "needs_review"
        return out
    qa.verify_claims = hold_all
    try:
        r = qa.answer(rec, "What medications is the patient currently on?", use_llm=False)
    finally:
        qa.verify_claims = orig
    assert r["claims"][0]["text"] == qa.HELD and not r["abstained"] and r["held_for_review"]


def test_family_and_denied_problems_answered_not_hidden():
    """Review 23 Dec 2026: these answers were rejected by the verifier and replaced by 'Not documented'."""
    from clinitrace.qa import answer
    rec = build_patient(DEV / "P001")  # "Family history: Father - CAD"; "No h/o TB"
    fam = answer(rec, "Does the patient have CAD?", use_llm=False)
    assert not fam["abstained"]
    assert any("family" in c["text"] and "coronary artery disease" in c["text"] for c in fam["claims"])
    neg = answer(rec, "Does the patient have tuberculosis?", use_llm=False)
    assert not neg["abstained"] and any("denied" in c["text"] for c in neg["claims"])


def test_family_fact_still_cannot_be_presented_as_patients_own():
    rec = build_patient(DEV / "P001")
    fam = next(f for f in rec["facts"] if f["type"] == "problem" and f["assertion"] == "family")
    c = Claim(claim_id="X", section="problems", text="Coronary artery disease is an active problem.", fact_ids=[fam["fact_id"]])
    assert verify_claims([c], rec)[0].status == "rejected"


def test_why_question_says_reason_not_documented():
    from clinitrace.qa import answer
    r = answer(build_patient(DEV / "P001"), "Why was metformin started?", use_llm=False)
    texts = [c["text"] for c in r["claims"]]
    assert any("not explicitly documented" in t for t in texts)
    assert any(t.startswith("Metformin") for t in texts)  # the documented history is still given
    r5 = answer(build_patient(DEV / "P005"), "Why was metformin stopped?", use_llm=False)
    assert any("eGFR" in c["text"] for c in r5["claims"])  # a documented stop reason is reported, not denied
    assert not any("not explicitly documented" in c["text"] for c in r5["claims"])


def test_short_drug_name_is_understood():
    from clinitrace.qa import answer
    r = answer(build_patient(DEV / "P002"), "Why was isosorbide started?", use_llm=False)
    texts = [c["text"] for c in r["claims"]]
    assert all("isosorbide" in t.lower() for t in texts), texts  # nothing about other drugs
    assert any("started" in t for t in texts) and any("not explicitly documented" in t for t in texts)


def test_timeline_first_mention_continue_is_not_started():
    rec = build_patient(DEV / "P001")  # first note: "Continue T. Metformin 500 mg BD"
    labels = [e["label"] for e in rec["state"]["timeline"] if "metformin" in e["label"]]
    assert labels[0] == "Continued metformin 500 mg BD"
