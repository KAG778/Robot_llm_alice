"""fake_robot_server.py — 模拟机器人 HTTP Server

模拟 ROS2 控制器的两个 API:
  POST /api/dispatch     接收 TaskDispatch JSON
  GET  /api/status/{id}  返回模拟执行进度

可独立运行:  python -m brain.integration.fake_robot_server --port 9090
也可在测试中通过 FakeRobotServer 类以后台线程启动。
"""
from __future__ import annotations

import json
import threading
from http.server import HTTPServer, BaseHTTPRequestHandler
from typing import Any, Dict, List, Optional


class _Handler(BaseHTTPRequestHandler):
    """处理 dispatch / status 请求"""

    server: "FakeRobotServer"  # type: ignore[assignment]

    # ── POST /api/dispatch ──────────────────────────────
    def do_POST(self):
        if self.path == "/api/dispatch":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length)) if length else {}

            # 记录收到的 dispatch
            self.server.received_dispatches.append(body)

            resp = json.dumps({"accepted": True})
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(resp.encode())
        else:
            self.send_error(404)

    # ── GET /api/status/{task_id} ───────────────────────
    def do_GET(self):
        if self.path.startswith("/api/status/"):
            task_id = self.path.split("/api/status/")[-1]
            count = self.server.poll_counters.get(task_id, 0)
            self.server.poll_counters[task_id] = count + 1

            # 模拟 3 次轮询后完成
            if count < 1:
                fb = {"task_id": task_id, "status": "running",
                      "progress": 0.3, "current_step": "S1"}
            elif count < 2:
                fb = {"task_id": task_id, "status": "running",
                      "progress": 0.7, "current_step": "S3"}
            else:
                fb = {"task_id": task_id, "status": "completed",
                      "progress": 1.0}

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(json.dumps(fb).encode())
        else:
            self.send_error(404)

    # 静默日志 (后台线程模式), 独立运行时打印
    def log_message(self, fmt, *args):
        if getattr(self.server, "_verbose", False):
            BaseHTTPRequestHandler.log_message(self, fmt, *args)


class FakeRobotServer(HTTPServer):
    """可在后台线程运行的模拟机器人 server"""

    def __init__(self, host: str = "0.0.0.0", port: int = 0,
                 verbose: bool = False):
        super().__init__((host, port), _Handler)
        self.received_dispatches: List[Dict[str, Any]] = []
        self.poll_counters: Dict[str, int] = {}
        self._thread: Optional[threading.Thread] = None
        self._verbose = verbose

    @property
    def url(self) -> str:
        host, port = self.server_address
        # 0.0.0.0 对外显示为 127.0.0.1
        display_host = "127.0.0.1" if host == "0.0.0.0" else host
        return f"http://{display_host}:{port}"

    def start_background(self):
        """在后台线程启动 server"""
        self._thread = threading.Thread(target=self.serve_forever, daemon=True)
        self._thread.start()

    def stop(self):
        self.shutdown()
        if self._thread:
            self._thread.join(timeout=5)


if __name__ == "__main__":
    import argparse
    parser = argparse.ArgumentParser(description="模拟机器人 HTTP Server")
    parser.add_argument("--port", type=int, default=9090)
    parser.add_argument("--host", default="0.0.0.0")
    args = parser.parse_args()

    server = FakeRobotServer(host=args.host, port=args.port, verbose=True)
    import sys
    print(f"FakeRobotServer listening on {args.host}:{args.port}")
    print(f"  POST http://<host>:{args.port}/api/dispatch")
    print(f"  GET  http://<host>:{args.port}/api/status/{{task_id}}")
    print("Press Ctrl+C to stop")
    sys.stdout.flush()
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        server.shutdown()
