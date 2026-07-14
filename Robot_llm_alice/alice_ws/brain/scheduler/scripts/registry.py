from __future__ import annotations

from typing import Any, Callable, Dict, List

from pydantic import BaseModel, ConfigDict

from brain.scheduler.intent_schema import ScriptIntentType
from brain.scheduler.scripts.auto_patrol import auto_patrol
from brain.scheduler.scripts.auto_fetch_deliver import auto_fetch_deliver


class ScriptSpec(BaseModel):
    """脚本规格：可调用对象 + 所需参数名。"""
    model_config = ConfigDict(arbitrary_types_allowed=True)

    fn: Callable[..., Any]
    required_args: List[str] = []


SCRIPT_REGISTRY: Dict[ScriptIntentType, ScriptSpec] = {
    ScriptIntentType.PATROL: ScriptSpec(fn=auto_patrol, required_args=[]),
    ScriptIntentType.FETCH_DELIVER: ScriptSpec(
        fn=auto_fetch_deliver, required_args=["object"],
    ),
}
