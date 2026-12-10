"""Data models and validation for FlowForge workflows."""
from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any

TASK_TYPES = {"shell", "echo", "sleep", "http", "write_file", "copy_file", "assert_file", "fail"}
_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


class WorkflowError(ValueError):
    """Raised when a workflow definition is invalid."""


@dataclass
class Task:
    id: str
    type: str = "shell"
    command: list[str] | None = None
    message: str = ""
    seconds: float = 0.0
    url: str = ""
    expect_status: int = 200
    path: str = ""
    content: str = ""
    src: str = ""
    dst: str = ""
    contains: str = ""
    depends_on: list[str] = field(default_factory=list)
    retries: int = 0
    retry_delay: float = 0.5
    timeout: float = 30.0
    when: str = ""          # "VAR=value" gate; empty means always run
    env: dict[str, str] = field(default_factory=dict)
    allow_failure: bool = False

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Task":
        if not isinstance(data, dict):
            raise WorkflowError("each task must be an object")
        known = {f for f in cls.__dataclass_fields__}
        unknown = set(data) - known
        if unknown:
            raise WorkflowError(f"task {data.get('id')!r}: unknown fields {sorted(unknown)}")
        task = cls(**data)
        task.validate()
        return task

    def validate(self) -> None:
        if not self.id or not _ID_RE.match(self.id):
            raise WorkflowError(f"invalid task id: {self.id!r}")
        if self.type not in TASK_TYPES:
            raise WorkflowError(f"task {self.id}: unknown type {self.type!r} (allowed: {sorted(TASK_TYPES)})")
        if self.type == "shell" and not self.command:
            raise WorkflowError(f"task {self.id}: shell tasks require a non-empty 'command' list")
        if self.type == "http" and not self.url:
            raise WorkflowError(f"task {self.id}: http tasks require 'url'")
        if self.type == "write_file" and not self.path:
            raise WorkflowError(f"task {self.id}: write_file tasks require 'path'")
        if self.type == "copy_file" and not (self.src and self.dst):
            raise WorkflowError(f"task {self.id}: copy_file tasks require 'src' and 'dst'")
        if self.type == "assert_file" and not self.path:
            raise WorkflowError(f"task {self.id}: assert_file tasks require 'path'")
        if self.retries < 0 or self.timeout <= 0:
            raise WorkflowError(f"task {self.id}: retries must be >= 0 and timeout > 0")
        if self.when and "=" not in self.when:
            raise WorkflowError(f"task {self.id}: 'when' must look like VAR=value")


@dataclass
class Workflow:
    name: str
    tasks: list[Task]
    description: str = ""
    variables: dict[str, str] = field(default_factory=dict)
    max_workers: int = 4

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "Workflow":
        if not isinstance(data, dict):
            raise WorkflowError("workflow must be a JSON object")
        name = data.get("name", "")
        if not name or not isinstance(name, str):
            raise WorkflowError("workflow requires a non-empty 'name'")
        raw_tasks = data.get("tasks")
        if not isinstance(raw_tasks, list) or not raw_tasks:
            raise WorkflowError("workflow requires a non-empty 'tasks' list")
        wf = cls(name=name, tasks=[Task.from_dict(t) for t in raw_tasks],
                 description=str(data.get("description", "")),
                 variables={str(k): str(v) for k, v in data.get("variables", {}).items()},
                 max_workers=int(data.get("max_workers", 4)))
        wf.validate()
        return wf

    def validate(self) -> None:
        ids = [t.id for t in self.tasks]
        if len(ids) != len(set(ids)):
            raise WorkflowError("duplicate task ids are not allowed")
        known = set(ids)
        for t in self.tasks:
            for dep in t.depends_on:
                if dep not in known:
                    raise WorkflowError(f"task {t.id}: unknown dependency {dep!r}")
                if dep == t.id:
                    raise WorkflowError(f"task {t.id}: a task cannot depend on itself")
        self.topological_order()  # raises on cycles

    def topological_order(self) -> list[Task]:
        """Kahn's algorithm; deterministic (definition order breaks ties)."""
        order: list[Task] = []
        done: set[str] = set()
        pending = list(self.tasks)
        while pending:
            progressed = False
            for task in list(pending):
                if all(d in done for d in task.depends_on):
                    order.append(task)
                    done.add(task.id)
                    pending.remove(task)
                    progressed = True
            if not progressed:
                raise WorkflowError("dependency cycle detected among: " + ", ".join(t.id for t in pending))
        return order

    def task(self, task_id: str) -> Task:
        for t in self.tasks:
            if t.id == task_id:
                return t
        raise KeyError(task_id)


@dataclass
class TaskResult:
    task_id: str
    status: str  # success | failed | skipped
    attempts: int = 0
    output: str = ""
    error: str = ""
    duration_seconds: float = 0.0


@dataclass
class RunResult:
    workflow: str
    status: str  # success | failed
    tasks: list[TaskResult] = field(default_factory=list)
    duration_seconds: float = 0.0

    def result(self, task_id: str) -> TaskResult:
        for r in self.tasks:
            if r.task_id == task_id:
                return r
        raise KeyError(task_id)
