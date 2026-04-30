"""MCP server configuration models and YAML loader."""
from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml
from pydantic import BaseModel, Field

logger = logging.getLogger(__name__)


class McpServerConfig(BaseModel):
    name: str
    transport: str = "streamable_http"
    url: str
    timeout_s: float = 10.0
    auth: Optional[Dict[str, Any]] = None


class McpServersConfig(BaseModel):
    servers: List[McpServerConfig] = Field(default_factory=list)


def load_mcp_config(config_path: Optional[str] = None) -> McpServersConfig:
    if config_path is None:
        # brain/mcp/config.py -> brain/ -> alice_ws/
        alice_ws_root = Path(__file__).resolve().parent.parent.parent
        config_path = str(alice_ws_root / "configs" / "mcp_servers.yaml")

    path = Path(config_path)
    if not path.exists():
        logger.warning("MCP config not found: %s — starting with no servers", config_path)
        return McpServersConfig()

    with open(path, "r", encoding="utf-8") as f:
        data = yaml.safe_load(f)

    return McpServersConfig.model_validate(data or {})
