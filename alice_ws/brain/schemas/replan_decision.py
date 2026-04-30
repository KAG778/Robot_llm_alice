"""重规划决策的数据结构"""
from typing import Optional, Literal
from pydantic import BaseModel, Field


class ReplanDecision(BaseModel):
    """LLM返回的重规划决策"""

    error_category: Literal[
        "hardware_failure",      # 硬件故障（相机、传感器等）
        "temporary_error",       # 临时性错误（定位失败、检测失败等）
        "environment_changed",   # 环境变化（地图变化、障碍物等）
        "parameter_error",       # 参数错误（目标超出范围等）
        "system_error"          # 系统错误（其他未分类错误）
    ] = Field(description="错误类型分类")

    action: Literal[
        "abort",                    # 终止任务
        "replan_from_failed",       # 从失败技能点继续
        "replan_current",           # 重新执行当前Task
        "replan_downstream",        # 重新执行当前Task及后续Task
        "replan_all"               # 重新规划整个任务
    ] = Field(description="重规划动作")

    reason: str = Field(description="决策理由，解释为什么选择这个动作")

    should_modify_params: bool = Field(
        default=False,
        description="是否需要修改参数"
    )

    param_modifications: Optional[dict] = Field(
        default=None,
        description="参数修改建议（如果需要）"
    )

    start_from_skill_index: Optional[int] = Field(
        default=None,
        description="从哪个技能索引开始重新执行（用于replan_from_failed）"
    )

    confidence: float = Field(
        ge=0.0,
        le=1.0,
        description="决策置信度（0-1）"
    )
