"""Brain HTTP Server - 接收机器人推送的上行数据和执行反馈"""
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Callable, Optional

from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback, UpstreamReport

logger = logging.getLogger(__name__)


class BrainHttpHandler(BaseHTTPRequestHandler):
    """HTTP 请求处理器"""

    def do_POST(self):
        """处理 POST 请求"""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")

        try:
            data = json.loads(body)

            if self.path == "/brain/upstream":
                self._handle_upstream(data)
            elif self.path == "/brain/feedback":
                self._handle_feedback(data)
            else:
                self.send_error(404, f"Unknown path: {self.path}")
                return

            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')

        except Exception as e:
            logger.error(f"Error handling request: {e}", exc_info=True)
            self.send_error(500, str(e))

    def _handle_upstream(self, data: dict):
        """处理上行数据"""
        report = UpstreamReport(**data)
        if self.server.on_upstream:
            self.server.on_upstream(report)

    def _handle_feedback(self, data: dict):
        """处理执行反馈"""
        feedback = SkillDAGFeedback(**data)
        if self.server.on_feedback:
            self.server.on_feedback(feedback)

    def log_message(self, format, *args):
        """重写日志方法，使用 logger"""
        logger.info(f"{self.address_string()} - {format % args}")


class BrainHttpServer:
    """Brain HTTP Server - 接收端口1和端口3"""

    def __init__(self, host: str = "0.0.0.0", port: int = 8000):
        self.host = host
        self.port = port
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[Thread] = None
        self.on_upstream: Optional[Callable[[UpstreamReport], None]] = None
        self.on_feedback: Optional[Callable[[SkillDAGFeedback], None]] = None

    def start(self):
        """启动服务器 (在后台线程)"""
        if self.server is not None:
            logger.warning("Server already running")
            return

        self.server = ThreadingHTTPServer((self.host, self.port), BrainHttpHandler)
        self.server.on_upstream = self.on_upstream
        self.server.on_feedback = self.on_feedback

        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        logger.info(f"BrainHttpServer started on {self.host}:{self.port}")

    def stop(self):
        """停止服务器"""
        if self.server is None:
            return

        self.server.shutdown()
        self.server.server_close()
        if self.thread:
            self.thread.join(timeout=5)
        self.server = None
        self.thread = None
        logger.info("BrainHttpServer stopped")
