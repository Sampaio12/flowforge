"""SQLite run-history store (standard library only)."""
from __future__ import annotations

import json
import sqlite3
import time
from pathlib import Path

from .models import RunResult

_SCHEMA = """
CREATE TABLE IF NOT EXISTS runs (
    id INTEGER PRIMARY KEY AUTOINCREMENT,
    workflow TEXT NOT NULL,
    status TEXT NOT NULL,
    started_at REAL NOT NULL,
    duration_seconds REAL NOT NULL,
    tasks_json TEXT NOT NULL
);
"""


class RunStore:
    def __init__(self, path: str | Path = "flowforge.db") -> None:
        self.path = str(path)
        self._conn = sqlite3.connect(self.path)
        self._conn.execute(_SCHEMA)
        self._conn.commit()

    def record(self, result: RunResult, started_at: float | None = None) -> int:
        cur = self._conn.execute(
            "INSERT INTO runs (workflow, status, started_at, duration_seconds, tasks_json) VALUES (?,?,?,?,?)",
            (result.workflow, result.status, started_at if started_at is not None else time.time(),
             result.duration_seconds,
             json.dumps([{"task_id": t.task_id, "status": t.status, "attempts": t.attempts,
                          "output": t.output, "error": t.error,
                          "duration_seconds": t.duration_seconds} for t in result.tasks])),
        )
        self._conn.commit()
        return int(cur.lastrowid)

    def list_runs(self, limit: int = 20) -> list[dict]:
        rows = self._conn.execute(
            "SELECT id, workflow, status, started_at, duration_seconds FROM runs ORDER BY id DESC LIMIT ?",
            (limit,),
        ).fetchall()
        return [{"id": r[0], "workflow": r[1], "status": r[2], "started_at": r[3],
                 "duration_seconds": r[4]} for r in rows]

    def get_run(self, run_id: int) -> dict | None:
        row = self._conn.execute(
            "SELECT id, workflow, status, started_at, duration_seconds, tasks_json FROM runs WHERE id = ?",
            (run_id,),
        ).fetchone()
        if row is None:
            return None
        return {"id": row[0], "workflow": row[1], "status": row[2], "started_at": row[3],
                "duration_seconds": row[4], "tasks": json.loads(row[5])}

    def close(self) -> None:
        self._conn.close()
