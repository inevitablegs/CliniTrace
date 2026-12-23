"""Hash-chained audit log + simple role-based access (demo users).

Every read of patient data and every AI output is logged. Each entry carries the hash of
the previous entry, so editing or deleting a past entry breaks the chain (verify_chain).
"""

from __future__ import annotations

import hashlib
import json
import threading
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from clinitrace.config import AUDIT_PATH

# Demo identities. A real deployment would use the hospital's SSO; these are for the prototype only.
USERS = {
    "dr.mehta": {"name": "Dr. S. Mehta", "role": "doctor"},
    "nurse.asha": {"name": "Asha (Staff Nurse)", "role": "nurse"},
    "qa.admin": {"name": "Quality Reviewer", "role": "admin"},
}
PERMISSIONS = {
    "doctor": {"patient:read", "summary:read", "summary:llm", "qa:ask", "eval:read", "records:write"},
    "nurse": {"patient:read", "summary:read", "qa:ask", "records:write"},
    "admin": {"patient:read", "summary:read", "eval:read", "audit:read", "rebuild"},
}

_lock = threading.Lock()
GENESIS = "0" * 64


def _hash(entry: dict[str, Any]) -> str:
    body = {k: v for k, v in entry.items() if k != "hash"}
    return hashlib.sha256(json.dumps(body, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _last(path: Path) -> tuple[int, str]:
    if not path.exists():
        return 0, GENESIS
    last = None
    with open(path, encoding="utf-8") as f:
        for line in f:
            if line.strip():
                last = line
    if not last:
        return 0, GENESIS
    e = json.loads(last)
    return e["seq"], e["hash"]


def log(user: str, action: str, patient_id: Optional[str] = None, detail: Optional[dict[str, Any]] = None,
        path: Path = AUDIT_PATH) -> dict[str, Any]:
    path.parent.mkdir(parents=True, exist_ok=True)
    with _lock:
        seq, prev = _last(path)
        entry = {"seq": seq + 1, "ts": datetime.now(timezone.utc).isoformat(timespec="seconds"), "user": user,
                 "role": USERS.get(user, {}).get("role", "unknown"), "action": action, "patient_id": patient_id,
                 "detail": detail or {}, "prev_hash": prev}
        entry["hash"] = _hash(entry)
        with open(path, "a", encoding="utf-8") as f:
            f.write(json.dumps(entry, ensure_ascii=False) + "\n")
    return entry


def read(patient_id: Optional[str] = None, limit: int = 200, path: Path = AUDIT_PATH) -> list[dict[str, Any]]:
    if not path.exists():
        return []
    with open(path, encoding="utf-8") as f:
        rows = [json.loads(l) for l in f if l.strip()]
    if patient_id:
        rows = [r for r in rows if r.get("patient_id") == patient_id]
    return rows[-limit:][::-1]


def verify_chain(path: Path = AUDIT_PATH) -> dict[str, Any]:
    if not path.exists():
        return {"valid": True, "entries": 0}
    prev = GENESIS
    n = 0
    with open(path, encoding="utf-8") as f:
        for line in f:
            if not line.strip():
                continue
            e = json.loads(line)
            n += 1
            if e["prev_hash"] != prev or _hash(e) != e["hash"]:
                return {"valid": False, "entries": n, "broken_at_seq": e.get("seq")}
            prev = e["hash"]
    return {"valid": True, "entries": n}


def allowed(user: str, perm: str) -> bool:
    role = USERS.get(user, {}).get("role")
    return bool(role) and perm in PERMISSIONS.get(role, set())
