"""线程安全的 TTS 文本捕获：作为 speak 回调注入，不真发 talk WS。"""
from __future__ import annotations

import threading
from typing import List


class TtsCapture:
    def __init__(self) -> None:
        self._texts: List[str] = []
        self._lock = threading.Lock()

    def __call__(self, text: str) -> None:
        with self._lock:
            self._texts.append(text)

    @property
    def texts(self) -> List[str]:
        with self._lock:
            return list(self._texts)

    def reset(self) -> None:
        with self._lock:
            self._texts.clear()
