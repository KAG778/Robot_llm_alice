"""Health monitor for MCP server connections with exponential-backoff reconnect."""
from __future__ import annotations

import logging
import time
from typing import Dict, List, Optional

from brain.mcp.ports import ServerHealth

logger = logging.getLogger(__name__)


class HealthMonitor:
    def __init__(self, reconnect_interval_s: float = 30.0, max_backoff_s: float = 300.0) -> None:
        self._reconnect_interval = reconnect_interval_s
        self._max_backoff = max_backoff_s
        self._failure_counts: Dict[str, int] = {}
        self._last_attempts: Dict[str, float] = {}
        self._degraded: Dict[str, str] = {}

    def mark_degraded(self, server_name: str, error: str) -> None:
        count = self._failure_counts.get(server_name, 0) + 1
        self._failure_counts[server_name] = count
        self._degraded[server_name] = error
        logger.warning("MCP server '%s' degraded: %s (failure #%d)", server_name, error, count)

    def mark_healthy(self, server_name: str) -> None:
        self._failure_counts.pop(server_name, None)
        self._degraded.pop(server_name, None)
        self._last_attempts.pop(server_name, None)
        logger.info("MCP server '%s' healthy", server_name)

    def should_attempt_reconnect(self, server_name: str) -> bool:
        count = self._failure_counts.get(server_name, 0)
        if count == 0:
            return False
        if server_name not in self._last_attempts:
            return True
        backoff = min(self._reconnect_interval * (2 ** (count - 1)), self._max_backoff)
        return (time.time() - self._last_attempts[server_name]) >= backoff

    def record_reconnect_attempt(self, server_name: str) -> None:
        self._last_attempts[server_name] = time.time()

    def is_degraded(self, server_name: str) -> bool:
        return server_name in self._degraded

    def get_degraded_servers(self) -> List[str]:
        return list(self._degraded.keys())

    def get_failure_count(self, server_name: str) -> int:
        return self._failure_counts.get(server_name, 0)

    def get_status(self, server_name: str, url: str, connected: bool, tool_count: int) -> ServerHealth:
        return ServerHealth(
            name=server_name, url=url, connected=connected, tool_count=tool_count,
            degraded=self.is_degraded(server_name), last_error=self._degraded.get(server_name),
        )
