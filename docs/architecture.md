# FlowForge architecture

## Execution model

1. **Load & validate** — `loader.py` parses JSON/TOML into `models.Workflow`. Validation rejects duplicate ids, unknown fields, unknown task types, missing required fields, unknown dependencies and dependency cycles (via Kahn's algorithm) before anything runs.
2. **Schedule** — `engine.Engine.run` keeps a pool of `max_workers` threads. A task becomes runnable when every dependency finished with `success`; if any dependency failed or was skipped, the task is marked `skipped`. Independent branches therefore run in parallel while ordering guarantees are preserved.
3. **Execute with guardrails** — each attempt is bounded by the task `timeout`; failures retry up to `retries` times with exponential backoff (`retry_delay * 2^n`). A task gated by `when: VAR=value` is skipped when the variable differs.
4. **Pass data** — a successful task's output is stored and can be referenced downstream as `{{ tasks.<id>.output }}`; workflow variables and environment values use `{{ name }}`. Rendering happens at execution time, so downstream tasks see real upstream output.
5. **Record** — the CLI writes the `RunResult` into SQLite (`store.py`): one row per run, with per-task status, attempts, output/error and durations as JSON.
6. **Inspect** — `flowforge runs` / `show` read the store from the terminal; `flowforge serve` exposes the same data as an HTML table and as JSON at `/api/runs`, bound to localhost and read-only.

## Design decisions

- **Standard library only.** No install friction, no supply-chain surface, runs anywhere Python 3.11+ runs.
- **Shell tasks are argument lists.** `subprocess.run(..., shell=False)` makes workflow files unable to smuggle `;`, `|` or `$(...)` into a command.
- **Fail-fast templating.** An unknown `{{ variable }}` raises instead of silently becoming an empty string — a typo in a backup path should be loud, not destructive.
- **Skipped is not failed.** A task whose dependency failed is `skipped`, which keeps reports honest about what actually ran.
- **`allow_failure` is explicit.** Best-effort tasks declare it; the run's final status stays `success` only for tasks that opted in.

## Limits (by design)

- Single-machine, in-process execution — no distributed workers, no persistent queues.
- The interval scheduler is a simple loop; production cadence belongs in cron/systemd timers calling `flowforge run`.
- HTTP tasks are plain GET health checks, not a general HTTP client.
