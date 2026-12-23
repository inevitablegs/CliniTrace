# Sample files for trying uploads

All synthetic (made-up patient "Kavita Joshi", 58/F). Rendered from text, so they are easier than real scans.

| file | what it tests |
|---|---|
| 01_lab_report_printed.png | printed lab table: HbA1c, FBS, creatinine, potassium 5.8 (high) |
| 02_prescription_photo.jpg | tilted, blurred phone photo of a typed prescription: sulfa allergy, Glycomet/Telma/Januvia, smoking status |
| 03_discharge_summary_scanned.pdf | image-only PDF (no text layer): Augmentin 5-day course, "No known history of CAD" (negation) |
| 04_prescription_handwritten.jpg | handwriting-style font: Telma dose reduced to 20 mg, Januvia stopped. Local OCR misreads "Glycomet" as "Glycome+"; Vertex AI reads it correctly |

Upload 01-03 together as a new patient, then add 04 to see changes (dose change, stopped drug) and alerts.
