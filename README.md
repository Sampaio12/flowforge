# FlowForge

**A local workflow automation engine in pure Python — DAG execution, retries with backoff, per-task timeouts, templating, SQLite run history and a read-only web dashboard. Zero dependencies: standard library only.**

Define a workflow as JSON (or TOML), run it with one command, and FlowForge executes the tasks as a directed acyclic graph: each task starts the moment its dependencies succeed, independent tasks run in parallel, flaky tasks retry, and every run is recorded so you can inspect it later from the CLI or a small dashboard.

## Why this exists

Cron runs *times*, Make runs *files*, and heavyweight orchestrators (Airflow, Prefect) need servers and databases. FlowForge fills the gap in between: a single, auditable Python package you can drop on any workstation or small server to automate backups, health checks, report generation, data chores and deployment housekeeping — with real dependency handling, but nothing to install.

## Features

- **DAG execution** — dependencies are validated (unknown deps, duplicates and cycles are rejected) and tasks run in parallel up to `max_workers`
- **8 task types** — `shell` (argument list only, **never** a shell string), `http`, `write_file`, `copy_file`, `assert_file`, `echo`, `sleep`, `fail`
- **Retries with exponential backoff** and a **timeout on every task**
- **Templating** — `{{ variable }}` and `{{ tasks.<id>.output }}` let tasks pass data to each other; unknown variables fail fast instead of expanding to empty strings
- **Conditional tasks** — `"when": "MODE=prod"` gates a task on a variable
- **`allow_failure`** for best-effort steps that must not fail the run
- **SQLite run history** — every run and task result is stored; browse it with `flowforge runs`, `flowforge show <id>`, or the dashboard
- **Interval scheduler** for local use, plus a clean CLI exit code (0/1/2) for cron and CI

## Quick start

```bash
git clone https://github.com/Sampaio12/flowforge
cd flowforge
python3 -m flowforge init workflow.json     # writes an example workflow
python3 -m flowforge validate workflow.json
python3 -m flowforge run workflow.json
python3 -m flowforge runs                   # history
python3 -m flowforge serve                 # dashboard at http://127.0.0.1:8765/
```

No installation step is required to run from the repository; `pip install .` also works and provides the `flowforge` command.

## A workflow in 30 seconds

```json
{
  "name": "hello-flowforge",
  "variables": {"name": "world"},
  "tasks": [
    {"id": "greet", "type": "echo", "message": "Hello, {{ name }}!"},
    {"id": "save", "type": "write_file", "path": "out/greeting.txt",
     "content": "{{ tasks.greet.output }}", "depends_on": ["greet"]}
  ]
}
```

More examples live in [`examples/`](examples/): a defensive backup check and a parallel site-health check.

## Task reference

| Type | Required fields | What it does |
|---|---|---|
| `shell` | `command` (list) | Runs a program without a shell; non-zero exit = failure |
| `http` | `url` | GET request; fails unless the status equals `expect_status` |
| `write_file` | `path`, `content` | Writes templated text, creating parent folders |
| `copy_file` | `src`, `dst` | Copies a file, creating parent folders |
| `assert_file` | `path` | Fails if the file is missing or lacks `contains` text |
| `echo` | `message` | Produces templated output for downstream tasks |
| `sleep` | `seconds` | Waits (bounded by the task timeout) |
| `fail` | `message` | Always fails — for testing retries and alerts |

Every task also accepts `depends_on`, `retries`, `retry_delay`, `timeout`, `when`, `env` (shell only) and `allow_failure`.

## Architecture

```
flowforge/
├── models.py      # Task/Workflow dataclasses + validation (cycles, deps, fields)
├── templating.py  # {{ var }} and {{ tasks.<id>.output }} rendering
├── engine.py      # parallel DAG executor, retries, timeouts, task runners
├── loader.py      # JSON / TOML workflow loading
├── store.py       # SQLite run history
├── scheduler.py   # interval re-runner
├── server.py      # read-only dashboard + /api/runs (stdlib http.server)
└── cli.py         # init / validate / run / every / runs / show / serve
```

See [`docs/architecture.md`](docs/architecture.md) for the execution model and design decisions.

## Testing

```bash
python3 -m pytest tests/ -q
```

The suite (26 tests) covers validation, templating, the DAG engine, retries, timeouts, conditions, the HTTP task against a real local server, the store, the scheduler and the CLI end-to-end.

## Safety notes

- Shell tasks take an **argument list** and run with `shell=False` — workflow files cannot inject shell operators.
- FlowForge runs whatever a workflow file says, with your permissions. Treat workflow files like code: only run ones you wrote or reviewed.
- The dashboard binds to `127.0.0.1` by default and is read-only.

## License

MIT — see [LICENSE](LICENSE). Author: Marcelo Sampaio.
