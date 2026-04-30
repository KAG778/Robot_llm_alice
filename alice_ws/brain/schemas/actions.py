from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional
from enum import Enum


class PrimitiveType(str, Enum):
    STOP_MOVE = "STOP_MOVE"
    MOVE_TO = "MOVE_TO"
    OPEN_GRIPPER = "OPEN_GRIPPER"
    CLOSE_GRIPPER = "CLOSE_GRIPPER"
    ROTATE_ARM = "ROTATE_ARM"


class Priority(str, Enum):
    LOW = "LOW"
    NORMAL = "NORMAL"
    HIGH = "HIGH"
    CRITICAL = "CRITICAL"


class ActionPrimitive(BaseModel):
    """Single atomic action"""
    primitive: PrimitiveType
    params: Dict[str, Any] = Field(default_factory=dict)
    constraints: Optional[Dict[str, Any]] = None


class ActionSequence(BaseModel):
    """Sequence of primitives for controller"""
    task_id: str
    priority: Priority = Priority.NORMAL
    primitives: List[ActionPrimitive]
    metadata: Dict[str, Any] = Field(default_factory=dict)


class FeedbackStatus(str, Enum):
    RUNNING = "RUNNING"
    IN_PROGRESS = "IN_PROGRESS"  # 添加 IN_PROGRESS 状态
    SUCCEEDED = "SUCCEEDED"
    FAILED = "FAILED"
    CANCELED = "CANCELED"


class ControllerFeedback(BaseModel):
    """Feedback from controller execution"""
    task_id: str
    goal_id: Optional[str] = None  # 添加 goal_id 字段
    status: FeedbackStatus
    progress: float = 0.0  # 0.0 to 1.0
    error_code: Optional[str] = None
    error_message: Optional[str] = None  # 添加 error_message 字段
    message: Optional[str] = None
    result: Optional[Dict[str, Any]] = None  # 添加 result 字段
