# brain/llm/openai_client.py
"""OpenAI-compatible LLM client for testing with alternative providers."""
from __future__ import annotations

import json
import os
import urllib.request
from dataclasses import dataclass
from typing import Any, Dict, Optional, Sequence

from .ports import ChatMessage, ChatResult, LlmPort


class OpenAIApiError(RuntimeError):
    pass


@dataclass(frozen=True)
class OpenAIConfig:
    api_key: str
    model: str = "gpt-4o-mini"
    base_url: str = "https://api.openai.com/v1/chat/completions"
    timeout_s: float = 60.0


class OpenAIChatClient(LlmPort):
    """OpenAI-compatible chat client.

    Configure via env:
    - OPENAI_API_KEY: required
    - OPENAI_MODEL: optional (default gpt-4o-mini)
    - OPENAI_BASE_URL: optional (default OpenAI endpoint)
    - OPENAI_TIMEOUT_S: optional (default 60)
    """

    def __init__(self, config: OpenAIConfig):
        if not config.api_key:
            raise ValueError("OpenAI API key is required")
        self._cfg = config

    @classmethod
    def from_env(cls) -> "OpenAIChatClient":
        api_key = os.getenv("OPENAI_API_KEY", "")
        model = os.getenv("OPENAI_MODEL", "gpt-4o-mini")
        base_url = os.getenv(
            "OPENAI_BASE_URL",
            "https://api.openai.com/v1/chat/completions"
        )
        timeout_s = float(os.getenv("OPENAI_TIMEOUT_S", "60"))
        return cls(OpenAIConfig(
            api_key=api_key,
            model=model,
            base_url=base_url,
            timeout_s=timeout_s
        ))

    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2
    ) -> ChatResult:
        payload = {
            "model": self._cfg.model,
            "messages": [
                {"role": m.role, "content": m.content} for m in messages
            ],
            "temperature": temperature,
        }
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

        try:
            with urllib.request.urlopen(req, timeout=self._cfg.timeout_s) as resp:
                body = resp.read().decode("utf-8")
                raw = json.loads(body)
        except Exception as e:
            raise OpenAIApiError(f"OpenAI API request failed: {e}") from e

        content = _extract_content(raw)
        if content is None:
            raise OpenAIApiError(f"Unexpected OpenAI response shape: {raw}")
        return ChatResult(content=content, raw=raw)


def _extract_content(raw: Dict[str, Any]) -> Optional[str]:
    try:
        choices = raw.get("choices") or []
        if not choices:
            return None
        msg = choices[0].get("message") or {}
        content = msg.get("content")
        if isinstance(content, str):
            return content
        return None
    except Exception:
        return None
