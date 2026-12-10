"""FlowForge execution engine.

Executes a workflow as a DAG: a task starts as soon as all of its
dependencies have succeeded, independent tasks run in parallel up to
``max_workers``, failures retry with exponential backoff, and every task
is bounded by its own timeout. Shell tasks run WITHOUT a shell (argument
list only), so workflow files can never smuggle shell operators in.
"""
from __future__ import annotations

import os
import shutil
import subprocess
import time
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from .models import RunResult, Task, TaskResult, Workflow, WorkflowError
from .templating import render, render_value


class Engine:
    def __init__(self, workflow: Workflow, base_dir: str | Path = ".",
                 extra_variables: dict[str, str] | None = None) -> None:
        self.workflow = workflow
        self.base_dir = Path(base_dir)
        self.variables: dict[str, str] = dict(os.environ)
        self.variables.update(workflow.variables)
        if extra_variables:
            self.variables.update(extra_variables)
        self.outputs: dict[str, str] = {}

    # -- public ---------------------------------------------------------
    def run(self) -> RunResult:
        started = time.monotonic()
        results: dict[str, TaskResult] = {}
        remaining = {t.id: t for t in self.workflow.tasks}
        with ThreadPoolExecutor(max_workers=max(1, self.workflow.max_workers)) as pool:
            futures = {}
            while remaining or futures:
                # submit every task whose dependencies are resolved
                for task in list(remaining.values()):
                    dep_states = [results[d].status if d in results else None for d in task.depends_on]
                    if any(s is None for s in dep_states):
                        continue
                    if any(s != "success" for s in dep_states):
                        results[task.id] = TaskResult(task.id, "skipped", error="dependency did not succeed")
                        del remaining[task.id]
                        continue
                    futures[pool.submit(self._run_task, task)] = task
                    del remaining[task.id]
                if futures:
                    done = [f for f in list(futures) if f.done()]
                    if not done:
                        time.sleep(0.02)
                        continue
                    for fut in done:
                        task = futures.pop(fut)
                        results[task.id] = fut.result()
                        if results[task.id].status == "success":
                            self.outputs[task.id] = results[task.id].output
                elif remaining:
                    raise WorkflowError("scheduler deadlock (should not happen after validation)")
        ordered = [results[t.id] for t in self.workflow.tasks]
        failed = any(r.status == "failed" and not self.workflow.task(r.task_id).allow_failure for r in ordered)
        return RunResult(self.workflow.name, "failed" if failed else "success",
                         ordered, time.monotonic() - started)

    # -- internals ------------------------------------------------------
    def _run_task(self, task: Task) -> TaskResult:
        if task.when:
            key, _, expected = task.when.partition("=")
            if self.variables.get(key.strip(), "") != expected.strip():
                return TaskResult(task.id, "skipped", error=f"condition not met: {task.when}")
        started = time.monotonic()
        attempts = 0
        last_error = ""
        delay = task.retry_delay
        while attempts <= task.retries:
            attempts += 1
            try:
                output = self._execute_once(task)
                return TaskResult(task.id, "success", attempts, output, "", time.monotonic() - started)
            except Exception as exc:  # noqa: BLE001 - recorded as task failure by design
                last_error = str(exc)
                if attempts <= task.retries:
                    time.sleep(delay)
                    delay *= 2
        return TaskResult(task.id, "failed", attempts, "", last_error, time.monotonic() - started)

    def _execute_once(self, task: Task) -> str:
        kind = task.type
        if kind == "echo":
            return render(task.message, self.variables, self.outputs)
        if kind == "sleep":
            time.sleep(min(task.seconds, task.timeout))
            return f"slept {task.seconds}s"
        if kind == "fail":
            raise WorkflowError(render(task.message or "task failed on purpose", self.variables, self.outputs))
        if kind == "shell":
            command = render_value(list(task.command or []), self.variables, self.outputs)
            env = dict(os.environ)
            env.update({k: render(v, self.variables, self.outputs) for k, v in task.env.items()})
            proc = subprocess.run(command, capture_output=True, text=True,
                                  timeout=task.timeout, cwd=self.base_dir, env=env, shell=False)
            out = (proc.stdout or "") + (proc.stderr or "")
            if proc.returncode != 0:
                raise WorkflowError(f"command exited {proc.returncode}: {out.strip()[:500]}")
            return out.strip()
        if kind == "http":
            url = render(task.url, self.variables, self.outputs)
            req = urllib.request.Request(url, headers={"User-Agent": "FlowForge/1.0"})
            try:
                with urllib.request.urlopen(req, timeout=task.timeout) as resp:  # noqa: S310 - user-owned workflow
                    status, body = resp.status, resp.read(4096).decode("utf-8", "replace")
            except urllib.error.HTTPError as exc:
                status, body = exc.code, exc.read(4096).decode("utf-8", "replace")
            if status != task.expect_status:
                raise WorkflowError(f"HTTP {status} from {url}, expected {task.expect_status}")
            return body.strip()[:1000]
        if kind == "write_file":
            target = self.base_dir / render(task.path, self.variables, self.outputs)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(render(task.content, self.variables, self.outputs), encoding="utf-8")
            return f"wrote {target}"
        if kind == "copy_file":
            src = self.base_dir / render(task.src, self.variables, self.outputs)
            dst = self.base_dir / render(task.dst, self.variables, self.outputs)
            if not src.is_file():
                raise WorkflowError(f"copy source does not exist: {src}")
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(src, dst)
            return f"copied {src} -> {dst}"
        if kind == "assert_file":
            target = self.base_dir / render(task.path, self.variables, self.outputs)
            if not target.is_file():
                raise WorkflowError(f"file does not exist: {target}")
            if task.contains:
                text = target.read_text(encoding="utf-8", errors="replace")
                needle = render(task.contains, self.variables, self.outputs)
                if needle not in text:
                    raise WorkflowError(f"{target} does not contain {needle!r}")
            return f"asserted {target}"
        raise WorkflowError(f"unhandled task type {kind!r}")  # pragma: no cover
