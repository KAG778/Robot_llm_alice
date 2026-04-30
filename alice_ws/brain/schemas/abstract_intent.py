# brain/schemas/abstract_intent.py
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List
from pydantic import BaseModel, Field


class IntentType(str, Enum):
    """抽象意图类型"""
    LOCATE = "定位类"
    MOVE = "移动类"
    GRASP = "抓取类"
    PLACE = "放置类"
    DELIVER = "交付类"
    OPEN = "打开类"
    CLOSE = "关闭类"
    WAIT = "等待类"
    STOP = "停止类"


class AbstractIntent(BaseModel):
    """单个抽象意图"""
    seq: int
    type: IntentType
    verb: str
    args: Dict[str, Any] = Field(default_factory=dict)


class AbstractIntentSequence(BaseModel):
    """抽象意图序列"""
    raw_input: str
    intents: List[AbstractIntent]
    parse_confidence: float = 0.0
