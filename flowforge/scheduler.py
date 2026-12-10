"""Minimal interval scheduler: re-run a workflow every N seconds.

Deliberately small — for cron-grade scheduling use cron/systemd timers
and call ``flowforge run``; this loop is for local development and
long-running workstations.
"""
from __future__ import annotations

import time
from pathlib import Path

from .engine import Engine
from .loader import load_workflow
from .store import RunStore


def run_every(workflow_path: str | Path, interval_seconds: float, *,
              db_path: str = "flowforge.db", max_runs: int | None = None,
              base_dir: str | Path = ".") -> int:
    """Run the workflow repeatedly; returns the number of runs performed."""
    if interval_seconds <= 0:
        raise ValueError("interval_seconds must be > 0")
    store = RunStore(db_path)
    runs = 0
    try:
        while max_runs is None or runs < max_runs:
            workflow = load_workflow(workflow_path)
            result = Engine(workflow, base_dir=base_dir).run()
            store.record(result)
            runs += 1
            if max_runs is not None and runs >= max_runs:
                break
            time.sleep(interval_seconds)
    finally:
        store.close()
    return runs
