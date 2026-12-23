"""Sliding-window limits on paid cloud calls in the public demo: files sent to Vertex AI (online OCR) and LLM calls.

In memory: the demo runs as one instance, and a restart only resets the counters (the per-day cap is a
cost guard, not an exact quota).
"""

from __future__ import annotations

import threading
import time
from collections import deque

from clinitrace.config import LLM_LIMIT_PER_DAY, LLM_LIMIT_PER_IP_HOUR, VERTEX_LIMIT_PER_DAY, VERTEX_LIMIT_PER_IP_HOUR

_lock = threading.Lock()
_by_ip: dict[str, deque[float]] = {}
_all: deque[float] = deque()
_llm_ip: dict[str, deque[float]] = {}
_llm_all: deque[float] = deque()


def _trim(q: deque[float], window: float, now: float) -> None:
    while q and now - q[0] >= window:
        q.popleft()


def take_vertex(ip: str, n: int, now: float | None = None) -> str | None:
    """Reserve n online-OCR files for this visitor. Returns None if allowed, else a message for the user."""
    if n <= 0:
        return None
    now = time.time() if now is None else now
    with _lock:
        q = _by_ip.setdefault(ip, deque())
        _trim(q, 3600, now)
        _trim(_all, 86400, now)
        if VERTEX_LIMIT_PER_IP_HOUR and len(q) + n > VERTEX_LIMIT_PER_IP_HOUR:
            left = max(0, VERTEX_LIMIT_PER_IP_HOUR - len(q))
            wait = int((q[0] + 3600 - now) // 60) + 1 if q else 60
            return (f"Online OCR is limited to {VERTEX_LIMIT_PER_IP_HOUR} files per visitor per hour in this demo "
                    f"({left} left; more in about {wait} min). Choose local OCR, which has no limit.")
        if VERTEX_LIMIT_PER_DAY and len(_all) + n > VERTEX_LIMIT_PER_DAY:
            return ("The demo's daily allowance for online OCR is used up. Choose local OCR, which has no limit, "
                    "or try again tomorrow.")
        for _ in range(n):
            q.append(now)
            _all.append(now)
        return None


def _llm_room(ip: str, now: float) -> str | None:
    q = _llm_ip.setdefault(ip, deque())
    _trim(q, 3600, now)
    _trim(_llm_all, 86400, now)
    if LLM_LIMIT_PER_IP_HOUR and len(q) >= LLM_LIMIT_PER_IP_HOUR:
        wait = int((q[0] + 3600 - now) // 60) + 1
        return (f"LLM calls are limited to {LLM_LIMIT_PER_IP_HOUR} per visitor per hour in this demo "
                f"(more in about {wait} min). The template summary has no limit.")
    if LLM_LIMIT_PER_DAY and len(_llm_all) >= LLM_LIMIT_PER_DAY:
        return "The demo's daily allowance of LLM calls is used up. The template summary has no limit."
    return None


def llm_check(ip: str, now: float | None = None) -> str | None:
    """None if this visitor may make another LLM call now, else a message. Does not use up the allowance."""
    with _lock:
        return _llm_room(ip, time.time() if now is None else now)


def take_llm(ip: str, now: float | None = None) -> str | None:
    """Use up one LLM call for this visitor. Returns None if allowed, else a message for the user."""
    now = time.time() if now is None else now
    with _lock:
        msg = _llm_room(ip, now)
        if msg is None:
            _llm_ip[ip].append(now)
            _llm_all.append(now)
        return msg


def reset() -> None:
    with _lock:
        for d in (_by_ip, _llm_ip):
            d.clear()
        _all.clear()
        _llm_all.clear()
