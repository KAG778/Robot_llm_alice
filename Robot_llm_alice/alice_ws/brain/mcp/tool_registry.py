"""Flat tool-to-server registry for MCP tools."""
from __future__ import annotations

import logging
from typing import Dict, List, Optional

from brain.mcp.ports import ToolInfo

logger = logging.getLogger(__name__)


class ToolRegistry:
    def __init__(self) -> None:
        self._tools: Dict[str, ToolInfo] = {}
        self._server_tools: Dict[str, List[str]] = {}

    def register(self, tools: List[ToolInfo]) -> None:
        for tool in tools:
            if tool.name in self._tools and self._tools[tool.name].server_name != tool.server_name:
                logger.warning(
                    "Duplicate tool '%s' from server '%s' (keeping '%s')",
                    tool.name, tool.server_name, self._tools[tool.name].server_name,
                )
                self._server_tools.setdefault(tool.server_name, []).append(tool.name)
                continue
            self._tools[tool.name] = tool
            self._server_tools.setdefault(tool.server_name, []).append(tool.name)

    def unregister_server(self, server_name: str) -> None:
        for name in self._server_tools.pop(server_name, []):
            if self._tools.get(name, None) and self._tools[name].server_name == server_name:
                del self._tools[name]

    def get_tool(self, tool_name: str) -> Optional[ToolInfo]:
        return self._tools.get(tool_name)

    def get_server_for_tool(self, tool_name: str) -> Optional[str]:
        info = self._tools.get(tool_name)
        return info.server_name if info else None

    def list_all(self) -> List[ToolInfo]:
        return list(self._tools.values())

    def has_tool(self, tool_name: str) -> bool:
        return tool_name in self._tools

    @property
    def tool_count(self) -> int:
        return len(self._tools)

    def get_server_tools(self, server_name: str) -> List[ToolInfo]:
        return [self._tools[n] for n in self._server_tools.get(server_name, []) if n in self._tools]
