"""Async/sync bridge: background asyncio loop for MCP SDK (which is async-first)."""
from __future__ import annotations

import asyncio
import logging
import threading
from concurrent.futures import Future
from typing import Coroutine

logger = logging.getLogger(__name__)


class AsyncLoopManager:
    def __init__(self) -> None:
        self._loop: asyncio.AbstractEventLoop = asyncio.new_event_loop()
        self._thread: threading.Thread = threading.Thread(
            target=self._run_loop, name="mcp-async-loop", daemon=True,
        )
        self._started: threading.Event = threading.Event()

    def start(self) -> None:
        self._thread.start()
        self._started.wait()
        logger.info("MCP async loop started")

    def stop(self) -> None:
        self._loop.call_soon_threadsafe(self._loop.stop)
        self._thread.join(timeout=5.0)
        logger.info("MCP async loop stopped")

    def submit(self, coro: Coroutine) -> Future:
        return asyncio.run_coroutine_threadsafe(coro, self._loop)

    def call(self, coro: Coroutine, timeout: float = 10.0):
        future = self.submit(coro)
        try:
            return future.result(timeout=timeout)
        except TimeoutError:
            future.cancel()
            raise

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._started.set()
        self._loop.run_forever()
