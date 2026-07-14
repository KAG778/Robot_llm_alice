from __future__ import annotations

import json
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple


@dataclass(frozen=True)
class EventLogItem:
    seq: int
    type: str
    timestamp: float
    session_id: str
    task_id: Optional[str]
    data: Dict[str, Any]


class InMemoryEventLog:
    """
    Thread-safe in-memory event log with optional JSONL persistence.

    - `seq` is a strictly increasing integer (1-based).
    - `get_since(since)` returns events with seq > since.
    """

    def __init__(self, persist_path: Optional[str | Path] = None):
        self._persist_path = Path(persist_path) if persist_path else None
        self._items: List[EventLogItem] = []
        self._seq = 0
        self._cv = threading.Condition()

    def append(
        self,
        *,
        type: str,
        data: Dict[str, Any],
        session_id: str = "unknown",
        task_id: Optional[str] = None,
        timestamp: Optional[float] = None,
    ) -> int:
        ts = float(time.time() if timestamp is None else timestamp)
        with self._cv:
            self._seq += 1
            item = EventLogItem(
                seq=self._seq,
                type=str(type),
                timestamp=ts,
                session_id=str(session_id),
                task_id=str(task_id) if task_id is not None else None,
                data=dict(data),
            )
            self._items.append(item)
            self._persist(item)
            self._cv.notify_all()
            return item.seq

    def get_since(self, since: int = 0, limit: int = 500) -> Tuple[List[Dict[str, Any]], int]:
        if limit <= 0:
            return [], since
        with self._cv:
            items = [it for it in self._items if it.seq > since]
            items = items[:limit]
            next_since = items[-1].seq if items else since
            return [self._to_dict(it) for it in items], int(next_since)

    def wait_for_new(self, since: int, timeout_s: float = 15.0) -> bool:
        deadline = time.time() + float(timeout_s)
        with self._cv:
            while True:
                if self._seq > since:
                    return True
                remaining = deadline - time.time()
                if remaining <= 0:
                    return False
                self._cv.wait(timeout=remaining)

    def _persist(self, item: EventLogItem) -> None:
        if not self._persist_path:
            return
        self._persist_path.parent.mkdir(parents=True, exist_ok=True)
        with self._persist_path.open("a", encoding="utf-8") as f:
            f.write(json.dumps(self._to_dict(item), ensure_ascii=False) + "\n")

    @staticmethod
    def _to_dict(item: EventLogItem) -> Dict[str, Any]:
        return {
            "seq": item.seq,
            "type": item.type,
            "timestamp": item.timestamp,
            "session_id": item.session_id,
            "task_id": item.task_id,
            "data": item.data,
        }
