# CliniTrace: source-grounded patient summary copilot

TechFiesta '27, problem HC-02 (Intelligent Clinical Documentation & Patient-Summary Copilot), team Hackathon-Club.

- Live demo: https://clinitrace-demo-584632137470.asia-south1.run.app
- Code: https://github.com/inevitablegs/CliniTrace

CliniTrace turns clinical notes, lab CSVs and FHIR records into short patient summaries in which
**every statement links to the exact source line it came from**. It extracts facts, checks them,
then writes the summary, then checks every summary sentence again. If a check fails, the sentence
is held for review and not shown as fact. If something isn't in the records, it says "Not documented".

> **Decision support only.** A qualified clinician reviews every output. This prototype runs on
> SYNTHETIC data and is not clinically validated.

## Pipeline

```
notes (TXT/DOCX/PDF), photos and scanned PDFs (OCR), lab CSV, FHIR bundle
  -> L0 OCR (uploads only): local RapidOCR, or Gemini on Vertex AI; per-line confidence kept
  -> L1 ingest: sections + sentences, each with an Evidence ID (E1, E2, ...)
  -> L3 extract: rules, negation-aware (ConText-style), Indian brands (Glycomet -> metformin),
                 OD/BD/TDS/1-0-1 dosing; optional LLM pass
  -> L7 fact verifier: entity, values and date must literally appear in the cited sentence
  -> L4 fact store (SQLite): current drug state (start/continue/change/stop/fixed courses),
                 problem list, allergies, latest labs, pending tests, timeline
  -> missing-info + safety alerts (YAML rules)
  -> L6 composer: atomic cited claims (template = offline/deterministic, or LLM = Gemini)
  -> L7 claim verifier, 5 checks:
       1 citation   2 exact entity/number/date/frequency   3 entailment (DeBERTa NLI, a different model)
       4 currency (nothing stopped/resolved shown as current)   5 coverage (nothing important left out)
       + OCR quality: a claim citing a weakly-read OCR line is held for a human
  -> L9 clinician UI: summary (30 s / 2 min / full), SBAR handover, timeline, Q&A, alerts,
     click-a-chip source viewer, review drawer, evaluation dashboard, audit log
```

| problem-statement capability | where |
|---|---|
| Clinical-note summarization | `clinitrace/compose/` (template + LLM), views 30 s / 2 min / full |
| Timeline generation | `clinitrace/store/state.py::timeline`, Timeline tab |
| Problem-list extraction | rules + `problem_state` (active / resolved / historical; negated and family history excluded) |
| Medication / history extraction | rules + `medication_state` (replays start/continue/change/stop, completes fixed courses) |
| Source-linked summaries | every claim carries fact IDs -> evidence IDs -> char offsets in the source document |
| Natural-language clinical queries | `clinitrace/qa.py`: deterministic router + BM25 retrieval + cited LLM answer, abstains when unsupported |
| Missing-information alerts | `clinitrace/alerts/rules.yaml` + `engine.py` |
| Hallucination / error rate | `clinitrace/eval/`: gold grader (independent of the verifier), error injection, ablation |

## Quick start (Windows PowerShell)

```powershell
python -m venv .venv; .venv\Scripts\activate
pip install -r requirements.txt
powershell -File scripts/get_models.ps1                       # NLI model for verifier check 3 (~285 MB)

python -m clinitrace.synth.generator --n 5 --seed 7 --out data/patients   # demo patients (already present)
python -m clinitrace.pipeline                                 # build the fact store
cd frontend; npm ci; npm run build; cd ..                     # build the UI once
python -m uvicorn clinitrace.api:app --port 8000              # open http://localhost:8000
```

Demo users (pick one on the first screen): `dr.mehta` (doctor), `nurse.asha` (nurse), `qa.admin` (quality reviewer).

LLM: set `GEMINI_API_KEY` to enable the LLM composer, LLM Q&A and LLM extraction (default model
`gemini-2.5-flash`, with fallbacks). Or set `CLINITRACE_LLM=vertex` to use Gemini on Vertex AI instead (same
auth as online OCR; model `CLINITRACE_VERTEX_LLM_MODEL`, default `gemini-3.5-flash`); the public demo does this, with
`CLINITRACE_LLM_LIMIT_PER_IP_HOUR` / `CLINITRACE_LLM_LIMIT_PER_DAY` limits. Set `CLINITRACE_LLM=none` for a fully offline, deterministic run:
the template composer, rule-based Q&A, alerts and verifier all work without any network.

Evaluate: `python -m clinitrace.eval.run` writes `out/eval/report.json` and `out/eval/report.md`.
Tests: `python -m pytest -q`.

## Uploading records and OCR

In the UI, doctors and nurses can **add a patient** or **add records** to any patient: typed notes
(TXT/DOCX/PDF), photos (JPG/PNG/WEBP/TIFF), scanned PDFs, lab CSVs (`date,test,value,unit`) and FHIR bundles.
Files go to `data/uploads/<patient>/` (git-ignored). The demo data in `data/patients` is never modified;
uploads for a demo patient are merged on top of it.

Photos and image-only PDFs are OCR'd once, at upload time, with the engine the uploader picks:

| engine | where it runs | strengths | confidence |
|---|---|---|---|
| **Local** (default): RapidOCR, PP-OCR models on onnxruntime | this machine; nothing leaves it | printed text, typed prescriptions | per line |
| **Online**: Gemini `gemini-3.5-flash` on Vertex AI, in your Google Cloud project | Google Cloud; **the file is sent there** | handwriting, photos, messy layouts | none; unsure words marked `[?]` |

Vertex auth uses your gcloud login (`gcloud auth login`), `VERTEX_ACCESS_TOKEN`, or on Cloud Run the
service account's token. Rate limits for public hosting: `CLINITRACE_VERTEX_LIMIT_PER_IP_HOUR`,
`CLINITRACE_VERTEX_LIMIT_PER_DAY`, `CLINITRACE_VERTEX_MAX_PAGES` (on by default when `CLINITRACE_PUBLIC_DEMO=1`). Project, region
and model can be changed with `CLINITRACE_VERTEX_PROJECT`, `CLINITRACE_VERTEX_LOCATION`, `CLINITRACE_VERTEX_MODEL`.

Safety around OCR:
- The transcript is saved next to the original (`*.source.json`), so rebuilds never re-run OCR or call the network.
- Every evidence row keeps the lowest OCR confidence of the lines it covers. A summary claim that
  cites a line below 0.85 (`CLINITRACE_OCR_MIN_CONF`), or a line Gemini marked `[?]`, is **held for review**.
- A clinician can open the original next to the transcript, correct it and save. The corrected text is
  marked as reviewed, the patient is rebuilt, and the original OCR output is kept in the sidecar.
- Only spacing is auto-corrected (`Tab.Telma 40 mgOD` → `Tab. Telma 40 mg OD`); the raw line is kept.

Try it with `data/sample_uploads/` (synthetic files; see its README). In our test, local OCR read a
handwriting-style "Glycomet" as "Glycome+" **with confidence 1.00**, while Vertex read it correctly.
Confidence scores do not catch every misread; that is why the original is always shown next to the text.

## Data

`clinitrace/synth/generator.py` creates synthetic patients **with ground truth by construction**:
every clinical sentence is rendered from a structured event, so gold facts and the expected final
state (current meds, problems, allergies, pending tests, missing info, planted traps) are exact.
Notes follow Indian OPD style (K/C/O, Adv:, NKDA, Tab. Glycomet 500 mg 1-0-1). Five archetypes:
diabetes + hypertension, CAD after NSTEMI (with a FHIR allergy record from another hospital),
hypothyroidism + knee OA, asthma with a new drug allergy, CKD with hyperkalemia.
Planted traps include: a penicillin-class antibiotic prescribed despite a recorded penicillin
allergy, tests ordered and never resulted, missing allergy/smoking status, a drug without a dose,
potassium 5.8+ while on an ARB, NKDA contradicted by a later allergy, stopped drugs and completed courses.

| set | seed | patients | noise | use |
|---|---|---|---|---|
| `data/patients` | 7 | 5 | none | demo + development |
| `data/dev_noisy` | 101 | 30 | 25 % of lines | tuning (errors were looked at) |
| `data/test` | 202 | 30 | 30 % of lines | **reported results; never inspected during development** |

Noise = drug-name typos, `500mg`, `b.d.`, lower-cased lines, dropped full stops.

## Results

See `out/eval/report.md` (regenerate any time). Headline numbers are summarised in
[RESULTS.md](RESULTS.md).

## Layout

```
clinitrace/
  ingest/      loaders (notes, CSV, FHIR incl. Synthea resources), sentence/section segmentation,
               ocr.py (RapidOCR / Vertex AI), upload.py (new patients, added records, transcript review)
  gcp.py       Vertex AI REST client (gcloud token)
  nlp/         lexicon matcher (+ one-typo fuzzy drug matching), ConText-style assertions
  extract/     rules.py (deterministic), llm.py (optional, verified like any other fact)
  verify/      facts.py (pre-store), claims.py (5 checks), nli.py (ONNX DeBERTa-v3 NLI)
  store/       state.py (drug state, problems, pending tests, timeline), db.py (SQLite)
  alerts/      rules.yaml + engine.py
  compose/     template.py (offline), llm.py (Gemini, strict JSON, must cite fact IDs)
  qa.py        router + retrieval + cited answers + abstention
  audit.py     hash-chained audit log, demo role-based access
  api.py       FastAPI (also serves the built UI)
  eval/        metrics, gold grader, error injection, report
  synth/       synthetic patient generator
frontend/      Next.js + Tailwind clinician UI (static export served by the API)
tests/         regression tests
```

## Assumptions

- Inputs are typed text (TXT/DOCX/text PDF), photos/scans (via OCR), lab CSVs and FHIR bundles.
- Online OCR (Vertex AI) is used with synthetic or de-identified records only.
- One folder per patient; matching records to the right patient is assumed done upstream.
- Each note has a date line. Facts take the note date (date documented, not necessarily date of onset).
- A test is pending until a result for it appears with a later date.
- A drug is current if its latest mention is not a stop and any fixed course has not ended by the latest record.
- Hosted LLMs are used with synthetic data only.

## Limitations

- Synthetic data from our own generator: scores are an upper bound for real notes, even on the unseen test set.
- Rule extraction covers a curated lexicon (~35 drugs with Indian brands, ~25 problems, ~16 labs).
  Anything outside it is missed unless the optional LLM extraction pass is on.
- The gold grader shares the lexicon with the extractor, so a lexicon gap can hide in both.
- The NLI model is small and English-only. It is one of five checks, and its false holds are measured.
- No clinical validation and no timed user study yet. We do not claim time savings.
- Demo authentication only (fixed users, request header).
- OCR was tested on synthetic documents rendered from text (incl. a handwriting-style font), not on real
  scans or real doctors' handwriting. Expect more errors on real documents, especially with local OCR.
- The evaluation numbers in RESULTS.md cover typed text input; OCR accuracy is not part of them yet.

## Credits

Synthea-style FHIR resource shapes (HL7 FHIR); ConText algorithm (Harkema et al., 2009);
NLI model `cross-encoder/nli-deberta-v3-xsmall` (Apache-2.0) via the ONNX export `Xenova/nli-deberta-v3-xsmall`;
FastAPI, Pydantic, ONNX Runtime, Hugging Face tokenizers, Next.js, Tailwind CSS.
Faithfulness checking via entailment follows Maynez et al. (ACL 2020).
