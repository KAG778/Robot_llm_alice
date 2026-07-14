from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, List, Optional, Sequence

from .ports import ChatMessage, ChatResult, LlmPort, ToolCall


class QwenApiError(RuntimeError):
    pass


@dataclass(frozen=True)
class QwenConfig:
    api_key: str
    model: str = "qwen3-max"
    base_url: str = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
    timeout_s: float = 120.0
    no_proxy: bool = True
    max_retries: int = 2


class QwenChatClient(LlmPort):
    """DashScope Qwen (OpenAI-compatible) chat client.

    Env vars:
    - DASHSCOPE_API_KEY
    - QWEN_MODEL        (default qwen3-max)
    - QWEN_BASE_URL
    - QWEN_TIMEOUT_S    (default 120)
    - QWEN_NO_PROXY     (default true)
    - QWEN_MAX_RETRIES  (default 2)
    - PARSE_MODEL       (optional fast model for structured parsing)
    """

    _FAST_CLIENT: Optional["QwenChatClient"] = None

    def __init__(self, config: QwenConfig):
        if not config.api_key:
            raise ValueError("Qwen API key is required")
        self._cfg = config

    @classmethod
    def from_env(cls) -> "QwenChatClient":
        return cls(QwenConfig(
            api_key=os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY") or "",
            model=os.getenv("QWEN_MODEL", "qwen3-max"),
            base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"),
            timeout_s=float(os.getenv("QWEN_TIMEOUT_S", "120")),
            no_proxy=os.getenv("QWEN_NO_PROXY", "true").lower() in ("true", "1", "yes"),
            max_retries=int(os.getenv("QWEN_MAX_RETRIES", "2")),
        ))

    @classmethod
    def get_fast_client(cls) -> "QwenChatClient":
        """返回用于结构化解析的快速小模型客户端（单例）。"""
        if cls._FAST_CLIENT is None:
            fast_model = os.getenv("PARSE_MODEL")
            if not fast_model:
                return cls.from_env()
            cls._FAST_CLIENT = cls(QwenConfig(
                api_key=os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY") or "",
                model=fast_model,
                base_url=os.getenv("QWEN_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"),
                timeout_s=30.0,
                no_proxy=True,
                max_retries=1,
            ))
        return cls._FAST_CLIENT

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Any = None,
    ) -> ChatResult:
        payload: Dict[str, Any] = {
            "model": self._cfg.model,
            "messages": [_serialize_message(m) for m in messages],
            "temperature": temperature,
        }
        if tools:
            payload["tools"] = tools
        if tool_choice is not None:
            payload["tool_choice"] = tool_choice

        data = json.dumps(payload).encode("utf-8")
        req = urllib.request.Request(
            self._cfg.base_url,
            data=data,
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {self._cfg.api_key}",
            },
        )

        last_error = None
        for attempt in range(self._cfg.max_retries + 1):
            try:
                raw = self._do_request(req)
                content, tool_calls = _extract_response(raw)
                return ChatResult(content=content, raw=raw, tool_calls=tool_calls)
            except Exception as e:
                last_error = e
                if attempt < self._cfg.max_retries:
                    print(f"[QwenClient] Attempt {attempt + 1} failed, retrying... ({e})")
                    continue

        raise QwenApiError(
            f"Qwen API request failed after {self._cfg.max_retries + 1} attempts: {last_error}"
        ) from last_error

    def _do_request(self, req: urllib.request.Request) -> Dict[str, Any]:
        if self._cfg.no_proxy:
            proxy_handler = urllib.request.ProxyHandler({})
            opener = urllib.request.build_opener(proxy_handler)
            old_no_proxy = os.environ.get("no_proxy")
            os.environ["no_proxy"] = "*"
            try:
                with opener.open(req, timeout=self._cfg.timeout_s) as resp:
                    return json.loads(resp.read().decode("utf-8"))
            finally:
                if old_no_proxy is not None:
                    os.environ["no_proxy"] = old_no_proxy
                elif "no_proxy" in os.environ:
                    del os.environ["no_proxy"]
        else:
            with urllib.request.urlopen(req, timeout=self._cfg.timeout_s) as resp:
                return json.loads(resp.read().decode("utf-8"))


def _serialize_message(m: ChatMessage) -> Dict[str, Any]:
    msg: Dict[str, Any] = {"role": m.role}
    if m.content is not None:
        msg["content"] = m.content
    if m.tool_calls:
        msg["tool_calls"] = [
            {"id": tc.id, "type": "function", "function": {"name": tc.name, "arguments": tc.arguments}}
            for tc in m.tool_calls
        ]
    if m.tool_call_id:
        msg["tool_call_id"] = m.tool_call_id
    return msg


def _extract_response(raw: Dict[str, Any]):
    """返回 (content, tool_calls)"""
    try:
        choices = raw.get("choices") or []
        if not choices:
            return None, []
        msg = choices[0].get("message") or {}
        content = msg.get("content") or None

        tool_calls: List[ToolCall] = []
        for tc in msg.get("tool_calls") or []:
            fn = tc.get("function", {})
            tool_calls.append(ToolCall(
                id=tc.get("id", ""),
                name=fn.get("name", ""),
                arguments=fn.get("arguments", "{}"),
            ))
        return content, tool_calls
    except Exception:
        return None, []
