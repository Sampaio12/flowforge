"""Tiny ``{{ variable }}`` templating used across workflow fields.

Supported forms:
  ``{{ name }}``                -> workflow variable / environment value
  ``{{ tasks.<id>.output }}``   -> captured output of a finished task
Unknown variables raise ``WorkflowError`` instead of silently expanding
to an empty string, so typos fail fast and loudly.
"""
from __future__ import annotations

import re
from typing import Any

from .models import WorkflowError

_PATTERN = re.compile(r"\{\{\s*([A-Za-z0-9_.-]+)\s*\}\}")


def render(text: str, variables: dict[str, str], outputs: dict[str, str]) -> str:
    def replace(match: re.Match[str]) -> str:
        key = match.group(1)
        if key.startswith("tasks.") and key.endswith(".output"):
            task_id = key[len("tasks."):-len(".output")]
            if task_id not in outputs:
                raise WorkflowError(f"template references output of unknown/unfinished task {task_id!r}")
            return outputs[task_id]
        if key in variables:
            return variables[key]
        raise WorkflowError(f"unknown template variable: {key!r}")

    return _PATTERN.sub(replace, text)


def render_value(value: Any, variables: dict[str, str], outputs: dict[str, str]) -> Any:
    if isinstance(value, str):
        return render(value, variables, outputs)
    if isinstance(value, list):
        return [render_value(v, variables, outputs) for v in value]
    if isinstance(value, dict):
        return {k: render_value(v, variables, outputs) for k, v in value.items()}
    return value
