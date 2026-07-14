"""McpConnectionPool: orchestrates multiple MCP server connections."""
from __future__ import annotations

import logging
from typing import Any, Callable, Dict, List, Optional

from brain.mcp.async_loop import AsyncLoopManager
from brain.mcp.client import ServerConnection
from brain.mcp.config import McpServerConfig, McpServersConfig, load_mcp_config
from brain.mcp.health import HealthMonitor
from brain.mcp.ports import McpClientPort, ServerHealth, ToolCallResult, ToolInfo
from brain.mcp.tool_registry import ToolRegistry

logger = logging.getLogger(__name__)


class McpConnectionPool(McpClientPort):
    def __init__(
        self,
        config: Optional[McpServersConfig] = None,
        config_path: Optional[str] = None,
    ) -> None:
        if config is None:
            config = load_mcp_config(config_path)

        self._loop = AsyncLoopManager()
        self._health = HealthMonitor(reconnect_interval_s=30.0, max_backoff_s=300.0)
        self._registry = ToolRegistry()
        self._connections: Dict[str, ServerConnection] = {}
        self._local_tools: Dict[str, Callable] = {}

        for cfg in config.servers:
            self._connections[cfg.name] = ServerConnection(cfg, self._loop)

        self._started = False
        logger.info("McpConnectionPool initialized with %d server(s)", len(config.servers))

    def start(self) -> None:
        self._loop.start()
        connected_count = 0
        for conn in self._connections.values():
            try:
                conn.connect()
                tools = conn.list_tools()
                self._registry.register(tools)
                self._health.mark_healthy(conn.name)
                connected_count += 1
                logger.info("Server '%s' connected with %d tools", conn.name, len(tools))
            except Exception as exc:
                self._health.mark_degraded(conn.name, str(exc))
                logger.warning("Failed to connect to server '%s': %s", conn.name, exc)

        self._started = True
        logger.info(
            "McpConnectionPool started: %d/%d servers, %d tools",
            connected_count, len(self._connections), self._registry.tool_count,
        )

    def stop(self) -> None:
        for conn in self._connections.values():
            try:
                conn.disconnect()
            except Exception:
                pass
        self._loop.stop()
        self._started = False

    def _try_reconnect_degraded(self) -> None:
        for server_name in self._health.get_degraded_servers():
            if not self._health.should_attempt_reconnect(server_name):
                continue
            self._health.record_reconnect_attempt(server_name)
            conn = self._connections.get(server_name)
            if conn is None:
                continue
            try:
                conn.connect()
                tools = conn.list_tools()
                self._registry.register(tools)
                self._health.mark_healthy(server_name)
                logger.info("Server '%s' reconnected with %d tools", server_name, len(tools))
            except Exception as exc:
                self._health.mark_degraded(server_name, str(exc))

    def list_all_tools(self) -> List[ToolInfo]:
        self._try_reconnect_degraded()
        return self._registry.list_all()

    def call_tool(self, tool_name: str, arguments: Dict[str, Any], timeout: Optional[float] = None) -> ToolCallResult:
        local_fn = self._local_tools.get(tool_name)
        if local_fn is not None:
            try:
                return ToolCallResult(content=str(local_fn(**arguments)), is_error=False)
            except Exception as exc:
                return ToolCallResult(content=f"Local tool error: {exc}", is_error=True)

        server_name = self._registry.get_server_for_tool(tool_name)
        if server_name is None:
            return ToolCallResult(content=f"Tool '{tool_name}' not found", is_error=True)

        conn = self._connections.get(server_name)
        if conn is None or not conn.connected:
            return ToolCallResult(content=f"Server '{server_name}' not connected", is_error=True)

        try:
            result = conn.call_tool(tool_name, arguments, timeout=timeout)
            self._health.mark_healthy(server_name)
            return result
        except Exception as exc:
            self._health.mark_degraded(server_name, str(exc))
            return ToolCallResult(content=f"Tool call failed: {exc}", is_error=True)

    def get_health(self) -> List[ServerHealth]:
        return [
            self._health.get_status(
                server_name=conn.name, url=conn.url, connected=conn.connected,
                tool_count=len(self._registry.get_server_tools(conn.name)),
            )
            for conn in self._connections.values()
        ]

    def is_available(self, tool_name: str) -> bool:
        server_name = self._registry.get_server_for_tool(tool_name)
        if server_name is None:
            return False
        conn = self._connections.get(server_name)
        return conn is not None and conn.connected and not self._health.is_degraded(server_name)

    def any_server_connected(self) -> bool:
        return any(conn.connected for conn in self._connections.values())

    def register_local_tool(self, tool_name: str, fn: Callable) -> None:
        self._local_tools[tool_name] = fn
        logger.info("Registered local tool '%s'", tool_name)
