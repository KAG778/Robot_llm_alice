"""测试用 FakeLlmPort：按预设序列返回 ChatResult。"""
from __future__ import annotations

import json
from typing import Any, Dict, List, Sequence

from brain.llm.ports import ChatResult, LlmPort, ToolCall


def tool_call(name: str, args: Dict[str, Any], tc_id: str = "tc1") -> ToolCall:
    return ToolCall(id=tc_id, name=name, arguments=json.dumps(args, ensure_ascii=False))


def chat_result(content: str = "", tool_calls: Sequence[ToolCall] = ()) -> ChatResult:
    return ChatResult(content=content, raw={}, tool_calls=list(tool_calls))


class FakeLlmPort(LlmPort):
    def __init__(self, responses: Sequence[ChatResult]) -> None:
        self._responses: List[ChatResult] = list(responses)
        self._i = 0
        self.calls: List[tuple] = []

    def chat(self, messages, *, temperature: float = 0.2,
             tools=None, tool_choice=None) -> ChatResult:
        self.calls.append((list(messages), temperature, tools, tool_choice))
        if self._i < len(self._responses):
            r = self._responses[self._i]
            self._i += 1
            return r
        return ChatResult(content="", raw={})
