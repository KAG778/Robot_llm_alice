from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Literal, Optional, Sequence


Role = Literal["system", "user", "assistant", "tool"]


@dataclass(frozen=True)
class ToolCall:
    id: str
    name: str
    arguments: str  # JSON string


@dataclass
class ChatMessage:
    role: Role
    content: Optional[str]
    tool_calls: Optional[List[ToolCall]] = field(default=None)
    tool_call_id: Optional[str] = field(default=None)


@dataclass(frozen=True)
class ChatResult:
    content: Optional[str]
    raw: Dict[str, Any]
    tool_calls: List[ToolCall] = field(default_factory=list)


class LlmPort(ABC):
    @abstractmethod
    def chat(
        self,
        messages: Sequence[ChatMessage],
        *,
        temperature: float = 0.2,
        tools: Optional[List[Dict[str, Any]]] = None,
        tool_choice: Any = None,
    ) -> ChatResult:
        raise NotImplementedError
