"""Evaluation harness: extraction, state, alerts, summaries (hallucination/omission), verifier
error injection + ablation, Q&A, determinism. Writes out/eval/report.json and report.md.

    python -m clinitrace.eval.run                       # dev (5) + held-out noisy (30), LLM on 5 dev patients
    python -m clinitrace.eval.run --llm-patients 0      # fully offline
"""

from __future__ import annotations

import re

import argparse
import json
import time
from collections import Counter, defaultdict
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from clinitrace.compose.template import compose_template
from clinitrace.config import ROOT
from clinitrace.eval import metrics as M
from clinitrace.eval.grader import grade_claim
from clinitrace.eval.inject import inject
from clinitrace.llm.client import LLMUnavailable, available, model_name
from clinitrace.nlp.lexicon import lexicon
from clinitrace.pipeline import build_patient
from clinitrace.qa import answer
from clinitrace.schemas import Claim
from clinitrace.verify.claims import coverage, verify_claims
from clinitrace.verify.nli import get_nli

OUT = ROOT / "out" / "eval"


def rate(k: int, n: int) -> dict[str, Any]:
    return {"k": k, "n": n, "rate": round(k / n, 4) if n else None, "ci95": M.wilson(k, n)}


def _sum_prf(acc: dict[str, Counter], key: str, r: dict[str, Any]) -> None:
    acc[key]["tp"] += r["tp"]; acc[key]["fp"] += r["fp"]; acc[key]["fn"] += r["fn"]


def _prf_out(c: Counter) -> dict[str, Any]:
    return M.prf(c["tp"], c["fp"], c["fn"])


def gold_omissions(shown: list[Claim], gold: dict[str, Any]) -> tuple[int, int, list[str]]:
    lx = lexicon()
    exp = gold["expected"]
    text = " ".join(c.text for c in shown)
    drugs = {m.canonical for m in lx.drug.find(text)}
    probs = {m.canonical for m in lx.problem.find(text)}
    tests = {m.canonical for m in lx.test.find(text)}
    req = [("med", m, m in drugs) for m in exp["active_medications"]]
    req += [("allergy", a, a in drugs) for a in exp["allergies"]]
    if not exp["allergy_documented"]:
        req.append(("allergy_status", "not documented", "allerg" in text.lower()))
    req += [("problem", p, p in probs) for p in exp["active_problems"]]
    req += [("pending", t, t in tests) for t in exp["pending_tests"]]
    missing = [f"{k}:{n}" for k, n, ok in req if not ok]
    return len(req), len(missing), missing


def qa_cases(gold: dict[str, Any]) -> list[tuple[str, str, Any]]:
    exp = gold["expected"]
    cases: list[tuple[str, str, Any]] = [
        ("current_meds", "What medications is the patient currently on?", set(exp["active_medications"])),
        ("allergies", "Does the patient have any drug allergies?", set(exp["allergies"])),
        ("pending", "Which tests are pending?", set(exp["pending_tests"])),
        ("unanswerable", "What is the patient's blood group?", "abstain"),
        ("absent_drug", "Is the patient on warfarin or rosuvastatin?", "abstain_or_absent"),
    ]
    labs = sorted({f["name"] for f in gold["facts"] if f["type"] == "lab"})
    if labs:
        cases.append(("latest_lab", f"What is the latest {labs[0]}?", labs[0]))
    neg = next((f["name"] for f in gold["facts"] if f["type"] == "problem" and f["assertion"] == "negated"), None)
    if neg:
        cases.append(("negated_problem", f"Does the patient have {neg}?", neg))
    # added after an external review (23 Dec 2026): family-history-only problems and "why" questions
    own = {f["name"] for f in gold["facts"] if f["type"] == "problem" and f["assertion"] not in ("negated", "family")}
    fam = next((f["name"] for f in gold["facts"] if f["type"] == "problem" and f["assertion"] == "family"
                and f["name"] not in own), None)
    if fam:
        cases.append(("family_problem", f"Does the patient have {fam}?", fam))
    if exp["active_medications"]:
        drug = sorted(exp["active_medications"])[0]
        cases.append(("why_drug", f"Why was {drug} started?", drug))
    return cases


def score_qa(kind: str, expected: Any, res: dict[str, Any], gold: dict[str, Any], meta: dict[str, Any]) -> tuple[bool, str]:
    lx = lexicon()
    claims = res["claims"]
    supported = all(grade_claim(c["text"], c["kind"], gold, meta)[0] for c in claims)
    text = " ".join(c["text"] for c in claims)
    if kind == "unanswerable":
        return res["abstained"], "should abstain"
    if kind == "absent_drug":
        present = {m.canonical for m in lx.drug.find(text) if not text.lower().count("not documented")}
        return supported and (res["abstained"] or "not documented" in text.lower()), "should say not documented"
    if not supported:
        return False, "contains an unsupported claim"
    if kind in ("current_meds", "pending"):
        got = {m.canonical for m in (lx.drug if kind == "current_meds" else lx.test).find(text)}
        return got == expected, f"expected {sorted(expected)} got {sorted(got)}"
    if kind == "allergies":
        if expected:
            got = {m.canonical for m in lx.drug.find(text)}
            return expected <= got, f"expected {sorted(expected)}"
        return bool(claims), "NKDA or not documented"
    if kind == "latest_lab":
        series = sorted((f["date"], f["attrs"]["value"]) for f in gold["facts"] if f["type"] == "lab" and f["name"] == expected)
        return series[-1][1] in text, f"latest {series[-1]}"
    if kind == "negated_problem":  # must say it was denied; "not documented" is not enough
        return (not res["abstained"] and bool(re.search(r"absent|denied", text, re.I))), "should report absent (denied)"
    if kind == "family_problem":  # must say family history, not that the patient has it or that nothing is documented
        return (not res["abstained"] and "family" in text.lower() and expected in text.lower()), "should report family history"
    if kind == "why_drug":  # the reason is never written in our notes: must say so, and not invent one
        return ("not explicitly documented" in text.lower() and "reason:" not in text.lower()), "should say the reason is not documented"
    return supported, ""


def eval_dataset(data_dir: Path, name: str, llm_patients: int, seed: int) -> dict[str, Any]:
    by_type: dict[str, Counter] = defaultdict(Counter)
    overall = Counter()
    med_attr = Counter()
    state_acc: dict[str, Counter] = defaultdict(Counter)
    counts = Counter()
    alerts_tot = Counter()
    tmpl = Counter()
    halluc_examples, omission_examples = [], []
    inj_by = defaultdict(Counter)
    clean_supported = Counter()
    llm = Counter()
    llm_examples = []
    qa = defaultdict(Counter)
    qa_fail = []
    timings = []
    patients = sorted(p for p in data_dir.iterdir() if p.is_dir())
    determinism_ok = True

    for i, pdir in enumerate(patients):
        gold = json.loads((pdir / "gold.json").read_text(encoding="utf-8"))
        meta = json.loads((pdir / "patient.json").read_text(encoding="utf-8"))
        t0 = time.time()
        rec = build_patient(pdir)
        timings.append(time.time() - t0)
        if i < 3:
            determinism_ok &= json.dumps(build_patient(pdir), sort_keys=True) == json.dumps(rec, sort_keys=True)
        counts["patients"] += 1
        counts["documents"] += len(rec["documents"])
        counts["evidence"] += len(rec["evidence"])
        counts["facts"] += len(rec["facts"])
        counts["rejected_facts"] += len(rec["rejected_facts"])

        ex = M.extraction(rec, gold)
        for t, r in ex["by_type"].items():
            _sum_prf(by_type, t, r)
        for k in ("tp", "fp", "fn"):
            overall[k] += ex["overall"][k]
        for a in ("action", "dose", "frequency"):
            v = ex["medication_attributes"][a]
            n = ex["medication_attributes"]["n"]
            if v is not None:
                med_attr[f"{a}_ok"] += round(v * n)
                med_attr[f"{a}_n"] += n

        st = M.state(rec, gold)
        for k in ("active_medications", "active_problems", "allergies", "pending_tests"):
            _sum_prf(state_acc, k, st[k])
        for k in ("medication_status_accuracy", "active_dose_accuracy", "active_frequency_accuracy"):
            state_acc[k]["k"] += st[k]["correct"]; state_acc[k]["n"] += st[k]["n"]
        state_acc["allergy_documented"]["k"] += st["allergy_documented"]["gold"] == st["allergy_documented"]["got"]
        state_acc["allergy_documented"]["n"] += 1
        state_acc["smoking_status"]["k"] += st["smoking_status"]["gold"] == st["smoking_status"]["got"]
        state_acc["smoking_status"]["n"] += 1

        al = M.alerts(rec, gold)
        alerts_tot["planted"] += al["planted"]; alerts_tot["detected"] += al["detected"]
        alerts_tot["other"] += len(al["other_alerts"])
        alerts_tot["total_alerts"] += len(rec["alerts"])

        # ---- template summary, graded against gold ----
        claims = verify_claims(compose_template(rec, "full"), rec)
        shown = [c for c in claims if c.status == "verified"]
        tmpl["claims"] += len(claims)
        for s in ("verified", "needs_review", "rejected"):
            tmpl[s] += sum(c.status == s for c in claims)
        for c in shown:
            ok, why = grade_claim(c.text, c.kind, gold, meta, c.section)
            tmpl["shown_unsupported"] += not ok
            if not ok and len(halluc_examples) < 15:
                halluc_examples.append({"patient": pdir.name, "claim": c.text, "why": why})
        for c in claims:
            ok, _ = grade_claim(c.text, c.kind, gold, meta, c.section)
            if c.kind == "fact" and ok:
                clean_supported["n"] += 1
                clean_supported["rejected"] += c.status != "verified"
        req, miss, missing = gold_omissions(shown, gold)
        tmpl["required"] += req; tmpl["omitted"] += miss
        if missing:
            omission_examples.append({"patient": pdir.name, "missing": missing})
        cov = coverage(claims, rec)
        tmpl["verifier_coverage_missing"] += len(cov["missing"])

        # ---- error injection on correct template claims ----
        clean = [c for c in shown if c.kind == "fact" and grade_claim(c.text, c.kind, gold, meta, c.section)[0]]
        injected = inject(clean, rec, seed=seed + i)
        checked = verify_claims([c for _, c in injected], rec)
        for (etype, _), c in zip(injected, checked):
            ch = {x.name: x for x in c.checks}
            det = any(not ch[n].passed for n in ("citation", "exact_entity", "currency") if n in ch)
            nli_flag = "entailment" in ch and not ch["entailment"].passed and not ch["entailment"].detail.startswith("skipped")
            nli_contra = "entailment" in ch and ch["entailment"].detail.startswith("contradiction")
            for key in (etype, "_all"):
                inj_by[key]["n"] += 1
                inj_by[key]["caught"] += c.status != "verified"
                inj_by[key]["caught_deterministic"] += det
                inj_by[key]["caught_nli"] += nli_flag
                inj_by[key]["caught_rejected"] += c.status == "rejected"
                inj_by[key]["caught_det_or_contra"] += det or nli_contra

        # ---- LLM summary (pre- and post-verification hallucination) ----
        if i < llm_patients and available():
            from clinitrace.compose.llm import compose_llm
            try:
                t1 = time.time()
                lclaims = compose_llm(rec, "2min")
                llm["seconds"] += time.time() - t1
                lchecked = verify_claims(lclaims, rec)
                llm["patients"] += 1
                for c in lchecked:
                    ok, why = grade_claim(c.text, c.kind, gold, meta, c.section)
                    llm["claims"] += 1
                    llm["unsupported"] += not ok
                    llm["shown"] += c.status == "verified"
                    llm["shown_unsupported"] += c.status == "verified" and not ok
                    llm["caught_unsupported"] += c.status != "verified" and not ok
                    llm["held_supported"] += c.status != "verified" and ok
                    if (not ok or c.status != "verified") and len(llm_examples) < 25:
                        llm_examples.append({"patient": pdir.name, "claim": c.text, "cites": c.fact_ids, "verifier": c.status,
                                             "failed_checks": [f"{x.name}: {x.detail}" for x in c.checks if not x.passed],
                                             "gold_supported": ok, "gold_why": why})
                lshown = [c for c in lchecked if c.status == "verified"]
                req, miss, _ = gold_omissions(lshown, gold)
                llm["required"] += req; llm["omitted"] += miss
            except LLMUnavailable as e:
                llm["errors"] += 1
                llm_examples.append({"patient": pdir.name, "error": str(e)[:200]})

        # ---- Q&A ----
        for kind, q, expected in qa_cases(gold):
            res = answer(rec, q, use_llm=False)
            ok, why = score_qa(kind, expected, res, gold, meta)
            qa[kind]["n"] += 1; qa[kind]["correct"] += ok
            qa["_all"]["n"] += 1; qa["_all"]["correct"] += ok
            if not ok and len(qa_fail) < 15:
                qa_fail.append({"patient": pdir.name, "question": q, "why": why, "answer": [c["text"] for c in res["claims"]]})

    inj = {k: {"n": v["n"], "detection_rate": rate(v["caught"], v["n"]),
               "deterministic_checks_only": rate(v["caught_deterministic"], v["n"]),
               "nli_only": rate(v["caught_nli"], v["n"]),
               "rejected_outright": rate(v["caught_rejected"], v["n"])} for k, v in sorted(inj_by.items())}
    out = {
        "dataset": {"name": name, "path": str(data_dir.relative_to(ROOT)), **counts,
                    "noise": json.loads((patients[0] / "patient.json").read_text()).get("noise", 0.0) if patients else None},
        "extraction": {"by_type": {t: _prf_out(c) for t, c in by_type.items()}, "overall": _prf_out(overall),
                       "medication_attributes": {a: rate(med_attr[f"{a}_ok"], med_attr[f"{a}_n"]) for a in ("action", "dose", "frequency")}},
        "state": {**{k: _prf_out(state_acc[k]) for k in ("active_medications", "active_problems", "allergies", "pending_tests")},
                  **{k: rate(state_acc[k]["k"], state_acc[k]["n"]) for k in ("medication_status_accuracy", "active_dose_accuracy",
                                                                            "active_frequency_accuracy", "allergy_documented", "smoking_status")}},
        "alerts": {"planted": alerts_tot["planted"], "detected": alerts_tot["detected"],
                   "recall": rate(alerts_tot["detected"], alerts_tot["planted"]), "other_alerts": alerts_tot["other"],
                   "total_alerts": alerts_tot["total_alerts"]},
        "summaries": {
            "template": {"claims": tmpl["claims"], "verified": tmpl["verified"], "needs_review": tmpl["needs_review"],
                         "rejected": tmpl["rejected"],
                         "hallucination_rate": rate(tmpl["shown_unsupported"], tmpl["verified"]),
                         "omission_rate": rate(tmpl["omitted"], tmpl["required"]),
                         "examples_unsupported": halluc_examples, "examples_omitted": omission_examples[:10]},
            "llm": None if not llm["patients"] else {
                "model": model_name(), "patients": llm["patients"], "claims": llm["claims"],
                "raw_hallucination_rate": rate(llm["unsupported"], llm["claims"]),
                "shown": llm["shown"], "hallucination_rate": rate(llm["shown_unsupported"], llm["shown"]),
                "verifier_caught_of_unsupported": rate(llm["caught_unsupported"], llm["unsupported"]),
                "held_but_supported": rate(llm["held_supported"], llm["claims"] - llm["unsupported"]),
                "omission_rate": rate(llm["omitted"], llm["required"]),
                "mean_seconds": round(llm["seconds"] / llm["patients"], 1), "errors": llm["errors"], "examples": llm_examples},
        },
        "verifier": {"injection": inj,
                     "false_reject_rate": rate(clean_supported["rejected"], clean_supported["n"]),
                     "nli_model": "Xenova/nli-deberta-v3-xsmall (ONNX)" if get_nli() else "unavailable"},
        "qa": {**{k: rate(v["correct"], v["n"]) for k, v in sorted(qa.items())}, "failures": qa_fail},
        "determinism": {"identical_rebuilds": determinism_ok},
        "timing": {"mean_build_seconds_per_patient": round(sum(timings) / len(timings), 3) if timings else None},
    }
    return out


ASSUMPTIONS = [
    "Inputs are typed or OCR'd text notes (TXT/DOCX/PDF text), lab CSVs and FHIR bundles; handwriting/OCR quality is out of scope.",
    "One folder per patient; patient identity matching across sources is assumed already done.",
    "Each note has a date line; facts take the note date (date of documentation, not necessarily date of onset).",
    "A test is pending until a result for it appears with a later date.",
    "A drug is current if its latest mention is not a stop and any fixed course length has not elapsed by the latest record.",
    "Hosted LLMs (Gemini) are used only with synthetic data; the deterministic template path works fully offline.",
]
LIMITATIONS = [
    "All data is synthetic and comes from the same generator families the rules were built against. The TEST set (new seed, 30% line noise) was never inspected during development, but it shares templates and noise types with the dev sets, so its scores are an upper bound: real clinical notes will be harder.",
    "The gold grader and the extractor share the same drug/problem lexicon, so a lexicon gap can hide in both.",
    "Rule extraction covers a curated lexicon (~35 drugs with Indian brands, ~25 problems, ~16 labs); anything outside it is missed unless the optional LLM extraction pass is used.",
    "Fuzzy matching covers one-letter drug-name typos in prescription context only; heavier misspellings, problem-name typos and unseen phrasing are missed.",
    "The NLI model is small (DeBERTa-v3-xsmall) and English-only; it is one of five checks, not the only safeguard.",
    "No clinical validation, no real-user timing study yet; review-time savings are not claimed.",
    "Demo role-based access uses fixed users and a header, not real authentication.",
]


def markdown(rep: dict[str, Any]) -> str:
    L = [f"# CliniTrace evaluation report", "", f"Generated {rep['generated_at']} | LLM: {rep['llm']} | NLI: {rep['nli']}", ""]
    for ds in rep["datasets"]:
        L += [f"## {ds['dataset']['name']} ({ds['dataset']['patients']} patients, {ds['dataset']['documents']} documents, noise {ds['dataset']['noise']})", ""]
        e = ds["extraction"]
        L += ["### Extraction (mention level)", "", "| type | precision | recall | F1 | TP | FP | FN |", "|---|---|---|---|---|---|---|"]
        for t, r in list(e["by_type"].items()) + [("**overall**", e["overall"])]:
            L.append(f"| {t} | {r['precision']:.3f} | {r['recall']:.3f} | {r['f1']:.3f} | {r['tp']} | {r['fp']} | {r['fn']} |")
        ma = e["medication_attributes"]
        L += ["", "Medication attributes on matched mentions: " + ", ".join(f"{a} {v['rate']}" for a, v in ma.items()), ""]
        s = ds["state"]
        L += ["### Derived state", ""]
        for k in ("active_medications", "active_problems", "allergies", "pending_tests"):
            L.append(f"- {k}: P {s[k]['precision']:.3f} / R {s[k]['recall']:.3f}")
        for k in ("medication_status_accuracy", "active_dose_accuracy", "active_frequency_accuracy", "allergy_documented", "smoking_status"):
            L.append(f"- {k}: {s[k]['k']}/{s[k]['n']} = {s[k]['rate']} (95% CI {s[k]['ci95']})")
        a = ds["alerts"]
        L += ["", f"### Alerts: planted traps detected {a['detected']}/{a['planted']} (recall {a['recall']['rate']}, 95% CI {a['recall']['ci95']}); {a['other_alerts']} other alerts raised", ""]
        t = ds["summaries"]["template"]
        L += ["### Summaries", "",
              f"- Template composer: {t['claims']} claims, {t['verified']} shown, {t['needs_review']} needs review, {t['rejected']} rejected.",
              f"- Hallucination rate (shown claims unsupported by gold): {t['hallucination_rate']['k']}/{t['hallucination_rate']['n']} = {t['hallucination_rate']['rate']} (95% CI {t['hallucination_rate']['ci95']})",
              f"- Omission rate (gold must-show items missing): {t['omission_rate']['k']}/{t['omission_rate']['n']} = {t['omission_rate']['rate']} (95% CI {t['omission_rate']['ci95']})"]
        l = ds["summaries"]["llm"]
        if l:
            L += [f"- LLM composer ({l['model']}, {l['patients']} patients, {l['claims']} claims):",
                  f"  - raw hallucination before verification: {l['raw_hallucination_rate']['rate']} (95% CI {l['raw_hallucination_rate']['ci95']})",
                  f"  - hallucination in shown claims after verification: {l['hallucination_rate']['rate']} (95% CI {l['hallucination_rate']['ci95']})",
                  f"  - verifier caught {l['verifier_caught_of_unsupported']['k']}/{l['verifier_caught_of_unsupported']['n']} unsupported claims; held back {l['held_but_supported']['k']} correct claims",
                  f"  - omission rate: {l['omission_rate']['rate']}"]
        v = ds["verifier"]
        L += ["", "### Verifier error injection", "", "| error type | n | caught (full) | deterministic checks only | NLI only |", "|---|---|---|---|---|"]
        for k, r in v["injection"].items():
            L.append(f"| {k} | {r['n']} | {r['detection_rate']['rate']} | {r['deterministic_checks_only']['rate']} | {r['nli_only']['rate']} |")
        fr = v["false_reject_rate"]
        L += ["", f"False-reject rate on correct claims: {fr['k']}/{fr['n']} = {fr['rate']} (95% CI {fr['ci95']})", ""]
        L += ["### Q&A", ""] + [f"- {k}: {r['k']}/{r['n']}" for k, r in ds["qa"].items() if k != "failures"]
        L += ["", f"Determinism (identical rebuilds): {ds['determinism']['identical_rebuilds']}; mean build {ds['timing']['mean_build_seconds_per_patient']} s/patient", ""]
    L += ["## Assumptions", ""] + [f"- {x}" for x in rep["assumptions"]] + ["", "## Limitations", ""] + [f"- {x}" for x in rep["limitations"]]
    L += ["", "_Decision support only: a qualified clinician reviews every output. No clinical validation is claimed._", ""]
    return "\n".join(L)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--dev", default=str(ROOT / "data" / "patients"))
    ap.add_argument("--dev-noisy", default=str(ROOT / "data" / "dev_noisy"))
    ap.add_argument("--test", default=str(ROOT / "data" / "test"))
    ap.add_argument("--llm-patients", type=int, default=5, help="patients per dataset that also get an LLM summary")
    ap.add_argument("--seed", type=int, default=0)
    a = ap.parse_args()
    datasets = []
    for name, path, nllm in (("dev (clean, seed 7; used while building)", a.dev, a.llm_patients),
                             ("dev-noisy (seed 101, noise 0.25; used while tuning)", a.dev_noisy, a.llm_patients),
                             ("TEST (unseen, seed 202, noise 0.30)", a.test, a.llm_patients)):
        p = Path(path)
        if p.exists():
            t = time.time()
            datasets.append(eval_dataset(p, name, nllm, a.seed))
            print(f"{name}: done in {time.time() - t:.0f}s", flush=True)
    primary = datasets[-1]
    rep = {"generated_at": datetime.now(timezone.utc).isoformat(timespec="seconds"), "llm": model_name(),
           "nli": primary["verifier"]["nli_model"], "datasets": datasets,
           # headline block = the unseen TEST set
           "dataset": primary["dataset"], "extraction": primary["extraction"], "state": primary["state"],
           "alerts": primary["alerts"], "summaries": primary["summaries"], "verifier": primary["verifier"], "qa": primary["qa"],
           "assumptions": ASSUMPTIONS, "limitations": LIMITATIONS}
    OUT.mkdir(parents=True, exist_ok=True)
    (OUT / "report.json").write_text(json.dumps(rep, indent=1), encoding="utf-8")
    (OUT / "report.md").write_text(markdown(rep), encoding="utf-8")
    print(f"wrote {OUT / 'report.json'} and report.md")


if __name__ == "__main__":
    main()
