"""Conversation buffer with sliding window and LLM summarization."""
from __future__ import annotations

import threading
import time
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional


@dataclass
class ConvMessage:
    speaker: str       # "user", "robot", "system"
    content: str
    timestamp: float = 0.0

    def __post_init__(self):
        if self.timestamp == 0.0:
            self.timestamp = time.time()


class ConversationBuffer:
    """Multi-turn conversation history with auto-summarization.

    max_turns: trigger summarization when total message count reaches this.
    keep_recent: number of recent messages to keep after summarization.
    """

    def __init__(self, max_turns: int = 20, keep_recent: int = 6):
        self._messages: List[ConvMessage] = []
        self._summary: str = ""
        self._max_turns = max_turns
        self._keep_recent = keep_recent
        self._lock = threading.RLock()

    @property
    def summary(self) -> str:
        with self._lock:
            return self._summary

    @property
    def turn_count(self) -> int:
        with self._lock:
            return sum(1 for m in self._messages if m.speaker == "user")

    @property
    def message_count(self) -> int:
        with self._lock:
            return len(self._messages)

    def add(self, speaker: str, content: str) -> None:
        with self._lock:
            self._messages.append(ConvMessage(speaker=speaker, content=content))

    def get_messages(self) -> List[ConvMessage]:
        with self._lock:
            return list(self._messages)

    def needs_summarization(self) -> bool:
        with self._lock:
            return len(self._messages) >= self._max_turns

    def get_old_messages_for_summary(self) -> List[ConvMessage]:
        with self._lock:
            if len(self._messages) <= self._keep_recent:
                return []
            return list(self._messages[:-self._keep_recent])

    def summarize_old(self, summary_text: str) -> None:
        with self._lock:
            if len(self._messages) <= self._keep_recent:
                return
            if self._summary:
                self._summary = self._summary + "\n\n" + summary_text
            else:
                self._summary = summary_text
            self._messages = self._messages[-self._keep_recent:]

    def to_chat_messages(self) -> List[Dict[str, str]]:
        """Convert to list of {role, content} dicts for LLM calls."""
        with self._lock:
            result: List[Dict[str, str]] = []
            if self._summary:
                result.append({
                    "role": "system",
                    "content": f"[Conversation summary so far]: {self._summary}"
                })
            speaker_to_role = {"user": "user", "robot": "assistant", "system": "system"}
            for msg in self._messages:
                role = speaker_to_role.get(msg.speaker, "user")
                result.append({"role": role, "content": msg.content})
            return result

    def clear(self) -> None:
        with self._lock:
            self._messages.clear()
            self._summary = ""
