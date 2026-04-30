"""MCP Client port interface and data models."""
from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class ToolInfo:
    name: str
    description: str
    input_schema: Dict[str, Any]
    server_name: str


@dataclass(frozen=True)
class ToolCallResult:
    content: str
    is_error: bool = False
    raw: Optional[Dict[str, Any]] = None


@dataclass(frozen=True)
class ServerHealth:
    name: str
    url: str
    connected: bool
    tool_count: int = 0
    degraded: bool = False
    last_error: Optional[str] = None


class McpClientPort(ABC):
    @abstractmethod
    def list_all_tools(self) -> List[ToolInfo]:
        raise NotImplementedError

    @abstractmethod
    def call_tool(self, tool_name: str, arguments: Dict[str, Any], timeout: Optional[float] = None) -> ToolCallResult:
        raise NotImplementedError

    @abstractmethod
    def get_health(self) -> List[ServerHealth]:
        raise NotImplementedError

    @abstractmethod
    def is_available(self, tool_name: str) -> bool:
        raise NotImplementedError

    @abstractmethod
    def any_server_connected(self) -> bool:
        raise NotImplementedError
