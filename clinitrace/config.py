"""Central settings. Everything can be overridden with environment variables."""

from __future__ import annotations

import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
PKG = Path(__file__).resolve().parent
DATA_DIR = Path(os.environ.get("CLINITRACE_DATA_DIR", ROOT / "data" / "patients"))
DB_PATH = Path(os.environ.get("CLINITRACE_DB", ROOT / "out" / "clinitrace.sqlite"))
AUDIT_PATH = Path(os.environ.get("CLINITRACE_AUDIT", ROOT / "out" / "audit.jsonl"))
CACHE_DIR = Path(os.environ.get("CLINITRACE_CACHE", ROOT / "out" / "llm_cache"))
NLI_MODEL_DIR = Path(os.environ.get("CLINITRACE_NLI_DIR", ROOT / "models" / "nli-deberta-v3-xsmall"))

# LLM: "gemini" (Gemini API key), "vertex" (Gemini on Vertex AI, see VERTEX_* below) or "none"
# (fully deterministic/offline). Hosted LLMs are used with synthetic data only.
LLM_PROVIDER = os.environ.get("CLINITRACE_LLM", "gemini" if os.environ.get("GEMINI_API_KEY") else "none")
GEMINI_MODEL = os.environ.get("CLINITRACE_GEMINI_MODEL", "gemini-2.5-flash")
# tried in order when the primary model is overloaded (HTTP 429/503)
GEMINI_FALLBACKS = [m for m in os.environ.get("CLINITRACE_GEMINI_FALLBACKS", "gemini-2.5-flash-lite,gemini-flash-latest").split(",") if m]
LLM_TIMEOUT_S = float(os.environ.get("CLINITRACE_LLM_TIMEOUT", "90"))
LLM_TEMPERATURE = float(os.environ.get("CLINITRACE_LLM_TEMPERATURE", "0"))

# NLI thresholds (verifier check 3)
NLI_ENTAIL_MIN = float(os.environ.get("CLINITRACE_NLI_ENTAIL_MIN", "0.5"))
NLI_CONTRA_MAX = float(os.environ.get("CLINITRACE_NLI_CONTRA_MAX", "0.5"))

# Uploads: new patients, and extra records for existing ones, live here (kept apart from the synthetic sets).
UPLOAD_DIR = Path(os.environ.get("CLINITRACE_UPLOAD_DIR", ROOT / "data" / "uploads"))
UPLOAD_MAX_MB = float(os.environ.get("CLINITRACE_UPLOAD_MAX_MB", "25"))
# Public demo (hosted for judges): warns that uploads are visible to every visitor, offers sample
# documents and caps how much can be uploaded. 0 = no cap.
PUBLIC_DEMO = os.environ.get("CLINITRACE_PUBLIC_DEMO", "") not in ("", "0", "false")
UPLOAD_MAX_PATIENTS = int(os.environ.get("CLINITRACE_UPLOAD_MAX_PATIENTS", "40" if PUBLIC_DEMO else "0"))
UPLOAD_MAX_FILES = int(os.environ.get("CLINITRACE_UPLOAD_MAX_FILES", "12" if PUBLIC_DEMO else "0"))
SAMPLE_DIR = ROOT / "data" / "sample_uploads"

# OCR for photos and scanned PDFs. "local" = RapidOCR on this machine (nothing leaves it);
# "vertex" = Gemini on Vertex AI in the GCP project below (the file is sent to Google Cloud).
OCR_DEFAULT_ENGINE = os.environ.get("CLINITRACE_OCR_ENGINE", "local")
OCR_MIN_CONF = float(os.environ.get("CLINITRACE_OCR_MIN_CONF", "0.85"))  # below this, claims citing the line are held
OCR_MAX_PAGES = int(os.environ.get("CLINITRACE_OCR_MAX_PAGES", "15"))
OCR_PDF_DPI = int(os.environ.get("CLINITRACE_OCR_PDF_DPI", "200"))

# Vertex AI (auth: VERTEX_ACCESS_TOKEN, else `gcloud auth print-access-token`)
VERTEX_PROJECT = os.environ.get("CLINITRACE_VERTEX_PROJECT", "aaroca-staging")
VERTEX_LOCATION = os.environ.get("CLINITRACE_VERTEX_LOCATION", "global")
VERTEX_MODEL = os.environ.get("CLINITRACE_VERTEX_MODEL", "gemini-3.5-flash")
VERTEX_FALLBACKS = [m for m in os.environ.get("CLINITRACE_VERTEX_FALLBACKS", "gemini-3-flash-preview").split(",") if m]
VERTEX_TIMEOUT_S = float(os.environ.get("CLINITRACE_VERTEX_TIMEOUT", "180"))
# Online-OCR rate limits (files sent to Vertex AI). On by default in the public demo; 0 = no limit.
VERTEX_LIMIT_PER_IP_HOUR = int(os.environ.get("CLINITRACE_VERTEX_LIMIT_PER_IP_HOUR", "5" if PUBLIC_DEMO else "0"))
VERTEX_LIMIT_PER_DAY = int(os.environ.get("CLINITRACE_VERTEX_LIMIT_PER_DAY", "60" if PUBLIC_DEMO else "0"))
VERTEX_MAX_PAGES = int(os.environ.get("CLINITRACE_VERTEX_MAX_PAGES", "4" if PUBLIC_DEMO else "0"))
# LLM via Vertex AI (CLINITRACE_LLM=vertex); defaults to the OCR model (Gemini 2.5 is not served there any more).
VERTEX_LLM_MODEL = os.environ.get("CLINITRACE_VERTEX_LLM_MODEL", VERTEX_MODEL)
VERTEX_LLM_FALLBACKS = [m for m in os.environ.get("CLINITRACE_VERTEX_LLM_FALLBACKS", ",".join(VERTEX_FALLBACKS)).split(",") if m]
# LLM calls (new summaries and free-text Q&A answers) per visitor per hour / per day. 0 = no limit.
LLM_LIMIT_PER_IP_HOUR = int(os.environ.get("CLINITRACE_LLM_LIMIT_PER_IP_HOUR", "20" if PUBLIC_DEMO else "0"))
LLM_LIMIT_PER_DAY = int(os.environ.get("CLINITRACE_LLM_LIMIT_PER_DAY", "300" if PUBLIC_DEMO else "0"))
