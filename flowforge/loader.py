"""Load workflows from JSON (and TOML via the standard library)."""
from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Any

from .models import Workflow, WorkflowError


def load_workflow(path: str | Path) -> Workflow:
    p = Path(path)
    if not p.is_file():
        raise WorkflowError(f"workflow file not found: {p}")
    text = p.read_text(encoding="utf-8")
    data: Any
    if p.suffix == ".toml":
        data = tomllib.loads(text)
    else:
        try:
            data = json.loads(text)
        except json.JSONDecodeError as exc:
            raise WorkflowError(f"invalid JSON in {p}: {exc}") from exc
    return Workflow.from_dict(data)


def dump_example() -> dict:
    return {
        "name": "hello-flowforge",
        "description": "Minimal example: greet, wait, and save the greeting to a file.",
        "variables": {"name": "world"},
        "tasks": [
            {"id": "greet", "type": "echo", "message": "Hello, {{ name }}!"},
            {"id": "pause", "type": "sleep", "seconds": 0.1, "depends_on": ["greet"]},
            {"id": "save", "type": "write_file", "path": "out/greeting.txt",
             "content": "{{ tasks.greet.output }}", "depends_on": ["pause"]},
            {"id": "check", "type": "assert_file", "path": "out/greeting.txt",
             "contains": "Hello", "depends_on": ["save"]},
        ],
    }
