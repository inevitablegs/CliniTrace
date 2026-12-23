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

- **OCR.** Online OCR (Vertex AI) is turned off. Uploads are read by RapidOCR running in this container,
  which is good on printed text and weak on handwriting.
- **LLM.** Summaries use the deterministic template. The optional Gemini path needs an API key and is off here.
- **Upload limits.** At most 40 new patients, 12 uploaded files per patient, and 25 MB per file.

Decision-support prototype only: a qualified clinician must review every output. Not clinically validated.
