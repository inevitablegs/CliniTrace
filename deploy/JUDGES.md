# CliniTrace: source-grounded patient summary copilot

TechFiesta 2027 · HC-02 · Team Hackathon-Club (305)

CliniTrace reads a patient's records (notes, lab tables, FHIR bundles, photos and scans) and writes a
summary in which every statement links to the exact source line. Each statement goes through 6 checks
before it is shown; any statement that fails is held for review, never shown as fact.

**All patients here are synthetic. Do not upload real patient records:** this is a shared public demo, and
whatever you upload can be seen by other visitors. Uploads are deleted when the server restarts.

## Try it (about 5 minutes)

1. **Open a demo patient.** Mahesh Reddy (P002) has a penicillin allergy *and* an Augmentin prescription.
   Look at the alert, then click any source chip (for example "OPD note · 11 Aug"). The original note
   opens with the cited sentence highlighted.
2. **Hover the ✓** next to a statement to see the checks it passed.
3. **Switch views:** 30-sec / 2-min / Full, and the *Handover* (SBAR) and *Timeline* tabs.
4. **Ask questions** in the *Ask* tab:
   - Mahesh Reddy (P002): "Is the patient allergic to anything?", "Why was isosorbide started?" (the start is
     documented; the reason is not, and the answer says so)
   - Sunita Reddy (P001): "Does the patient have TB?" (recorded as denied), "Does the patient have CAD?" (only
     her father has it)
   - Anyone: "What is the blood group?" (the answer should be *not documented*)
5. **Upload paper records.** Click *Add records* or *Add patient*. The upload page links four synthetic
   sample documents: download one and drop it in. The local OCR reads it, and the summary is rebuilt.
   *Review transcript* puts the OCR text beside the original image.
6. **Switch user** (top right) to the nurse or the QA admin to see role-based access, then open
   *Evaluation* for the measured results.

## What is measured

On 30 unseen synthetic patients (held-out TEST set):

- 0 of 615 shown statements were hallucinated.
- Fact extraction F1 was 1.00.
- 54 of 54 planted safety alerts were found.
- The verifier caught 99.76% of 2,482 injected errors.
- Q&A scored 87.3% under a strict scorer.

Method and limits are in `RESULTS.md`. Scores are an upper bound, because the test data comes from the
same generator family as the development data.

## Differences in this hosted demo (Google Cloud Run)

- **OCR.** Local OCR (RapidOCR in this container) is the default: good on printed text, weak on handwriting.
  Online OCR (Gemini on Vertex AI) is also on, for handwriting and phone photos (try
  `04_prescription_handwritten.jpg`). It is rate-limited: 5 files per visitor per hour, 4 pages per file,
  and a daily cap for the whole demo. Upload only synthetic documents, since online OCR sends the file to Google Cloud.
- **LLM.** The template summary is the default. Switch the Summary tab to **LLM** (signed in as the doctor) for a
  summary written by Gemini 3.5 Flash on Vertex AI; every sentence still goes through the same verifier, and
  sentences that fail a check are held for review. Free-text questions in **Ask** use it too. Limits: 20 LLM calls
  per visitor per hour and a daily cap; cached summaries do not count. Our evaluation figures for the LLM path
  were measured with Gemini 2.5 Flash, so treat the hosted LLM as a preview of that path.
- **Upload limits.** At most 40 new patients, 12 uploaded files per patient, and 25 MB per file.

Decision-support prototype only: a qualified clinician must review every output. Not clinically validated.
