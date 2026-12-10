"""Command-line interface: python -m flowforge <command> ..."""
from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

from . import __version__
from .engine import Engine
from .loader import dump_example, load_workflow
from .models import WorkflowError
from .scheduler import run_every
from .server import make_server
from .store import RunStore


def _parse_vars(pairs: list[str] | None) -> dict[str, str]:
    out: dict[str, str] = {}
    for pair in pairs or []:
        key, _, value = pair.partition("=")
        if not _:
            raise SystemExit(f"--var expects KEY=VALUE, got {pair!r}")
        out[key] = value
    return out


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="flowforge", description="Local workflow automation engine (DAG, retries, timeouts).")
    parser.add_argument("--version", action="version", version=f"flowforge {__version__}")
    parser.add_argument("--db", default="flowforge.db", help="run-history database (default: flowforge.db)")
    sub = parser.add_subparsers(dest="command", required=True)

    p_init = sub.add_parser("init", help="write an example workflow file")
    p_init.add_argument("file", nargs="?", default="workflow.json")

    p_validate = sub.add_parser("validate", help="validate a workflow file without running it")
    p_validate.add_argument("file")

    p_run = sub.add_parser("run", help="run a workflow and record it in the history")
    p_run.add_argument("file")
    p_run.add_argument("--var", action="append", dest="vars", help="override a variable, KEY=VALUE")
    p_run.add_argument("--base-dir", default=".")

    p_every = sub.add_parser("every", help="re-run a workflow every N seconds")
    p_every.add_argument("seconds", type=float)
    p_every.add_argument("file")
    p_every.add_argument("--max-runs", type=int, default=None)

    sub.add_parser("runs", help="list recent runs")

    p_show = sub.add_parser("show", help="show one recorded run in detail")
    p_show.add_argument("id", type=int)

    p_serve = sub.add_parser("serve", help="serve the read-only runs dashboard")
    p_serve.add_argument("--port", type=int, default=8765)

    args = parser.parse_args(argv)
    try:
        if args.command == "init":
            Path(args.file).write_text(json.dumps(dump_example(), indent=2) + "\n", encoding="utf-8")
            print(f"wrote example workflow to {args.file}")
            return 0
        if args.command == "validate":
            wf = load_workflow(args.file)
            order = ", ".join(t.id for t in wf.topological_order())
            print(f"OK: {wf.name} ({len(wf.tasks)} tasks) — order: {order}")
            return 0
        if args.command == "run":
            wf = load_workflow(args.file)
            result = Engine(wf, base_dir=args.base_dir, extra_variables=_parse_vars(args.vars)).run()
            store = RunStore(args.db)
            run_id = store.record(result, started_at=time.time())
            store.close()
            for r in result.tasks:
                mark = {"success": "✓", "failed": "✗", "skipped": "–"}[r.status]
                detail = r.output or r.error
                print(f"{mark} {r.task_id}: {r.status} ({r.attempts} attempt(s), {r.duration_seconds:.2f}s) {detail[:160]}")
            print(f"run #{run_id}: {result.status} in {result.duration_seconds:.2f}s")
            return 0 if result.status == "success" else 1
        if args.command == "every":
            runs = run_every(args.file, args.seconds, db_path=args.db, max_runs=args.max_runs)
            print(f"completed {runs} scheduled run(s)")
            return 0
        if args.command == "runs":
            store = RunStore(args.db)
            for run in store.list_runs():
                when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(run["started_at"]))
                print(f"#{run['id']} {when} {run['workflow']}: {run['status']} ({run['duration_seconds']:.2f}s)")
            store.close()
            return 0
        if args.command == "show":
            store = RunStore(args.db)
            run = store.get_run(args.id)
            store.close()
            if run is None:
                print(f"no run with id {args.id}", file=sys.stderr)
                return 1
            print(json.dumps(run, indent=2))
            return 0
        if args.command == "serve":
            server = make_server(args.db, port=args.port)
            print(f"dashboard at http://127.0.0.1:{args.port}/  (Ctrl+C to stop)")
            server.serve_forever()
            return 0
    except WorkflowError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0  # pragma: no cover
