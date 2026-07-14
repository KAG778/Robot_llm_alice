from __future__ import annotations

import os
from typing import Dict, Optional


def load_dotenv(path: str = ".env", *, override: bool = False) -> Dict[str, str]:
    """Minimal .env loader (no external deps).

    Supports lines like:
      KEY=value
      KEY="value with spaces"
      # comments
    """
    if not os.path.exists(path):
        return {}

    loaded: Dict[str, str] = {}
    with open(path, "r", encoding="utf-8") as f:
        for raw_line in f:
            line = raw_line.strip()
            if not line or line.startswith("#"):
                continue
            if "=" not in line:
                continue
            key, value = line.split("=", 1)
            key = key.strip()
            value = value.strip()
            if not key:
                continue
            if value and ((value[0] == value[-1]) and value[0] in ("'", '"')):
                value = value[1:-1]
            if override or (key not in os.environ):
                os.environ[key] = value
                loaded[key] = value
    return loaded


def get_scenario() -> str:
    """读取 JULIET_SCENARIO，仅允许 home/waic，非法回退 home。"""
    s = os.environ.get("JULIET_SCENARIO", "home").strip().lower()
    return s if s in ("home", "waic") else "home"

