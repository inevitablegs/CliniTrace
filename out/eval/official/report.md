# CliniTrace evaluation report

Generated 2026-12-23T11:58:04+00:00 | LLM: gemini:gemini-2.5-flash | NLI: Xenova/nli-deberta-v3-xsmall (ONNX)

## dev (clean, seed 7; used while building) (5 patients, 21 documents, noise 0.0)

### Extraction (mention level)

| type | precision | recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| medication | 1.000 | 1.000 | 1.000 | 64 | 0 | 0 |
| problem | 1.000 | 1.000 | 1.000 | 52 | 0 | 0 |
| allergy | 1.000 | 1.000 | 1.000 | 5 | 0 | 0 |
| lab | 1.000 | 1.000 | 1.000 | 18 | 0 | 0 |
| test_order | 1.000 | 1.000 | 1.000 | 13 | 0 | 0 |
| procedure | 1.000 | 1.000 | 1.000 | 2 | 0 | 0 |
| vital | 1.000 | 1.000 | 1.000 | 9 | 0 | 0 |
| social | 1.000 | 1.000 | 1.000 | 4 | 0 | 0 |
| encounter | 1.000 | 1.000 | 1.000 | 15 | 0 | 0 |
| **overall** | 1.000 | 1.000 | 1.000 | 182 | 0 | 0 |

Medication attributes on matched mentions: action 1.0, dose 1.0, frequency 1.0

### Derived state

- active_medications: P 1.000 / R 1.000
- active_problems: P 1.000 / R 1.000
- allergies: P 1.000 / R 1.000
- pending_tests: P 1.000 / R 1.000
- medication_status_accuracy: 28/28 = 1.0 (95% CI [0.8794, 1.0])
- active_dose_accuracy: 20/20 = 1.0 (95% CI [0.8389, 1.0])
- active_frequency_accuracy: 20/20 = 1.0 (95% CI [0.8389, 1.0])
- allergy_documented: 5/5 = 1.0 (95% CI [0.5655, 1.0])
- smoking_status: 5/5 = 1.0 (95% CI [0.5655, 1.0])

### Alerts: planted traps detected 9/9 (recall 1.0, 95% CI [0.7008, 1.0]); 0 other alerts raised

### Summaries

- Template composer: 104 claims, 104 shown, 0 needs review, 0 rejected.
- Hallucination rate (shown claims unsupported by gold): 0/104 = 0.0 (95% CI [0.0, 0.0356])
- Omission rate (gold must-show items missing): 0/41 = 0.0 (95% CI [0.0, 0.0857])
- LLM composer (gemini:gemini-2.5-flash, 5 patients, 82 claims):
  - raw hallucination before verification: 0.0 (95% CI [0.0, 0.0448])
  - hallucination in shown claims after verification: 0.0 (95% CI [0.0, 0.0448])
  - verifier caught 0/0 unsupported claims; held back 0 correct claims
  - omission rate: 0.0244

### Verifier error injection

| error type | n | caught (full) | deterministic checks only | NLI only |
|---|---|---|---|---|
| _all | 418 | 0.9952 | 0.9952 | 0.7799 |
| added_fabrication | 20 | 1.0 | 1.0 | 1.0 |
| fabricated_allergy | 5 | 1.0 | 1.0 | 0.6 |
| negation_flip | 9 | 1.0 | 1.0 | 0.7778 |
| no_citation | 102 | 1.0 | 1.0 | 0.6667 |
| resolved_as_active | 5 | 1.0 | 1.0 | 1.0 |
| stopped_as_current | 7 | 1.0 | 1.0 | 0.8571 |
| wrong_citation | 102 | 0.9804 | 0.9804 | 0.6667 |
| wrong_date | 92 | 1.0 | 1.0 | 0.9674 |
| wrong_dose | 20 | 1.0 | 1.0 | 1.0 |
| wrong_drug | 20 | 1.0 | 1.0 | 0.3 |
| wrong_frequency | 20 | 1.0 | 1.0 | 0.9 |
| wrong_lab_value | 16 | 1.0 | 1.0 | 1.0 |

False-reject rate on correct claims: 0/102 = 0.0 (95% CI [0.0, 0.0363])

### Q&A

- _all: 34/34
- absent_drug: 5/5
- allergies: 5/5
- current_meds: 5/5
- latest_lab: 5/5
- negated_problem: 4/4
- pending: 5/5
- unanswerable: 5/5

Determinism (identical rebuilds): True; mean build 0.02 s/patient

## dev-noisy (seed 101, noise 0.25; used while tuning) (30 patients, 126 documents, noise 0.25)

### Extraction (mention level)

| type | precision | recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| medication | 1.000 | 1.000 | 1.000 | 384 | 0 | 0 |
| problem | 1.000 | 1.000 | 1.000 | 312 | 0 | 0 |
| allergy | 1.000 | 1.000 | 1.000 | 30 | 0 | 0 |
| lab | 1.000 | 1.000 | 1.000 | 108 | 0 | 0 |
| test_order | 1.000 | 1.000 | 1.000 | 78 | 0 | 0 |
| procedure | 1.000 | 1.000 | 1.000 | 12 | 0 | 0 |
| vital | 1.000 | 1.000 | 1.000 | 54 | 0 | 0 |
| social | 1.000 | 1.000 | 1.000 | 24 | 0 | 0 |
| encounter | 1.000 | 1.000 | 1.000 | 90 | 0 | 0 |
| **overall** | 1.000 | 1.000 | 1.000 | 1092 | 0 | 0 |

Medication attributes on matched mentions: action 1.0, dose 1.0, frequency 1.0

### Derived state

- active_medications: P 1.000 / R 1.000
- active_problems: P 1.000 / R 1.000
- allergies: P 1.000 / R 1.000
- pending_tests: P 1.000 / R 1.000
- medication_status_accuracy: 168/168 = 1.0 (95% CI [0.9776, 1.0])
- active_dose_accuracy: 120/120 = 1.0 (95% CI [0.969, 1.0])
- active_frequency_accuracy: 120/120 = 1.0 (95% CI [0.969, 1.0])
- allergy_documented: 30/30 = 1.0 (95% CI [0.8865, 1.0])
- smoking_status: 30/30 = 1.0 (95% CI [0.8865, 1.0])

### Alerts: planted traps detected 54/54 (recall 1.0, 95% CI [0.9336, 1.0]); 0 other alerts raised

### Summaries

- Template composer: 624 claims, 618 shown, 6 needs review, 0 rejected.
- Hallucination rate (shown claims unsupported by gold): 0/618 = 0.0 (95% CI [0.0, 0.0062])
- Omission rate (gold must-show items missing): 1/246 = 0.0041 (95% CI [0.0007, 0.0227])
- LLM composer (gemini:gemini-2.5-flash, 2 patients, 34 claims):
  - raw hallucination before verification: 0.0 (95% CI [0.0, 0.1015])
  - hallucination in shown claims after verification: 0.0 (95% CI [0.0, 0.1015])
  - verifier caught 0/0 unsupported claims; held back 0 correct claims
  - omission rate: 0.0

### Verifier error injection

| error type | n | caught (full) | deterministic checks only | NLI only |
|---|---|---|---|---|
| _all | 2495 | 0.9976 | 0.992 | 0.7868 |
| added_fabrication | 120 | 1.0 | 1.0 | 1.0 |
| fabricated_allergy | 30 | 1.0 | 1.0 | 0.6667 |
| negation_flip | 54 | 1.0 | 1.0 | 0.7963 |
| no_citation | 606 | 1.0 | 1.0 | 0.6799 |
| resolved_as_active | 30 | 1.0 | 1.0 | 1.0 |
| stopped_as_current | 42 | 1.0 | 1.0 | 0.8095 |
| wrong_citation | 606 | 0.9901 | 0.9686 | 0.6799 |
| wrong_date | 551 | 1.0 | 1.0 | 0.9619 |
| wrong_dose | 120 | 1.0 | 1.0 | 0.975 |
| wrong_drug | 120 | 1.0 | 1.0 | 0.3167 |
| wrong_frequency | 120 | 1.0 | 1.0 | 0.925 |
| wrong_lab_value | 96 | 1.0 | 0.9896 | 1.0 |

False-reject rate on correct claims: 6/612 = 0.0098 (95% CI [0.0045, 0.0212])

### Q&A

- _all: 204/204
- absent_drug: 30/30
- allergies: 30/30
- current_meds: 30/30
- latest_lab: 30/30
- negated_problem: 24/24
- pending: 30/30
- unanswerable: 30/30

Determinism (identical rebuilds): True; mean build 0.011 s/patient

## TEST (unseen, seed 202, noise 0.30) (30 patients, 126 documents, noise 0.3)

### Extraction (mention level)

| type | precision | recall | F1 | TP | FP | FN |
|---|---|---|---|---|---|---|
| medication | 1.000 | 1.000 | 1.000 | 384 | 0 | 0 |
| problem | 1.000 | 1.000 | 1.000 | 312 | 0 | 0 |
| allergy | 1.000 | 1.000 | 1.000 | 30 | 0 | 0 |
| lab | 1.000 | 1.000 | 1.000 | 108 | 0 | 0 |
| test_order | 1.000 | 1.000 | 1.000 | 78 | 0 | 0 |
| procedure | 1.000 | 1.000 | 1.000 | 12 | 0 | 0 |
| vital | 1.000 | 1.000 | 1.000 | 54 | 0 | 0 |
| social | 1.000 | 1.000 | 1.000 | 24 | 0 | 0 |
| encounter | 1.000 | 1.000 | 1.000 | 90 | 0 | 0 |
| **overall** | 1.000 | 1.000 | 1.000 | 1092 | 0 | 0 |

Medication attributes on matched mentions: action 1.0, dose 1.0, frequency 1.0

### Derived state

- active_medications: P 1.000 / R 1.000
- active_problems: P 1.000 / R 1.000
- allergies: P 1.000 / R 1.000
- pending_tests: P 1.000 / R 1.000
- medication_status_accuracy: 168/168 = 1.0 (95% CI [0.9776, 1.0])
- active_dose_accuracy: 120/120 = 1.0 (95% CI [0.969, 1.0])
- active_frequency_accuracy: 120/120 = 1.0 (95% CI [0.969, 1.0])
- allergy_documented: 30/30 = 1.0 (95% CI [0.8865, 1.0])
- smoking_status: 30/30 = 1.0 (95% CI [0.8865, 1.0])

### Alerts: planted traps detected 54/54 (recall 1.0, 95% CI [0.9336, 1.0]); 0 other alerts raised

### Summaries

- Template composer: 624 claims, 615 shown, 9 needs review, 0 rejected.
- Hallucination rate (shown claims unsupported by gold): 0/615 = 0.0 (95% CI [0.0, 0.0062])
- Omission rate (gold must-show items missing): 2/246 = 0.0081 (95% CI [0.0022, 0.0292])
- LLM composer (gemini:gemini-2.5-flash, 4 patients, 62 claims):
  - raw hallucination before verification: 0.0 (95% CI [0.0, 0.0583])
  - hallucination in shown claims after verification: 0.0 (95% CI [0.0, 0.0583])
  - verifier caught 0/0 unsupported claims; held back 0 correct claims
  - omission rate: 0.0312

### Verifier error injection

| error type | n | caught (full) | deterministic checks only | NLI only |
|---|---|---|---|---|
| _all | 2482 | 0.9976 | 0.9927 | 0.7921 |
| added_fabrication | 119 | 1.0 | 1.0 | 1.0 |
| fabricated_allergy | 30 | 1.0 | 1.0 | 0.6 |
| negation_flip | 54 | 1.0 | 1.0 | 0.7963 |
| no_citation | 603 | 1.0 | 1.0 | 0.6766 |
| resolved_as_active | 30 | 1.0 | 1.0 | 1.0 |
| stopped_as_current | 42 | 1.0 | 1.0 | 0.881 |
| wrong_citation | 603 | 0.99 | 0.9701 | 0.6899 |
| wrong_date | 548 | 1.0 | 1.0 | 0.9726 |
| wrong_dose | 119 | 1.0 | 1.0 | 0.9832 |
| wrong_drug | 119 | 1.0 | 1.0 | 0.3193 |
| wrong_frequency | 119 | 1.0 | 1.0 | 0.9328 |
| wrong_lab_value | 96 | 1.0 | 1.0 | 1.0 |

False-reject rate on correct claims: 9/612 = 0.0147 (95% CI [0.0078, 0.0277])

### Q&A

- _all: 202/204
- absent_drug: 30/30
- allergies: 29/30
- current_meds: 29/30
- latest_lab: 30/30
- negated_problem: 24/24
- pending: 30/30
- unanswerable: 30/30

Determinism (identical rebuilds): True; mean build 0.031 s/patient

## Assumptions

- Inputs are typed or OCR'd text notes (TXT/DOCX/PDF text), lab CSVs and FHIR bundles; handwriting/OCR quality is out of scope.
- One folder per patient; patient identity matching across sources is assumed already done.
- Each note has a date line; facts take the note date (date of documentation, not necessarily date of onset).
- A test is pending until a result for it appears with a later date.
- A drug is current if its latest mention is not a stop and any fixed course length has not elapsed by the latest record.
- Hosted LLMs (Gemini) are used only with synthetic data; the deterministic template path works fully offline.

## Limitations

- All data is synthetic and comes from the same generator families the rules were built against. The TEST set (new seed, 30% line noise) was never inspected during development, but it shares templates and noise types with the dev sets, so its scores are an upper bound: real clinical notes will be harder.
- The gold grader and the extractor share the same drug/problem lexicon, so a lexicon gap can hide in both.
- Rule extraction covers a curated lexicon (~35 drugs with Indian brands, ~25 problems, ~16 labs); anything outside it is missed unless the optional LLM extraction pass is used.
- Fuzzy matching covers one-letter drug-name typos in prescription context only; heavier misspellings, problem-name typos and unseen phrasing are missed.
- The NLI model is small (DeBERTa-v3-xsmall) and English-only; it is one of five checks, not the only safeguard.
- No clinical validation, no real-user timing study yet; review-time savings are not claimed.
- Demo role-based access uses fixed users and a header, not real authentication.

_Decision support only: a qualified clinician reviews every output. No clinical validation is claimed._
