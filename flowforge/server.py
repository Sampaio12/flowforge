"""Read-only dashboard for run history (standard-library HTTP server)."""
from __future__ import annotations

import html
import json
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from .store import RunStore

_PAGE = """<!doctype html><html lang="en"><head><meta charset="utf-8">
<title>FlowForge runs</title><style>
body{font-family:system-ui,sans-serif;margin:2rem;background:#0d1117;color:#e6edf3}
table{border-collapse:collapse}td,th{border:1px solid #30363d;padding:.4rem .8rem}
.ok{color:#3fb950}.bad{color:#f85149}</style></head><body>
<h1>FlowForge — recent runs</h1><table>
<tr><th>ID</th><th>Workflow</th><th>Status</th><th>When</th><th>Duration</th></tr>
{rows}</table></body></html>"""


def make_server(db_path: str, host: str = "127.0.0.1", port: int = 8765) -> ThreadingHTTPServer:
    store = RunStore(db_path)

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):  # keep the console quiet
            pass

        def _send(self, body: bytes, content_type: str) -> None:
            self.send_response(200)
            self.send_header("Content-Type", content_type)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def do_GET(self):  # noqa: N802 - http.server API
            if self.path == "/api/runs":
                payload = json.dumps(store.list_runs(50)).encode()
                self._send(payload, "application/json")
                return
            rows = ""
            for run in store.list_runs(50):
                cls = "ok" if run["status"] == "success" else "bad"
                when = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(run["started_at"]))
                rows += (f"<tr><td>{run['id']}</td><td>{html.escape(run['workflow'])}</td>"
                         f"<td class='{cls}'>{html.escape(run['status'])}</td><td>{when}</td>"
                         f"<td>{run['duration_seconds']:.2f}s</td></tr>")
            self._send(_PAGE.format(rows=rows).encode(), "text/html; charset=utf-8")

    return ThreadingHTTPServer((host, port), Handler)
