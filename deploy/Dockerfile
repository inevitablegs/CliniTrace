# CliniTrace public demo image (FastAPI backend + prebuilt Next.js UI in one process).
# Build context: the folder made by `python deploy/stage.py` (an allowlist of CliniTrace files only).
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PORT=7860 \
    PYTHONPATH=/app \
    # Public demo: upload caps; rate-limited online OCR and LLM summaries/Q&A, both Gemini on Vertex AI
    # via the Cloud Run service account.
    CLINITRACE_LLM=vertex \
    CLINITRACE_PUBLIC_DEMO=1

RUN apt-get update \
 && apt-get install -y --no-install-recommends libglib2.0-0 libgomp1 \
 && rm -rf /var/lib/apt/lists/*

WORKDIR /app
COPY requirements-deploy.txt .
RUN pip install -r requirements-deploy.txt

COPY scripts/ scripts/
COPY models/ models/
# NLI verifier model (Apache-2.0, ~285 MB): downloaded unless already in the build context.
RUN python scripts/download_models.py

COPY clinitrace/ clinitrace/
COPY frontend/out/ frontend/out/
COPY data/ data/
COPY out/ out/
COPY README.md RESULTS.md ./

# Warm up local OCR (fetches its ~15 MB models into the image) and build the demo patients.
RUN python scripts/warmup.py \
 && python -m clinitrace.pipeline \
 && mkdir -p data/uploads \
 && useradd -m -u 1000 app \
 && chown -R app:app /app/out /app/data

USER app
EXPOSE 7860
CMD ["sh", "-c", "uvicorn clinitrace.api:app --host 0.0.0.0 --port ${PORT}"]
