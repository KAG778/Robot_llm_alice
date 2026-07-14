"""ROS 消息类型定义"""
from typing import Any, Dict, Optional
from pydantic import BaseModel, Field


class RosHeader(BaseModel):
    """标准 ROS 消息头"""
    stamp: float
    frame_id: str = ""


class CollisionMsg(BaseModel):
    """碰撞检测消息"""
    header: RosHeader
    detected: bool
    distance: float
    object_id: Optional[str] = None


class SlipDetectMsg(BaseModel):
    """滑动检测消息"""
    header: RosHeader
    slip_detected: bool
    slip_value: float = Field(ge=0.0, le=1.0)


class ConfidenceMsg(BaseModel):
    """置信度消息"""
    header: RosHeader
    object_id: str
    confidence: float = Field(ge=0.0, le=1.0)


class GripperContactMsg(BaseModel):
    """夹爪接触消息"""
    header: RosHeader
    in_contact: bool
    contact_force: float


class ForceLimitMsg(BaseModel):
    """力限制消息"""
    header: RosHeader
    exceeded: bool
    current_force: float
    limit: float


class SkillDAGCompleteMsg(BaseModel):
    """SkillDAG 执行完成信号 (controller -> brain)"""
    header: RosHeader
    task_id: str                    # 完成的 TaskNode ID
    status: str                     # "completed" | "failed"
    error: Optional[str] = None
    result: Optional[Dict[str, Any]] = None
