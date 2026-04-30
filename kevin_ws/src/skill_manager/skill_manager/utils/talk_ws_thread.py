"""Talk WebSocket 线程 - 独立于任务队列，直接将文本发送给 TTS 服务"""

from __future__ import annotations

import asyncio
import json
import queue
import threading
from concurrent.futures import Future
from typing import Any, Optional


class TalkWebSocketThread:
    """
    Talk 专属 WebSocket 线程。

    职责：
        - 收到文本 → 通过 WebSocket 发给 TTS 服务
        - 收到空字符串 → 发送 stop 指令（唤醒词打断用）
        - 与任务执行队列完全隔离，fire-and-forget

    消息格式（发往 TTS）：
        {"type": "tts",  "text": "你好"}   ← 播报
        {"type": "stop", "text": ""}       ← 停止
    """

    def __init__(self, ws_url: str, logger: Optional[Any] = None):
        self._ws_url = ws_url
        self._logger = logger
        self._queue: queue.Queue = queue.Queue()
        self._thread = threading.Thread(
            target=self._run,
            daemon=True,
            name="talk-ws-thread"
        )

    def start(self) -> None:
        """启动后台线程"""
        self._thread.start()
        self._log(f"TalkWebSocketThread started, target: {self._ws_url}")

    def speak(self, text: str, timeout: float = 10.0) -> bool:
        """
        发送文本，阻塞直到 WebSocket 发送完成。

        Args:
            text: 要播报的文字；传入空字符串表示停止当前语音
            timeout: 等待超时秒数

        Returns:
            True = 发送成功，False = 发送失败或超时
        """
        future: Future = Future()
        self._queue.put((text, future))
        try:
            return future.result(timeout=timeout)
        except Exception as e:
            self._log(f"speak() timeout or error: {e}", "error")
            return False

    def speak_nowait(self, text: str) -> None:
        """
        非阻塞发送，调用方不等待结果。
        适合 /talk/direct 接口：HTTP 立即返回，WS 异步发送。
        """
        self._queue.put((text, None))

    # ──────────────── 内部实现 ────────────────

    def _run(self) -> None:
        """线程入口：创建专属 event loop 运行异步循环"""
        loop = asyncio.new_event_loop()
        asyncio.set_event_loop(loop)
        loop.run_until_complete(self._async_loop())

    async def _async_loop(self) -> None:
        """持续从队列取任务并发送"""
        loop = asyncio.get_event_loop()
        while True:
            try:
                text, future = await loop.run_in_executor(None, self._queue.get)
                await self._send(text, future)
            except Exception as e:
                self._log(f"Async loop error: {e}", "error")

    async def _send(self, text: str, future: Optional[Future]) -> None:
        """建立 WebSocket 连接并发送一条消息"""
        try:
            import websockets  # 延迟导入，避免启动时报错

            msg_type = "stop" if text == "" else "tts"
            payload = json.dumps({"type": msg_type, "text": text}, ensure_ascii=False)

            async with websockets.connect(self._ws_url, open_timeout=3.0) as ws:
                await ws.send(payload)
                self._log(f"[{msg_type}] {text[:60] if text else '(stop)'}")

            if future is not None:
                future.set_result(True)

        except Exception as e:
            self._log(f"WebSocket send failed: {e}", "error")
            if future is not None:
                future.set_exception(e)

    def _log(self, msg: str, level: str = "info") -> None:
        if self._logger:
            log = self._logger.get_child("talk_ws")
            getattr(log, level, log.info)(msg)
        else:
            print(f"[TalkWS] {msg}")
