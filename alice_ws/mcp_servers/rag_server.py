"""Qwen RAG Knowledge Base MCP Server.

Wraps the Qwen DashScope API as an MCP tool for domain-specific queries.
Exposes a `knowledge_query` tool for the brain to query knowledge.

Requirements:
    - DASHSCOPE_API_KEY environment variable set
    - mcp SDK with FastMCP support

Environment:
    DASHSCOPE_API_KEY: Alibaba Cloud DashScope API key (required)
    QWEN_BASE_URL: DashScope API endpoint (default: compatible-mode/v1/chat/completions)
    QWEN_MODEL: Qwen model name (default: qwen3-max)
    PORT: Port to run this MCP server on (default: 9002)
"""
from __future__ import annotations

import json
import os
import pathlib
import urllib.request

from mcp.server.fastmcp import FastMCP

# Auto-load .env (same logic as brain/config/env.py)
_ENV_FILE = pathlib.Path(__file__).resolve().parent.parent / ".env"
if _ENV_FILE.exists():
    for _line in _ENV_FILE.read_text().splitlines():
        _line = _line.strip()
        if _line and not _line.startswith("#") and "=" in _line:
            _k, _, _v = _line.partition("=")
            os.environ.setdefault(_k.strip(), _v.strip())

_port = int(os.environ.get("PORT", "9002"))
mcp = FastMCP(
    "Qwen RAG Knowledge Base",
    stateless_http=True,
    json_response=True,
    host="0.0.0.0",
    port=_port,
)

DASHSCOPE_API_KEY = os.environ.get("DASHSCOPE_API_KEY", "")
DASHSCOPE_BASE_URL = os.environ.get(
    "QWEN_BASE_URL",
    "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions",
)
MODEL = os.environ.get("RAG_MODEL", "qwen-plus")


def _local_kb_answer(question: str, scenario: str = "home") -> "str | None":
    """先查本地朱丽叶知识库，命中则返回事实文本，未命中返回 None。"""
    try:
        import sys
        _alice = pathlib.Path(__file__).resolve().parent.parent
        if str(_alice) not in sys.path:
            sys.path.insert(0, str(_alice))
        from brain.knowledge.juliet_vector_kb import get_juliet_kb
        hits = get_juliet_kb().search(question, k=2, scenario=scenario)
        if not hits:
            return None
        return "；".join(h["text"] for h in hits)
    except Exception:
        return None


@mcp.tool()
def knowledge_query(question: str, context: str = "") -> str:
    """Query Juliet's local knowledge base first; fall back to Qwen if no local hit."""
    import os as _os
    scenario = _os.environ.get("JULIET_SCENARIO", "home").strip().lower()
    if scenario not in ("home", "waic"):
        scenario = "home"
    local = _local_kb_answer(question, scenario)
    if local is not None:
        return local
    try:
        system_prompt = (
            "You are a knowledgeable assistant with access to a comprehensive "
            "knowledge base. Answer the user's question accurately and in detail. "
            "If the question is in Chinese, respond in Chinese. "
            "If in English, respond in English."
        )
        if context:
            system_prompt += f"\n\nAdditional context: {context}"

        payload = {
            "model": MODEL,
            "messages": [
                {"role": "system", "content": system_prompt},
                {"role": "user", "content": question},
            ],
            "temperature": 0.3,
            "max_tokens": 300,
        }

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            DASHSCOPE_BASE_URL,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {DASHSCOPE_API_KEY}",
            },
        )

        # Bypass proxy for Alibaba Cloud access
        proxy_handler = urllib.request.ProxyHandler({})
        opener = urllib.request.build_opener(proxy_handler)
        old_no_proxy = os.environ.get("no_proxy")
        os.environ["no_proxy"] = "*"
        try:
            with opener.open(req, timeout=30) as resp:
                raw = json.loads(resp.read().decode("utf-8"))
        finally:
            if old_no_proxy is not None:
                os.environ["no_proxy"] = old_no_proxy
            elif "no_proxy" in os.environ:
                del os.environ["no_proxy"]

        return raw["choices"][0]["message"]["content"]

    except Exception as e:
        return f"Knowledge query error: {str(e)}"


if __name__ == "__main__":
    mcp.run(transport="streamable-http")
