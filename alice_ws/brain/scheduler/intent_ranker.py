from __future__ import annotations

import os
from typing import Dict

import yaml

from brain.scheduler.intent_schema import IntentPlan

_DEFAULT_PRIORITY = {"patrol": 10, "fetch_deliver": 10, "unsupported": 99}
_CONFIG_PATH = os.path.join(
    os.path.dirname(__file__), "..", "config", "intents", "script_priority.yaml",
)


def load_priority() -> Dict[str, int]:
    """加载优先级配置，缺失时回退默认值。"""
    try:
        with open(os.path.abspath(_CONFIG_PATH), "r", encoding="utf-8") as f:
            data = yaml.safe_load(f) or {}
        pr = dict(_DEFAULT_PRIORITY)
        pr.update({k: int(v) for k, v in (data.get("script_priority") or {}).items()})
        return pr
    except Exception:
        return dict(_DEFAULT_PRIORITY)


def rank(plan: IntentPlan, priority: Dict[str, int]) -> IntentPlan:
    """按优先级稳定排序（Python sorted 稳定，同级保持原 seq 顺序）。"""
    ordered = sorted(
        plan.intents,
        key=lambda i: priority.get(i.type.value, 99),
    )
    return IntentPlan(raw_input=plan.raw_input, intents=ordered)
