# CliniTrace: measured results

All numbers come from `python -m clinitrace.eval.run`. The archived run behind this page is in
[out/eval/official/report.md](out/eval/official/report.md) (full JSON alongside it).
LLM: Gemini 2.5 Flash. NLI: DeBERTa-v3-xsmall (ONNX, local). Run date: 23 Dec 2026.

## Data

| set | patients | notes | line noise | role |
|---|---|---|---|---|
| dev | 5 | 21 | none | used while building |
| dev-noisy | 30 | 126 | 25% | used while tuning |
| **TEST** | **30** | **126** | **30%** | **new seed, never inspected before this run** |

The data is synthetic Indian OPD records: notes, lab CSVs and FHIR bundles. Ground truth comes from the generator itself. Line noise adds typos,
squashed spacing, dotted frequencies (b.d.), lowercase lines and stray punctuation. Every patient has planted
traps: an allergy that conflicts with a prescription, NKDA followed by a new allergy, high potassium on a
blood-pressure drug that raises potassium, a pending test, a missing dose, metformin stopped for low kidney function, and others.

## Headline (TEST set, 30 unseen patients)

| what | result | 95% CI |
|---|---|---|
| Fact extraction F1 (1,092 mentions) | **1.000** | n/a |
| Current meds: status / dose / frequency | 168/168, 120/120, 120/120 | lower bound 0.97 or higher |
| Planted safety alerts detected | **54/54**; 0 false alerts | 0.93–1.00 |
| **Hallucination rate, shown summary claims** | **0/615** | 0–0.6% |
| Omission rate (must-show items missing) | 2/246 = 0.8% | 0.2–2.9% |
| Correct claims held for review (false holds) | 9/612 = 1.5% | 0.8–2.8% |
| Injected errors caught by the verifier | **99.76% of 2,482** | n/a |
| Q&A correct, **strict re-score** (see Q&A below) | **178/204 = 87.3%** | 82.0–91.2% |
| Q&A correct, as first reported (lenient scorer) | 202/204 = 99.0% | 96.5–99.7% |
| Same input gives same output | yes | n/a |
| Build time | 0.03 s per patient | n/a |

"Shown" means the claim passed the verifier and appears to the clinician. Claims that fail are shown
separately as "held for review" and never mixed into the summary.

## The verifier earns its place: error injection

Correct claims were mutated, 12 error types in all, and the mutated claims were run back through the verifier (TEST set):

| error type | n | caught | rule checks only | NLI model only |
|---|---|---|---|---|
| wrong dose | 119 | 100% | 100% | 98.3% |
| wrong frequency | 119 | 100% | 100% | 93.3% |
| wrong drug | 119 | 100% | 100% | **31.9%** |
| wrong lab value | 96 | 100% | 100% | 100% |
| wrong date | 548 | 100% | 100% | 97.3% |
| stopped drug shown as current | 42 | 100% | 100% | 88.1% |
| negation flip ("no CAD" to "CAD") | 54 | 100% | 100% | 79.6% |
| resolved problem shown as active | 30 | 100% | 100% | 100% |
| fabricated allergy | 30 | 100% | 100% | 60.0% |
| fabricated sentence | 119 | 100% | 100% | 100% |
| missing citation | 603 | 100% | 100% | 67.7% |
| wrong citation | 603 | 99.0% | 97.0% | 69.0% |
| **all** | **2,482** | **99.76%** | 99.27% | 79.2% |

What the ablation shows:

- An NLI model on its own misses 2 in 3 wrong-drug errors.
- The rule checks (citation, exact entity, numbers and dates, currency) do most of the work.
- NLI adds the last bit on wrong citations, and the rule checks miss there without it.

## LLM summaries (Gemini 2.5 Flash)

Every LLM claim must cite fact IDs and goes through the same verifier as the template summaries.

| set | patients | claims | raw hallucination | shown hallucination | correct claims held | omission |
|---|---|---|---|---|---|---|
| dev | 5 | 82 | 0 | 0 | 0 | 2.4% |
| dev-noisy | 2* | 34 | 0 | 0 | 0 | 0% |
| TEST | 4* | 62 | 0 (CI 0–5.8%) | 0 | 0 | 3.1% |

\*The other patients failed on Gemini errors: HTTP 503 "high demand" on every model in the fallback chain, and one timeout.

- **The samples are small.** Read these figures as "no errors seen in 178 claims", not as a measured rate.
- **An earlier run found real problems, since fixed.** It used a prompt that allowed fragments like "Type 2 DM". There, Gemini's raw hallucination rate was 1.4–2.6%, and the verifier caught those claims. But it also held about 45% of correct claims, because a fragment cannot be checked against the source. The prompt now requires one full sentence per claim.
- **The default is the deterministic template.** It needs no network and gave the 0/615 result above. The LLM path is optional.

## Q&A

Official TEST run (before any of the fixes below):

| question type | as first reported | strict re-score |
|---|---|---|
| current medications | 29/30 | 29/30 |
| drug allergies | 29/30 | 29/30 |
| latest lab value | 30/30 | 30/30 |
| pending tests | 30/30 | 30/30 |
| denied problem ("Does the patient have TB?" when the note says "No h/o TB") | 24/24 | **0/24** |
| drug never prescribed | 30/30 | 30/30 |
| unanswerable ("What is the patient's blood group?") answered as not documented | 30/30 | 30/30 |
| **all** | 202/204 | **178/204** |

**Correction (external review, 23 Dec 2026).**
- **The denied-problem row was wrong.** Every one of those answers was "Not documented in the available records".
  - The verifier rejected any claim that cited a denied or family-history fact, even when the sentence itself said "denied".
  - The scorer accepted "Not documented" as a pass, so the bug was invisible.
  - Under a scorer that requires the answer to say the problem was denied, that row is 0/24. That makes the official Q&A score 178/204, not 202/204.
- **The last row was also mislabeled.** It previously read "Why was X started?", but the question actually asked is about blood group.
- **Two question types were never asked:** family-history-only problems, and "why" questions about a drug.

### The two TEST misses, and what changed after this run

Both were correct claims that the NLI model rated "neutral", so the verifier held them for review:

1. **P017, current medications.** "Isosorbide mononitrate (Monotrate) 30 mg once daily…" was held (entailment 0.32), so the shown list had 5 of 6 drugs.
   - Holding an unconfirmed claim is the intended behavior. The UI shows it under "held for review".
2. **P009, drug allergies.** The note reads `Amoxicillin-clavulanate (Augmetnin) (urticarial rash)`, with the brand misspelled by noise.
   - The parser took "Augmetnin" as the reaction. The resulting claim was held, and Q&A then answered **"Not documented"** while an allergy was on record. That is a safety bug.

Two fixes were made after the TEST run. A regression test covers both.

- A bracketed word one typo away from a drug name is treated as a brand, not a reaction.
- Q&A never says "Not documented" when relevant statements exist but were held. It says they could not be confirmed and points to them.

**The TEST figures above are from before these fixes.** Re-scoring TEST after fixing what it exposed would no
longer be a held-out measurement. The next unseen test set needs a new seed.

### Fixes after the external review (23 Dec 2026)

Found by a reviewer on dev patient P001, then fixed. Each has a regression test.

1. **Denied and family-history problems**
   - The verifier now accepts a claim that cites a denied or family-history fact only if the sentence itself says so ("recorded as absent (denied)", "in a family member (family history)").
   - A claim that presents a family member's condition as the patient's own is still rejected.
2. **"Why" questions about a drug**
   - The answer gives the documented history and then says "The reason for starting X is not explicitly documented".
   - If a stop reason is recorded, it is given instead (for example "stopped (reason: eGFR 38)").
3. **Timeline**
   - A drug whose first mention is "Continue …" is shown as "Continued", not "Started".
4. **Evaluation**
   - The denied-problem scorer now requires the word absent or denied.
   - Two new question types: family-history-only problems ("Does the patient have CAD?" when only the father has it), and "Why was X started?".
   - The grader now tells denied apart from family history, and checks dose-history lines against the record for that date.

Q&A after the fixes (offline run, same data):

| question type | dev (5) | dev-noisy (30) | TEST (30) |
|---|---|---|---|
| current medications | 5/5 | 30/30 | 29/30 |
| drug allergies | 5/5 | 30/30 | 30/30 |
| latest lab value | 5/5 | 30/30 | 30/30 |
| pending tests | 5/5 | 30/30 | 30/30 |
| denied problem | 4/4 | 24/24 | 24/24 |
| family-history-only problem (new) | 1/1 | 6/6 | 6/6 |
| "Why was X started?" (new) | 5/5 | 30/30 | 30/30 |
| drug never prescribed | 5/5 | 30/30 | 30/30 |
| unanswerable (blood group) | 5/5 | 30/30 | 30/30 |
| **all** | 40/40 | 240/240 | **239/240** (CI 97.7–99.9%) |

- **These TEST numbers are not a held-out result.**
  - The fixes were made on dev data only, and no TEST output was examined to make them.
  - But TEST had already shown the allergy-parsing bug earlier, so read 239/240 as a check that nothing broke.
  - The one TEST miss is P017's isosorbide line, which the NLI model holds for review, as before.
- **The rest of the evaluation did not change with these fixes:**
  - extraction F1 1.000;
  - 54/54 planted alerts;
  - 0/616 hallucinations in shown claims;
  - 99.76% of injected errors caught.

  The full report is in `out/eval/report_review_fix.md`.

## How to read these numbers

- **The scores are an upper bound.** TEST was never inspected during development, but it comes from the same generator family as the dev
  sets: same templates, same noise types. Real notes will be harder.
- **The extractor and the grader share one lexicon.** A drug missing from the lexicon would be missed by both.
- **There is no clinical validation and no timing study with clinicians.** We do not claim review-time savings.
- **The tool supports decisions only.** A qualified clinician reviews every output.

## Reproduce

```powershell
.venv\Scripts\python.exe -m clinitrace.synth.generator --n 30 --seed 202 --noise 0.30 --out data\test
.venv\Scripts\python.exe -m clinitrace.pipeline
.venv\Scripts\python.exe -m clinitrace.eval.run --llm-patients 5    # --llm-patients 0 runs fully offline
.venv\Scripts\python.exe -m pytest -q tests
```
