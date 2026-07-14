"""Skill重排规则库 - 定义各种失败情况下的重排策略"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Callable, Optional


@dataclass
class ReplanAction:
    """重排动作 - 语义层面的抽象动作"""
    action_type: str  # 动作类型: "insert_skill", "modify_param", "cancel_skill", "retry"
    target_skill_id: Optional[int] = None  # 目标技能ID
    params: dict[str, Any] = field(default_factory=dict)  # 动作参数
    insert_position: str = "before_current"  # 插入位置: "before_current", "after_current", "end"


@dataclass
class ReplanStrategy:
    """重排策略 - 基于错误flag的重排方案"""
    error_flag: str  # 错误标识 (例如: "detection_failed", "grasp_failed")
    description: str  # 策略描述
    actions: list[ReplanAction]  # 重排动作序列
    priority: int = 0  # 优先级（数字越大优先级越高）

    # 新增：本地重试控制
    max_local_retries: int = 3  # 本地最大重试次数（默认3次）
    escalate_immediately: bool = False  # 是否立即上报 brain（不重试）
    suggested_action: Optional[str] = None  # 建议的恢复动作 ("replan_current" | "replan_downstream" | "replan_all")

 
@dataclass
class SkillDefinition:
    """技能定义 - 定义每个技能的ID、名称和必需参数"""
    skill_id: int
    skill_name: str
    description: str
    required_params: list[str] = field(default_factory=list)
    optional_params: list[str] = field(default_factory=list)
    replan_strategies: list[ReplanStrategy] = field(default_factory=list)  # 重排策略列表


# 全局技能定义库
SKILL_DEFINITIONS = {
    1: SkillDefinition(
        skill_id=1,
        skill_name="Nav",
        description="导航到指定位置",
        required_params=["target"],
        optional_params=[],
        replan_strategies=[
            ReplanStrategy(
                error_flag="path_blocked",
                description="路径被阻挡，重新规划路径",
                max_local_retries=2,  # 重试2次
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=10
            ),
            ReplanStrategy(
                error_flag="timeout",
                description="超时，增加超时时间后重试",
                max_local_retries=1,  # 重试1次
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=5
            )
        ]
    ),
    2: SkillDefinition(
        skill_id=2,
        skill_name="Localize",
        description="定位物体位置（包含bbox和高度信息）",
        required_params=["entity"],
        optional_params=["adjust_height", "vlm_config", "successor_context"],
        replan_strategies=[
            ReplanStrategy(
                error_flag="bbox_missing",
                description="bbox缺失（暂时性问题），重试3次",
                max_local_retries=3,  # 重试3次
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=10
            ),
                        ReplanStrategy(
                error_flag="detection_failed",
                description="object缺失（暂时性问题），重试3次",
                max_local_retries=3,  # 重试3次
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=10
            ),
            ReplanStrategy(
                error_flag="low_confidence",
                description="置信度低，调整VLM配置后重试",
                max_local_retries=2,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="modify_param",
                        params={
                            "vlm_config.confidence_threshold": 0.7,
                            "vlm_config.max_attempts": 5
                        }
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=8
            ),
            ReplanStrategy(
                error_flag="camera_offline",
                description="相机未打开（硬件问题），立即上报",
                max_local_retries=0,  # 不重试
                escalate_immediately=True,  # 立即上报
                suggested_action="replan_all",  # 建议废弃整个任务
                actions=[],
                priority=10
            ),
            ReplanStrategy(
                error_flag="lighting_issue",
                description="光照问题，调整相机参数后重试",
                max_local_retries=1,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="modify_param",
                        params={"vlm_config.timeout": 8.0}
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=7
            )
        ]
    ),
    3: SkillDefinition(
        skill_id=3,
        skill_name="Grasp",
        description="抓取物体（使用VLM传回的bbox）",
        required_params=[],
        optional_params=["bbox","distance_m", "grasp_policy", "product_confidence"],
        replan_strategies=[
            ReplanStrategy(
                error_flag="bbox_missing",
                description="bbox缺失，插入Localize技能获取目标位置",
                max_local_retries=2,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="insert_skill",
                        target_skill_id=2,  # Localize
                        params={
                            "entity": "target_object",
                            "vlm_config": {
                                "prompt_template": "locate_for_grasp",
                                "confidence_threshold": 0.9
                            },
                            "successor_context": "grasp"
                        },
                        insert_position="before_current"
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=10
            ),
            ReplanStrategy(
                error_flag="grasp_failed",
                description="抓取失败，重新定位物体位置后重试",
                max_local_retries=2,
                escalate_immediately=False,
                suggested_action="replan_downstream",
                actions=[
                    ReplanAction(
                        action_type="insert_skill",
                        target_skill_id=2,  # Localize
                        params={
                            "entity": "target_object",
                            "vlm_config": {
                                "prompt_template": "locate_for_grasp",
                                "confidence_threshold": 0.9
                            },
                            "successor_context": "grasp"
                        },
                        insert_position="before_current"
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=9
            ),
            ReplanStrategy(
                error_flag="object_slipped",
                description="物体滑落，调整抓取策略后重试",
                max_local_retries=2,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="modify_param",
                        params={"grasp_policy": "gentle_grasp_v2"}
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 2}
                    )
                ],
                priority=8
            )
        ]
    ),
    4: SkillDefinition(
        skill_id=4,
        skill_name="Talk",
        description="用于机器人与人交互的模块，传递基于任务需求触发的内容",
        required_params=[],
        optional_params=["template_id", "dynamic_template"],
        replan_strategies=[]  # 不存在重排策略
    ),
    5: SkillDefinition(
        skill_id=5,
        skill_name="ReleaseObjectSkill",
        description="释放物体",
        required_params=[],
        optional_params=[],
        replan_strategies=[
            ReplanStrategy(
                error_flag="release_failed",
                description="释放失败，检测放置位置后重试",
                max_local_retries=1,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="insert_skill",
                        target_skill_id=2,  # Localize
                        params={
                            "entity": "release_area",
                            "vlm_config": {
                                "prompt_template": "locate_for_release",
                                "confidence_threshold": 0.8
                            },
                            "successor_context": "release"
                        },
                        insert_position="before_current"
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=10
            ),
            ReplanStrategy(
                error_flag="gripper_stuck",
                description="夹爪卡住，强制打开后重试",
                max_local_retries=1,
                escalate_immediately=False,
                suggested_action="replan_current",
                actions=[
                    ReplanAction(
                        action_type="modify_param",
                        params={"force_open": True}
                    ),
                    ReplanAction(
                        action_type="retry",
                        params={"max_attempts": 1}
                    )
                ],
                priority=9
            )
        ]
    ),
}


def get_skill_definition(skill_id: int) -> Optional[SkillDefinition]:
    """根据skill_id获取技能定义"""
    return SKILL_DEFINITIONS.get(skill_id)


def get_replan_strategy(skill_id: int, error_flag: str) -> Optional[ReplanStrategy]:
    """
    根据技能ID和错误flag获取重排策略

    Args:
        skill_id: 技能ID
        error_flag: 错误标识

    Returns:
        匹配的重排策略，如果没有匹配则返回None
    """
    skill_def = get_skill_definition(skill_id)
    if not skill_def:
        return None

    # 按优先级排序并查找匹配的策略
    strategies = sorted(skill_def.replan_strategies, key=lambda s: s.priority, reverse=True)
    for strategy in strategies:
        if strategy.error_flag == error_flag:
            return strategy

    return None


def get_all_replan_strategies(skill_id: int) -> list[ReplanStrategy]:
    """
    获取指定技能的所有重排策略

    Args:
        skill_id: 技能ID

    Returns:
        重排策略列表
    """
    skill_def = get_skill_definition(skill_id)
    if not skill_def:
        return []

    return sorted(skill_def.replan_strategies, key=lambda s: s.priority, reverse=True)


def validate_skill_params(skill_id: int, params: dict[str, Any]) -> tuple[bool, Optional[str]]:
    """
    验证技能参数是否满足要求

    Args:
        skill_id: 技能ID
        params: 参数字典

    Returns:
        (是否有效, 错误信息)
    """
    skill_def = get_skill_definition(skill_id)
    if not skill_def:
        return False, f"Unknown skill_id: {skill_id}"

    # 检查必需参数（允许placeholder，即以$开头的参数）
    missing_params = []
    for p in skill_def.required_params:
        if p not in params:
            missing_params.append(p)
        elif isinstance(params[p], str) and params[p].startswith("$"):
            # 这是一个placeholder，在运行时会被解析，视为有效
            continue

    if missing_params:
        return False, f"Missing required parameters: {missing_params}"

    return True, None


# 错误关键字到error_flag的映射表
# 注意：匹配顺序从上到下，更具体的关键字必须放在前面
ERROR_FLAG_MAPPINGS = {
    # VLM相关错误 - 具体错误在前
    "no camera images available": "camera_offline",  # 相机未打开
    "vlm detection failed: object": "detection_failed",  # 物体未找到

    # 其他错误
    "grasp": "grasp_failed",
    "slip": "object_slipped",
    "blocked": "path_blocked",
    "localization": "localization_lost",
    "timeout": "timeout",
    "confidence": "low_confidence",
    "lighting": "lighting_issue",
    "release": "release_failed",
    "gripper": "gripper_stuck",
    "bbox": "bbox_missing",
    "missing": "bbox_missing",
}


def extract_error_flag(error_message: str) -> Optional[str]:
    """
    从错误消息中提取错误标识

    Args:
        error_message: 错误消息

    Returns:
        错误标识，如果无法提取则返回None
    """
    error_lower = error_message.lower()

    for keyword, flag in ERROR_FLAG_MAPPINGS.items():
        if keyword in error_lower:
            return flag

    return None


