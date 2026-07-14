from __future__ import annotations

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Optional

from .event_log import InMemoryEventLog


class _Handler(BaseHTTPRequestHandler):
    server_version = "alice-observability/0.1"

    def do_OPTIONS(self):  # noqa: N802
        self.send_response(204)
        self._send_cors()
        self.end_headers()

    def do_GET(self):  # noqa: N802
        parsed = urllib.parse.urlparse(self.path)
        if parsed.path == "/health":
            self._json({"ok": True})
            return
        if parsed.path == "/events":
            qs = urllib.parse.parse_qs(parsed.query)
            since = int((qs.get("since") or ["0"])[0])
            limit = int((qs.get("limit") or ["500"])[0])
            events, next_since = self.server.event_log.get_since(since=since, limit=limit)  # type: ignore[attr-defined]
            self._json({"events": events, "next_since": next_since})
            return
        if parsed.path == "/events/stream":
            self._sse(parsed)
            return
        self._json({"error": "not_found"}, status=404)

    def _sse(self, parsed: urllib.parse.ParseResult) -> None:
        qs = urllib.parse.parse_qs(parsed.query)
        since = int((qs.get("since") or ["0"])[0])

        self.send_response(200)
        self._send_cors()
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.end_headers()

        while True:
            events, next_since = self.server.event_log.get_since(since=since, limit=500)  # type: ignore[attr-defined]
            try:
                for ev in events:
                    payload = json.dumps(ev, ensure_ascii=False)
                    self.wfile.write(f"data: {payload}\n\n".encode("utf-8"))
                self.wfile.flush()
            except BrokenPipeError:
                return

            since = next_since
            has_new = self.server.event_log.wait_for_new(since=since, timeout_s=15.0)  # type: ignore[attr-defined]
            if not has_new:
                try:
                    self.wfile.write(b": keep-alive\n\n")
                    self.wfile.flush()
                except BrokenPipeError:
                    return

    def _send_cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def _json(self, obj, status: int = 200) -> None:
        data = json.dumps(obj, ensure_ascii=False).encode("utf-8")
        self.send_response(status)
        self._send_cors()
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def log_message(self, fmt: str, *args) -> None:  # noqa: A003
        return


class ObservabilityHTTPServer(ThreadingHTTPServer):
    def __init__(self, host: str, port: int, *, event_log: InMemoryEventLog):
        super().__init__((host, int(port)), _Handler)
        self.event_log = event_log


def start_observability_server_in_thread(
    *,
    event_log: InMemoryEventLog,
    host: str = "127.0.0.1",
    port: int = 8000,
) -> threading.Thread:
    server = ObservabilityHTTPServer(host=host, port=port, event_log=event_log)

    t = threading.Thread(target=server.serve_forever, name="observability-http", daemon=True)
    t.start()
    return t

