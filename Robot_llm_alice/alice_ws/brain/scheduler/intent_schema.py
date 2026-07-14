from __future__ import annotations

from enum import Enum
from typing import Any, Dict, List

from pydantic import BaseModel, Field


class ScriptIntentType(str, Enum):
    """可映射到固定脚本的意图类型。"""
    PATROL = "patrol"               # 自动巡检
    FETCH_DELIVER = "fetch_deliver"  # 自动抓物递送
    UNSUPPORTED = "unsupported"      # 无对应脚本（兜底）


class ScriptIntent(BaseModel):
    """单个意图。"""
    seq: int                                   # 用户语序中的位置
    type: ScriptIntentType
    args: Dict[str, Any] = Field(default_factory=dict)
    raw: str = ""                              # 原文片段，用于二次沟通话术


class IntentPlan(BaseModel):
    """有序意图列表。"""
    raw_input: str
    intents: List[ScriptIntent] = Field(default_factory=list)


class PipelineResult(BaseModel):
    """一次调度的结果。

    status:
      - "executed"               全部可执行，已按序执行
      - "unsupported_all"        全部不可执行
      - "awaiting_confirmation"  混合，已发起二次沟通，等待用户确认
      - "cancelled"              用户取消
      - "empty"                  无可识别意图
    """
    status: str
    message: str = ""
    executed: List[Dict[str, Any]] = Field(default_factory=list)
    unsupported: List[ScriptIntent] = Field(default_factory=list)
