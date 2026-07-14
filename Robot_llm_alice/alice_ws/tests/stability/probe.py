"""开跑前探测 4B / MCP 是否在线。"""
from __future__ import annotations

from typing import Dict, Optional

from brain.llm.ports import ChatMessage, LlmPort


def probe_llm(llm: Optional[LlmPort]) -> bool:
    if llm is None:
        return False
    try:
        res = llm.chat([ChatMessage(role="user", content="ping")], temperature=0.0)
        return bool(res) and (res.content is not None)
    except Exception:
        return False


def probe_mcp(pool) -> bool:
    if pool is None:
        return False
    try:
        return bool(pool.any_server_connected())
    except Exception:
        return False


def probe_all() -> Dict[str, bool]:
    llm = None
    try:
        from brain.llm.qwen_client import QwenChatClient
        llm = QwenChatClient.from_env()
    except Exception:
        llm = None
    pool = None
    try:
        from brain.integration.run_real import _get_mcp_pool
        pool = _get_mcp_pool()
    except Exception:
        pool = None
    return {"llm": probe_llm(llm), "mcp": probe_mcp(pool)}
