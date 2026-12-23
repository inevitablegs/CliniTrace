"""Vertex AI access (Gemini on Google Cloud), shared by online OCR and the optional Vertex LLM provider.

Auth order: VERTEX_ACCESS_TOKEN env var; on Google Cloud (Cloud Run sets K_SERVICE) the metadata server's
service-account token; else `gcloud auth print-access-token` (the developer's gcloud login).
Tokens are cached until shortly before they expire.
"""

from __future__ import annotations

import os
import shutil
import subprocess
import threading
import time
from typing import Any, Optional

import httpx

from clinitrace.config import VERTEX_FALLBACKS, VERTEX_LOCATION, VERTEX_MODEL, VERTEX_PROJECT, VERTEX_TIMEOUT_S


class VertexError(RuntimeError):
    pass


_tok: dict[str, Any] = {"value": None, "at": 0.0}
_lock = threading.Lock()


def _gcloud() -> Optional[str]:
    return shutil.which("gcloud")


def _on_gcp() -> bool:
    return bool(os.environ.get("K_SERVICE"))


def configured() -> bool:
    """Cheap check (no network): a project is set and some way to get a token exists."""
    return bool(VERTEX_PROJECT) and bool(os.environ.get("VERTEX_ACCESS_TOKEN") or _on_gcp() or _gcloud())


def _metadata_token() -> tuple[str, float]:
    try:
        r = httpx.get("http://metadata.google.internal/computeMetadata/v1/instance/service-accounts/default/token",
                      headers={"Metadata-Flavor": "Google"}, timeout=10)
        r.raise_for_status()
        j = r.json()
        return j["access_token"], float(j.get("expires_in", 3600))
    except (httpx.HTTPError, KeyError, ValueError) as e:
        raise VertexError(f"Could not get a token from the Google Cloud metadata server: {e}") from e


def access_token(force: bool = False) -> str:
    if os.environ.get("VERTEX_ACCESS_TOKEN"):
        return os.environ["VERTEX_ACCESS_TOKEN"]
    with _lock:
        if not force and _tok["value"] and time.time() < _tok["at"]:
            return _tok["value"]
        if _on_gcp():
            tok, ttl = _metadata_token()
            _tok.update(value=tok, at=time.time() + max(60.0, ttl - 300))
            return tok
        g = _gcloud()
        if not g:
            raise VertexError("gcloud CLI not found; install it or set VERTEX_ACCESS_TOKEN")
        try:
            r = subprocess.run([g, "auth", "print-access-token"], capture_output=True, text=True, timeout=60)
        except subprocess.TimeoutExpired as e:
            raise VertexError("gcloud auth print-access-token timed out") from e
        tok = r.stdout.strip()
        if r.returncode != 0 or not tok:
            raise VertexError(f"Could not get a Google Cloud token (run `gcloud auth login`): {r.stderr.strip()[:200]}")
        _tok.update(value=tok, at=time.time() + 45 * 60)
        return tok


def _url(model: str) -> str:
    host = "aiplatform.googleapis.com" if VERTEX_LOCATION == "global" else f"{VERTEX_LOCATION}-aiplatform.googleapis.com"
    return (f"https://{host}/v1/projects/{VERTEX_PROJECT}/locations/{VERTEX_LOCATION}"
            f"/publishers/google/models/{model}:generateContent")


def generate(body: dict[str, Any], models: Optional[list[str]] = None, timeout: float = VERTEX_TIMEOUT_S) -> tuple[str, str]:
    """POST a generateContent body; returns (text, model). Falls back through models on 404/429/5xx."""
    models = models or [VERTEX_MODEL, *VERTEX_FALLBACKS]
    last = "no attempt"
    for i, model in enumerate(models):
        for attempt in range(2):
            try:
                r = httpx.post(_url(model), json=body, timeout=timeout,
                               headers={"Authorization": f"Bearer {access_token(force=attempt > 0)}"})
            except httpx.HTTPError as e:
                last = f"{model}: {type(e).__name__} {e}"
                continue
            if r.status_code == 401 and attempt == 0:
                last = f"{model}: HTTP 401"
                continue  # token expired: refresh once
            if r.status_code in (404, 429, 500, 503):
                last = f"{model}: HTTP {r.status_code} {r.text[:160]}"
                if r.status_code != 404 and attempt == 0:
                    time.sleep(2)
                    continue
                break
            if r.status_code >= 400:
                raise VertexError(f"Vertex AI {model} HTTP {r.status_code}: {r.text[:300]}")
            data = r.json()
            cands = data.get("candidates") or []
            if not cands:
                raise VertexError(f"Vertex AI returned no candidates: {str(data.get('promptFeedback', data))[:200]}")
            text = "".join(p.get("text", "") for p in cands[0].get("content", {}).get("parts", []) if not p.get("thought"))
            return text, data.get("modelVersion", model)
    raise VertexError(f"Vertex AI unavailable: {last}")
