"""SQLite fact store. One row per patient record (JSON), plus a summary/answer cache."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator, Optional

from clinitrace.config import DB_PATH

SCHEMA = """
CREATE TABLE IF NOT EXISTS records (
  patient_id TEXT PRIMARY KEY,
  built_at TEXT NOT NULL,
  record_json TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS facts (
  patient_id TEXT NOT NULL,
  fact_id TEXT NOT NULL,
  type TEXT NOT NULL,
  name TEXT NOT NULL,
  date TEXT,
  verified INTEGER NOT NULL,
  fact_json TEXT NOT NULL,
  PRIMARY KEY (patient_id, fact_id)
);
CREATE INDEX IF NOT EXISTS facts_by_type ON facts(patient_id, type, name);
CREATE TABLE IF NOT EXISTS outputs (
  patient_id TEXT NOT NULL,
  key TEXT NOT NULL,
  created_at TEXT NOT NULL,
  output_json TEXT NOT NULL,
  PRIMARY KEY (patient_id, key)
);
"""


@contextmanager
def connect(path: Optional[Path] = None) -> Iterator[sqlite3.Connection]:
    p = Path(path or DB_PATH)
    p.parent.mkdir(parents=True, exist_ok=True)
    con = sqlite3.connect(p)
    try:
        con.executescript(SCHEMA)
        yield con
        con.commit()
    finally:
        con.close()


def delete_record(pid: str, path: Optional[Path] = None) -> None:
    with connect(path) as con:
        for t in ("facts", "outputs", "records"):
            con.execute(f"DELETE FROM {t} WHERE patient_id=?", (pid,))


def save_record(rec: dict[str, Any], path: Optional[Path] = None) -> None:
    pid = rec["meta"]["patient_id"]
    now = datetime.now(timezone.utc).isoformat(timespec="seconds")
    with connect(path) as con:
        con.execute("DELETE FROM facts WHERE patient_id=?", (pid,))
        con.execute("DELETE FROM outputs WHERE patient_id=?", (pid,))
        con.execute("INSERT OR REPLACE INTO records VALUES (?,?,?)", (pid, now, json.dumps(rec)))
        con.executemany(
            "INSERT INTO facts VALUES (?,?,?,?,?,?,?)",
            [(pid, f["fact_id"], f["type"], f["name"], f.get("date"), int(f.get("verified", False)), json.dumps(f))
             for f in rec["facts"] + rec.get("rejected_facts", [])],
        )


def load_record(pid: str, path: Optional[Path] = None) -> Optional[dict[str, Any]]:
    with connect(path) as con:
        row = con.execute("SELECT record_json FROM records WHERE patient_id=?", (pid,)).fetchone()
    return json.loads(row[0]) if row else None


def list_patients(path: Optional[Path] = None) -> list[dict[str, Any]]:
    with connect(path) as con:
        rows = con.execute("SELECT record_json, built_at FROM records ORDER BY patient_id").fetchall()
    out = []
    for r, built in rows:
        rec = json.loads(r)
        out.append({**rec["meta"], "built_at": built, "n_documents": len(rec["documents"]), "n_facts": len(rec["facts"]),
                    "n_alerts": len(rec.get("alerts", [])), "as_of": rec["state"].get("as_of"),
                    "high_alerts": sum(1 for a in rec.get("alerts", []) if a["severity"] == "high"),
                    "n_uploaded": sum(1 for d in rec["documents"] if d.get("uploaded")),
                    "n_ocr": sum(1 for d in rec["documents"] if d.get("source_type") == "ocr")})
    return out


def save_output(pid: str, key: str, obj: Any, path: Optional[Path] = None) -> None:
    with connect(path) as con:
        con.execute("INSERT OR REPLACE INTO outputs VALUES (?,?,?,?)",
                    (pid, key, datetime.now(timezone.utc).isoformat(timespec="seconds"), json.dumps(obj)))


def load_output(pid: str, key: str, path: Optional[Path] = None) -> Optional[Any]:
    with connect(path) as con:
        row = con.execute("SELECT output_json FROM outputs WHERE patient_id=? AND key=?", (pid, key)).fetchone()
    return json.loads(row[0]) if row else None
