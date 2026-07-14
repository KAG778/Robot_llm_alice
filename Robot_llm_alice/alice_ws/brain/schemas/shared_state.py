"""SharedState 完整类型定义"""
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from .state import BrainState, AuditEvent
from .instruction import Instruction, Intent
from .actions import ActionSequence, ControllerFeedback


class SessionContext(BaseModel):
    """会话上下文"""
    current_entities: Dict[str, Any] = Field(default_factory=dict)
    history_stack: List[Dict[str, Any]] = Field(default_factory=list)


class PhysicalSnapshot(BaseModel):
    """物理状态快照"""
    robot_state: Dict[str, Any] = Field(default_factory=dict)
    arm_pose: Optional[Dict[str, float]] = None
    grasped_object: Optional[str] = None
    gripper_width: float = 0.08
    safety_zone: Optional[str] = None


class GlobalState(BaseModel):
    """全局状态"""
    brain_state: BrainState = Field(default_factory=BrainState)
    interrupt_flag: bool = False
    interrupt_signal: Optional[str] = None
    last_error: Optional[str] = None
    active_goal_id: Optional[str] = None
    last_sent_task_id: Optional[str] = None


class Ports(BaseModel):
    """端口注册表（类型提示用，实际存储对象引用）"""
    class Config:
        arbitrary_types_allowed = True

    controller: Any = None
    topic_bus: Any = None
    safety_rag: Any = None
    sop_rag: Any = None
    llm: Any = None
    event_log: Any = None


class SharedState(BaseModel):
    """完整的 Shared 状态定义"""
    class Config:
        arbitrary_types_allowed = True

    # 命名空间
    Global_State: GlobalState = Field(default_factory=GlobalState)
    Session_Context: SessionContext = Field(default_factory=SessionContext)
    Physical_Snapshot: PhysicalSnapshot = Field(default_factory=PhysicalSnapshot)

    # 当前处理对象
    current_instruction: Optional[Instruction] = None
    current_intent: Optional[Intent] = None
    current_action_sequence: Optional[ActionSequence] = None

    # 反馈
    latest_controller_feedback: Optional[ControllerFeedback] = None
    clarification_prompt: Optional[str] = None

    # 审计
    audit_log: List[AuditEvent] = Field(default_factory=list)

    # 端口（运行时注入）
    ports: Dict[str, Any] = Field(default_factory=dict)
