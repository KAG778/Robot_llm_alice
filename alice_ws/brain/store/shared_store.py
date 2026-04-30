import threading
import time
from typing import Any, Dict, Optional
from copy import deepcopy


class SharedStore:
    """Thread-safe versioned shared state store"""

    def __init__(self):
        self._store: Dict[str, Dict[str, Any]] = {
            "Global_State": {},
            "Session_Context": {},
            "Physical_Snapshot": {}
        }
        self._versions: Dict[str, int] = {
            "Global_State": 0,
            "Session_Context": 0,
            "Physical_Snapshot": 0
        }
        self._timestamps: Dict[str, float] = {
            "Global_State": time.time(),
            "Session_Context": time.time(),
            "Physical_Snapshot": time.time()
        }
        self._lock = threading.RLock()

    def get(self, namespace: str, key: str, default: Any = None) -> Any:
        """Atomic read from namespace"""
        with self._lock:
            return self._store.get(namespace, {}).get(key, default)

    def set(self, namespace: str, key: str, value: Any) -> None:
        """Atomic write to namespace with version increment"""
        with self._lock:
            if namespace not in self._store:
                raise ValueError(f"Unknown namespace: {namespace}")
            self._store[namespace][key] = value
            self._versions[namespace] += 1
            self._timestamps[namespace] = time.time()

    def get_version(self, namespace: str) -> int:
        """Get current version of namespace"""
        with self._lock:
            return self._versions.get(namespace, 0)

    def get_timestamp(self, namespace: str) -> float:
        """Get last update timestamp of namespace"""
        with self._lock:
            return self._timestamps.get(namespace, 0.0)

    def snapshot(self) -> Dict[str, Any]:
        """Create deep copy snapshot for audit/replay"""
        with self._lock:
            return {
                "store": deepcopy(self._store),
                "versions": self._versions.copy(),
                "timestamps": self._timestamps.copy()
            }

    def get_dict(self) -> Dict[str, Dict[str, Any]]:
        """Get internal store dict for PocketFlow flow.run(shared)"""
        return self._store
