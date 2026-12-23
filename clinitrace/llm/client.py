"""Minimal LLM client with strict JSON output, schema validation, retries and a disk cache.

Providers: "gemini" (Gemini API, GEMINI_API_KEY) or "vertex" (Gemini on Vertex AI, auth as in clinitrace.gcp).
Hosted APIs are used with SYNTHETIC data only.
Set CLINITRACE_LLM=none for a fully offline, deterministic run.
"""

from __future__ import annotations

import hashlib
import json
import os
import time
from typing import Any, Optional

import httpx

from clinitrace.config import (CACHE_DIR, GEMINI_FALLBACKS, GEMINI_MODEL, LLM_PROVIDER, LLM_TEMPERATURE, LLM_TIMEOUT_S,
                               VERTEX_LLM_FALLBACKS, VERTEX_LLM_MODEL)


class LLMUnavailable(RuntimeError):
    pass


def available() -> bool:
    if LLM_PROVIDER == "vertex":
        from clinitrace import gcp

        return gcp.configured()
    return LLM_PROVIDER == "gemini" and bool(os.environ.get("GEMINI_API_KEY"))


def model_name() -> str:
    if not available():
        return "none"
    return f"vertex:{VERTEX_LLM_MODEL}" if LLM_PROVIDER == "vertex" else f"gemini:{GEMINI_MODEL}"


def _vertex_json(body: dict[str, Any], schema: dict[str, Any], retries: int) -> dict[str, Any]:
    from clinitrace import gcp

    last: Exception = RuntimeError("no attempt")
    for _ in range(max(1, retries)):
        try:  # gcp.generate already retries and falls back across models on 429/5xx
            text, model = gcp.generate(body, models=[VERTEX_LLM_MODEL, *VERTEX_LLM_FALLBACKS], timeout=LLM_TIMEOUT_S)
            out = json.loads(text)
            _validate(out, schema)
            out["_model"] = model
            return out
        except gcp.VertexError as e:
            raise LLMUnavailable(str(e)) from e
        except (ValueError, TypeError) as e:  # unparseable or off-schema output: ask again
            last = e
    raise LLMUnavailable(f"Vertex AI returned output that did not match the schema: {last}")


def _cache_path(key: str):
    CACHE_DIR.mkdir(parents=True, exist_ok=True)
    return CACHE_DIR / f"{key}.json"


def generate_json(system: str, prompt: str, schema: dict[str, Any], temperature: Optional[float] = None,
                  retries: int = 2, use_cache: bool = True) -> dict[str, Any]:
    """Returns parsed JSON that matches `schema` (Gemini responseSchema subset of OpenAPI)."""
    if not available():
        raise LLMUnavailable("No LLM configured (set GEMINI_API_KEY or CLINITRACE_LLM=gemini)")
    temp = LLM_TEMPERATURE if temperature is None else temperature
    body = {
        "systemInstruction": {"parts": [{"text": system}]},
        "contents": [{"role": "user", "parts": [{"text": prompt}]}],
        "generationConfig": {"temperature": temp, "responseMimeType": "application/json", "responseSchema": schema},
    }
    tag = f"vertex:{VERTEX_LLM_MODEL}" if LLM_PROVIDER == "vertex" else GEMINI_MODEL  # Gemini keys unchanged: cache stays valid
    key = hashlib.sha256(json.dumps([tag, body], sort_keys=True).encode()).hexdigest()[:32]
    cp = _cache_path(key)
    if use_cache and cp.exists():
        return json.loads(cp.read_text(encoding="utf-8"))
    if LLM_PROVIDER == "vertex":
        out = _vertex_json(body, schema, retries)
        cp.write_text(json.dumps(out, indent=1), encoding="utf-8")
        return out
    last_err: Exception = RuntimeError("no attempt")
    attempts = [(m, a) for m in [GEMINI_MODEL, *GEMINI_FALLBACKS] for a in range(1 if m != GEMINI_MODEL else retries)]
    for model, attempt in attempts:
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent"
        try:
            r = httpx.post(url, json=body, headers={"x-goog-api-key": os.environ["GEMINI_API_KEY"]}, timeout=LLM_TIMEOUT_S)
            if r.status_code in (429, 500, 503):
                raise RuntimeError(f"{model} HTTP {r.status_code}: {r.text[:160]}")
            r.raise_for_status()
            data = r.json()
            text = "".join(p.get("text", "") for p in data["candidates"][0]["content"]["parts"])
            out = json.loads(text)
            _validate(out, schema)
            out["_model"] = model
            cp.write_text(json.dumps(out, indent=1), encoding="utf-8")
            return out
        except Exception as e:  # noqa: BLE001 - retry/fallback on any transport/parse/schema error
            last_err = e
            time.sleep(1.0 * (attempt + 1))
    raise LLMUnavailable(f"LLM call failed ({len(attempts)} attempts): {last_err}")


def _validate(obj: Any, schema: dict[str, Any], path: str = "$") -> None:
    t = schema.get("type", "").upper()
    if t == "OBJECT":
        if not isinstance(obj, dict):
            raise ValueError(f"{path}: expected object")
        for req in schema.get("required", []):
            if req not in obj:
                raise ValueError(f"{path}: missing {req}")
        for k, sub in schema.get("properties", {}).items():
            if k in obj:
                _validate(obj[k], sub, f"{path}.{k}")
    elif t == "ARRAY":
        if not isinstance(obj, list):
            raise ValueError(f"{path}: expected array")
        for i, it in enumerate(obj):
            _validate(it, schema.get("items", {}), f"{path}[{i}]")
    elif t == "STRING":
        if not isinstance(obj, str):
            raise ValueError(f"{path}: expected string")
        if "enum" in schema and obj not in schema["enum"]:
            raise ValueError(f"{path}: {obj!r} not in enum")
