# brain/interfaces/ros2_comm/schemas.py
"""ROS2 通信 JSON 协议定义

Brain → ROS2 控制器的精简通信格式。
ROS 端只需要: 操作员 ID + 按执行顺序排列的 [skill_id, params] 列表。
"""
from __future__ import annotations

from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class RosSkillItem(BaseModel):
    """单个 Skill 下发项 — 只保留 ROS 需要的字段"""
    skill_id: int                                   # 技能序号 (ROS 层识别用)
    params: Dict[str, Any] = Field(default_factory=dict)


class RosTaskDispatch(BaseModel):
    """ROS 下发包 — 精简格式

    一次性下发全部 skill 列表，ROS 按数组顺序执行。
    """
    ID: str                                         # 操作员 ID
    task_id: str = ""                               # TaskDAG 中的任务 ID，用于 feedback 回传
    skills: List[RosSkillItem] = Field(default_factory=list)


class TaskFeedback(BaseModel):
    """机器人端返回的任务执行状态

    机器人端在 /api/status/<task_id> 返回此格式。
    Brain 端轮询此接口判断当前任务是否执行完毕。
    """
    task_id: str
    status: str                     # "running" | "completed" | "failed"
    current_step: Optional[str] = None
    progress: float = 0.0
    error: Optional[str] = None
    result: Optional[Dict[str, Any]] = None


class UpstreamReport(BaseModel):
    """端口1: 上行数据 (机器人 → Brain)

    POST /brain/upstream
    """
    operator_id: str  # 当前执行人 ID
    operator_position: Dict[str, float]  # 执行人位置 {x, y, z}
    user_query: Optional[str] = None  # 用户问题 (语音/UI 转发)
    query_source: Optional[str] = None  # "voice" | "ui" | None
    timestamp: float


class SkillDAGFeedback(BaseModel):
    """端口3: 执行反馈 (机器人 → Brain)

    POST /brain/feedback
    """
    task_id: str  # 对应的 TaskNode ID
    code: int  # 1=成功, 0=失败
    # 以下字段仅 code=0 时有值
    severity: Optional[str] = None  # "minor" | "major" | "critical"
    failed_skill: Optional[str] = None  # 中断的 skill 名称/ID
    vlm_summary: Optional[str] = None  # VLM 对下层执行情况的总结
    timestamp: float
    # 新增字段 - skill_manager 上报的详细信息
    error_type: Optional[str] = None  # 错误类型标识（如 "grasp_failed", "detection_failed"）
    retry_history: Optional[List[Dict[str, Any]]] = Field(default=None)  # 重试历史记录
    suggested_action: Optional[str] = None  # 建议的恢复动作
    skill_id: Optional[str] = None  # 失败的 skill ID
    skill_type_id: Optional[int] = None  # 失败的 skill 类型 ID
