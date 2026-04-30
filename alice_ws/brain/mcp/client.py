"""Persistent MCP server connection via streamable HTTP transport."""
from __future__ import annotations

import logging
from typing import Any, Dict, List, Optional

from mcp import ClientSession
from mcp.client.streamable_http import streamable_http_client

from brain.mcp.async_loop import AsyncLoopManager
from brain.mcp.config import McpServerConfig
from brain.mcp.ports import ToolCallResult, ToolInfo

logger = logging.getLogger(__name__)


class ServerConnection:
    def __init__(self, config: McpServerConfig, loop: AsyncLoopManager) -> None:
        self._config = config
        self._loop = loop
        self._connected: bool = False
        self._session: Optional[ClientSession] = None
        self._transport_cm: Any = None
        self._session_cm: Any = None

    def connect(self) -> None:
        async def _connect() -> None:
            self._transport_cm = streamable_http_client(self._config.url)
            read_stream, write_stream, _ = await self._transport_cm.__aenter__()
            self._session_cm = ClientSession(read_stream, write_stream)
            self._session = await self._session_cm.__aenter__()
            await self._session.initialize()
            self._connected = True
            logger.info("MCP server '%s' connected", self._config.name)

        try:
            self._loop.call(_connect(), timeout=self._config.timeout_s)
        except Exception:
            self._connected = False
            logger.exception("Failed to connect to MCP server '%s'", self._config.name)
            raise

    def disconnect(self) -> None:
        async def _disconnect() -> None:
            if self._session_cm is not None:
                try:
                    await self._session_cm.__aexit__(None, None, None)
                except Exception:
                    pass
                self._session_cm = None
            if self._transport_cm is not None:
                try:
                    await self._transport_cm.__aexit__(None, None, None)
                except Exception:
                    pass
                self._transport_cm = None
            self._session = None
            self._connected = False

        try:
            self._loop.call(_disconnect(), timeout=5.0)
        except Exception:
            logger.warning("Error disconnecting '%s'", self._config.name, exc_info=True)

    def list_tools(self) -> List[ToolInfo]:
        async def _list() -> List[ToolInfo]:
            result = await self._session.list_tools()
            return [
                ToolInfo(
                    name=tool.name,
                    description=tool.description,
                    input_schema=tool.inputSchema,
                    server_name=self._config.name,
                )
                for tool in result.tools
            ]

        try:
            return self._loop.call(_list(), timeout=self._config.timeout_s)
        except Exception:
            self._connected = False
            logger.exception("Failed to list tools from '%s'", self._config.name)
            raise

    def call_tool(self, tool_name: str, arguments: Dict[str, Any], timeout: Optional[float] = None) -> ToolCallResult:
        effective_timeout = timeout if timeout is not None else self._config.timeout_s

        async def _call() -> ToolCallResult:
            result = await self._session.call_tool(tool_name, arguments)
            text_parts = [block.text for block in (result.content or []) if hasattr(block, "text")]
            content = "\n".join(text_parts) if text_parts else str(result.content)
            raw = result.model_dump() if hasattr(result, "model_dump") else None
            return ToolCallResult(content=content, is_error=result.isError, raw=raw)

        try:
            return self._loop.call(_call(), timeout=effective_timeout)
        except Exception:
            self._connected = False
            logger.exception("Failed to call tool '%s' on '%s'", tool_name, self._config.name)
            raise

    @property
    def connected(self) -> bool:
        return self._connected

    @property
    def name(self) -> str:
        return self._config.name

    @property
    def url(self) -> str:
        return self._config.url
