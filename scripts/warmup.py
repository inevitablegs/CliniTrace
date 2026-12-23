"""Run local OCR once on a sample so its models are fetched at image build time, not on the first upload."""
from pathlib import Path

from clinitrace.ingest.ocr import run_ocr

sample = Path("data/sample_uploads/01_lab_report_printed.png")
res = run_ocr(sample, "local")
print(f"OCR warm-up: {len(res['lines'])} lines, mean confidence {res['mean_conf']:.2f}, {res['seconds']:.1f} s")
