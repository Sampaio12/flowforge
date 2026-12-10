import json
import sys
import threading
from http.server import HTTPServer, SimpleHTTPRequestHandler
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from flowforge.cli import main
from flowforge.engine import Engine
from flowforge.loader import dump_example, load_workflow
from flowforge.models import Task, Workflow, WorkflowError
from flowforge.scheduler import run_every
from flowforge.store import RunStore
from flowforge.templating import render


def wf(tasks, **kw):
    return Workflow.from_dict({"name": kw.get("name", "t"), "tasks": tasks,
                               "variables": kw.get("variables", {})})


# -- validation ---------------------------------------------------------

def test_cycle_is_rejected():
    with pytest.raises(WorkflowError, match="cycle"):
        wf([{"id": "a", "type": "echo", "depends_on": ["b"]}, {"id": "b", "type": "echo", "depends_on": ["a"]}])


def test_unknown_dependency_is_rejected():
    with pytest.raises(WorkflowError, match="unknown dependency"):
        wf([{"id": "a", "type": "echo", "depends_on": ["ghost"]}])


def test_duplicate_ids_rejected():
    with pytest.raises(WorkflowError, match="duplicate"):
        wf([{"id": "a", "type": "echo"}, {"id": "a", "type": "echo"}])


def test_unknown_task_type_rejected():
    with pytest.raises(WorkflowError, match="unknown type"):
        wf([{"id": "a", "type": "teleport"}])


def test_shell_requires_command():
    with pytest.raises(WorkflowError, match="command"):
        wf([{"id": "a", "type": "shell"}])


def test_unknown_field_rejected():
    with pytest.raises(WorkflowError, match="unknown fields"):
        wf([{"id": "a", "type": "echo", "bogus": 1}])


def test_topological_order_respects_dependencies():
    w = wf([{"id": "c", "type": "echo", "depends_on": ["b"]},
            {"id": "a", "type": "echo"},
            {"id": "b", "type": "echo", "depends_on": ["a"]}])
    assert [t.id for t in w.topological_order()] == ["a", "b", "c"]


# -- templating -----------------------------------------------------------

def test_render_variables_and_outputs():
    assert render("Hi {{ name }} / {{ tasks.a.output }}", {"name": "Ana"}, {"a": "42"}) == "Hi Ana / 42"


def test_render_unknown_variable_fails():
    with pytest.raises(WorkflowError, match="unknown template variable"):
        render("{{ nope }}", {}, {})


# -- engine ---------------------------------------------------------------

def test_echo_chain_and_output_templating(tmp_path):
    w = wf([{"id": "a", "type": "echo", "message": "hello {{ who }}"},
            {"id": "b", "type": "echo", "message": "got: {{ tasks.a.output }}", "depends_on": ["a"]}],
           variables={"who": "world"})
    result = Engine(w, base_dir=tmp_path).run()
    assert result.status == "success"
    assert result.result("b").output == "got: hello world"


def test_shell_task_runs_without_shell(tmp_path):
    w = wf([{"id": "py", "type": "shell", "command": [sys.executable, "-c", "print(6*7)"]}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.result("py").output == "42"


def test_shell_failure_marks_run_failed(tmp_path):
    w = wf([{"id": "py", "type": "shell", "command": [sys.executable, "-c", "raise SystemExit(3)"]}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.status == "failed" and result.result("py").status == "failed"


def test_dependents_of_failure_are_skipped(tmp_path):
    w = wf([{"id": "bad", "type": "fail", "message": "boom"},
            {"id": "child", "type": "echo", "message": "x", "depends_on": ["bad"]}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.result("child").status == "skipped"


def test_retries_eventually_succeed(tmp_path):
    counter = tmp_path / "n.txt"
    counter.write_text("0")
    code = ("import pathlib,sys; p=pathlib.Path('n.txt'); n=int(p.read_text())+1; "
            "p.write_text(str(n)); sys.exit(0 if n>=3 else 1)")
    w = wf([{"id": "flaky", "type": "shell", "command": [sys.executable, "-c", code],
             "retries": 3, "retry_delay": 0.01}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.result("flaky").status == "success"
    assert result.result("flaky").attempts == 3


def test_timeout_is_enforced(tmp_path):
    w = wf([{"id": "slow", "type": "shell",
             "command": [sys.executable, "-c", "import time; time.sleep(5)"], "timeout": 0.5}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.result("slow").status == "failed"


def test_allow_failure_keeps_run_successful(tmp_path):
    w = wf([{"id": "bad", "type": "fail", "message": "ok to fail", "allow_failure": True}])
    assert Engine(w, base_dir=tmp_path).run().status == "success"


def test_when_condition_skips_task(tmp_path):
    w = wf([{"id": "a", "type": "echo", "message": "x", "when": "MODE=prod"}], variables={"MODE": "dev"})
    result = Engine(w, base_dir=tmp_path).run()
    assert result.result("a").status == "skipped"


def test_write_and_assert_file_roundtrip(tmp_path):
    w = wf([{"id": "w", "type": "write_file", "path": "out/a.txt", "content": "data-{{ v }}"},
            {"id": "a", "type": "assert_file", "path": "out/a.txt", "contains": "data-1",
             "depends_on": ["w"]}], variables={"v": "1"})
    result = Engine(w, base_dir=tmp_path).run()
    assert result.status == "success"
    assert (tmp_path / "out/a.txt").read_text() == "data-1"


def test_copy_file(tmp_path):
    (tmp_path / "src.txt").write_text("payload")
    w = wf([{"id": "c", "type": "copy_file", "src": "src.txt", "dst": "deep/dst.txt"}])
    result = Engine(w, base_dir=tmp_path).run()
    assert result.status == "success"
    assert (tmp_path / "deep/dst.txt").read_text() == "payload"


def test_http_task_against_local_server(tmp_path):
    handler = type("H", (SimpleHTTPRequestHandler,), {"log_message": lambda *a: None})
    server = HTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    try:
        url = f"http://127.0.0.1:{server.server_port}/"
        w = wf([{"id": "h", "type": "http", "url": url, "expect_status": 200}])
        result = Engine(w, base_dir=tmp_path).run()
        assert result.result("h").status == "success"
    finally:
        server.shutdown()


def test_parallel_tasks_all_run(tmp_path):
    tasks = [{"id": f"t{i}", "type": "sleep", "seconds": 0.05} for i in range(4)]
    result = Engine(wf(tasks), base_dir=tmp_path).run()
    assert result.status == "success" and len(result.tasks) == 4


# -- store / loader / cli / scheduler ------------------------------------

def test_store_roundtrip(tmp_path):
    store = RunStore(tmp_path / "runs.db")
    result = Engine(wf([{"id": "a", "type": "echo", "message": "hi"}]), base_dir=tmp_path).run()
    run_id = store.record(result)
    assert store.get_run(run_id)["tasks"][0]["task_id"] == "a"
    assert store.list_runs()[0]["id"] == run_id
    store.close()


def test_loader_and_example(tmp_path):
    path = tmp_path / "wf.json"
    path.write_text(json.dumps(dump_example()))
    loaded = load_workflow(path)
    assert loaded.name == "hello-flowforge"
    result = Engine(loaded, base_dir=tmp_path).run()
    assert result.status == "success"
    assert (tmp_path / "out/greeting.txt").read_text() == "Hello, world!"


def test_loader_missing_file():
    with pytest.raises(WorkflowError, match="not found"):
        load_workflow("definitely-missing.json")


def test_cli_init_validate_run(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    assert main(["--db", str(tmp_path / "cli.db"), "init", "w.json"]) == 0
    assert main(["--db", str(tmp_path / "cli.db"), "validate", "w.json"]) == 0
    assert main(["--db", str(tmp_path / "cli.db"), "run", "w.json"]) == 0
    assert main(["--db", str(tmp_path / "cli.db"), "runs"]) == 0
    out = capsys.readouterr().out
    assert "hello-flowforge" in out and "run #1: success" in out


def test_scheduler_max_runs(tmp_path):
    path = tmp_path / "wf.json"
    path.write_text(json.dumps({"name": "sched", "tasks": [{"id": "a", "type": "echo", "message": "x"}]}))
    runs = run_every(path, 0.01, db_path=str(tmp_path / "s.db"), max_runs=2, base_dir=tmp_path)
    assert runs == 2
