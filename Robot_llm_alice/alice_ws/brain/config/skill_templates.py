# brain/config/skill_templates.py
"""Skill 模板库

定义 Task 类型到 Skill 序列的映射模板。
模板使用占位符 ($item, $recipient 等) 表示参数，由 SkillParamBinder 绑定实际值。

同时定义每个 Skill 的详细元数据：
- 技能序号、复用性、名称、职能
- 核心技术
- 上层配置输入参数 (ROS 需要从 skill 配置文件中读取的内容)
"""
from enum import Enum
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field

from brain.schemas.task_dag import TaskType
from brain.schemas.skill_dag import SkillType


# ==================== Skill 元数据定义 ====================

class SkillReusability(str, Enum):
    """Skill 复用性级别"""
    HIGH = "高度复用"      # 通用原子能力，可组合成各种任务
    PROCESS = "流程化"     # 特定场景的固定流程
    EXTENDED = "扩展"      # 未来能力扩展


class SkillMetadata(BaseModel):
    """Skill 详细元数据定义

    包含 ROS 层需要从配置文件中读取的所有信息，
    以及 LLM 编排时需要阅读的语义描述。

    ROS 通信协议:
        Brain 层发送给 ROS 层的数据格式:
        {
            "skill_id": 1,              # 技能序号，ROS 层根据此 ID 识别技能
            "params": {                  # ros_config_params 中定义的参数
                "target": [x, y],        # 实际绑定的参数值
                ...
            }
        }
        ROS 层根据 skill_id 查找对应的执行逻辑，并使用 params 中的配置执行。
    """
    # ==================== ROS 层绑定字段 (skill_id + ros_config_params) ====================
    # 这两个字段一起发送给 ROS 下层

    skill_id: int                                    # 技能序号 (ROS 层根据此 ID 识别技能)
    ros_config_params: Dict[str, str] = Field(      # 发送给 ROS 的配置参数
        default_factory=dict,
        description="参数名 -> 参数说明。这些参数会和 skill_id 一起发送给 ROS 层"
    )

    # ==================== 基本信息 ====================

    skill_type: SkillType                            # Skill 类型枚举
    name: str                                        # Skill 名称
    name_cn: str                                     # 中文名称
    reusability: SkillReusability                    # 复用性级别
    description: str                                 # 职能描述

    # 核心技术
    core_technology: List[str] = Field(default_factory=list)  # 核心技术列表

    # 参数来源说明 (Brain 层如何获取这些参数)
    param_sources: Dict[str, str] = Field(default_factory=dict)  # 参数名 -> 来源说明

    # 备注
    notes: List[str] = Field(default_factory=list)  # 注意事项

    # ==================== LLM 编排专用字段 ====================
    # 当模板置信度低时，LLM 需要阅读这些描述来进行智能编排

    # 前置条件 (什么情况下可以执行这个 skill)
    preconditions: List[str] = Field(default_factory=list)

    # 后置效果 (执行完这个 skill 后会产生什么效果)
    postconditions: List[str] = Field(default_factory=list)

    # 典型前置 skill (通常在哪些 skill 之后执行)
    typical_predecessors: List[SkillType] = Field(default_factory=list)

    # 典型后置 skill (通常在哪些 skill 之前执行)
    typical_successors: List[SkillType] = Field(default_factory=list)

    # 互斥 skill (不能与哪些 skill 同时或连续执行)
    mutually_exclusive: List[SkillType] = Field(default_factory=list)

    # 能力限制描述 (机器人当前能力的限制)
    capability_limits: List[str] = Field(default_factory=list)

    # LLM 编排提示 (给 LLM 的编排建议)
    llm_hints: str = ""

    def to_ros_config(self, bound_params: Dict[str, Any]) -> Dict[str, Any]:
        """生成发送给 ROS 层的配置

        Args:
            bound_params: 已绑定实际值的参数字典

        Returns:
            {"skill_id": int, "params": {...}}
        """
        return {
            "skill_id": self.skill_id,
            "params": bound_params,
        }

    def to_llm_prompt(self) -> str:
        """生成供 LLM 阅读的 Skill 描述文本"""
        lines = [
            f"## {self.skill_id}. {self.name} ({self.name_cn})",
            f"- 复用性: {self.reusability.value}",
            f"- 职能: {self.description}",
        ]

        if self.core_technology:
            lines.append(f"- 核心技术: {', '.join(self.core_technology)}")

        if self.ros_config_params:
            lines.append("- 输入参数:")
            for param, desc in self.ros_config_params.items():
                lines.append(f"  - {param}: {desc}")

        if self.preconditions:
            lines.append("- 前置条件:")
            for cond in self.preconditions:
                lines.append(f"  - {cond}")

        if self.postconditions:
            lines.append("- 执行效果:")
            for effect in self.postconditions:
                lines.append(f"  - {effect}")

        if self.typical_predecessors:
            pred_names = [s.value for s in self.typical_predecessors]
            lines.append(f"- 通常前置: {', '.join(pred_names)}")

        if self.typical_successors:
            succ_names = [s.value for s in self.typical_successors]
            lines.append(f"- 通常后置: {', '.join(succ_names)}")

        if self.capability_limits:
            lines.append("- 能力限制:")
            for limit in self.capability_limits:
                lines.append(f"  - {limit}")

        if self.llm_hints:
            lines.append(f"- 编排提示: {self.llm_hints}")

        return "\n".join(lines)


# ==================== Skill 元数据库 ====================

SKILL_METADATA: Dict[SkillType, SkillMetadata] = {
    # ═══════════════════════════════════════════════════════════════
    # 1. NAV - 导航 (高度复用)
    # ═══════════════════════════════════════════════════════════════
    SkillType.NAV: SkillMetadata(
        skill_id=1,
        skill_type=SkillType.NAV,
        name="Nav",
        name_cn="导航",
        reusability=SkillReusability.HIGH,
        description="基于知识库粗略范围定位，机器人的二维坐标导航",
        core_technology=["SLAM"],
        ros_config_params={
            "target": "来自位置知识库中的 2D 坐标 (x, y)",
        },
        param_sources={
            "target": "位置知识库 (RAG) / 世界模型",
        },
        notes=[
            "当前针对人的定位还是基于工位去定位",
            "坐标来源于预定义的位置知识库",
        ],
        # LLM 编排字段
        preconditions=[
            "目标位置在知识库中存在",
            "路径可达 (无永久障碍物)",
        ],
        postconditions=[
            "机器人到达目标位置附近 (粗略定位)",
            "可以开始精确定位或交互",
        ],
        typical_predecessors=[],  # 通常是序列起点
        typical_successors=[SkillType.LOCALIZE, SkillType.TALK, SkillType.SCAN],
        capability_limits=[
            "只能导航到预定义的位置点",
            "人的位置基于工位，不支持动态追踪",
        ],
        llm_hints="Nav 是大多数任务的起点，用于将机器人移动到目标区域。如果需要操作物体，Nav 后通常接 Localize。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 2. LOCALIZE - 精确定位 (高度复用)
    # ═══════════════════════════════════════════════════════════════
    SkillType.LOCALIZE: SkillMetadata(
        skill_id=2,
        skill_type=SkillType.LOCALIZE,
        name="Localize",
        name_cn="精确定位",
        reusability=SkillReusability.HIGH,
        description="用于定位物体精确 (x, y, z) 坐标，会边定位边调整位姿",
        core_technology=["VLM", "Prompt 推理定位"],
        ros_config_params={
            # 1. 实体识别——语义参数
            "entity": "目标物体的语义描述 (如 '红色杯子', '蓝色文件夹')",
            # 2. RAG 物体高度
            "object_height": "物体高度 (米), 用于 3D 定位计算",
            # 3. 给 VLM 的配置文件内容
            "vlm_config": "VLM 配置, 包含 prompt 模板和识别参数",
            # 4. 后续 skill 上下文 (用于前置触发)
            "successor_context": "后续 skill 类型, 用于调整定位策略 (如 grasp/release/verify)",
        },
        param_sources={
            "entity": "L0/L1 意图解析 -> 主谓宾分割 -> 宾语实体",
            "object_height": "RAG 物体知识库查询",
            "vlm_config": "基于意图'主谓宾'层次分割动态生成 prompt",
            "successor_context": "从 SkillDAG 中获取后续 skill 类型",
        },
        notes=[
            "需要参考后续的 skills 来做前置触发 (如 Grasp 需要更精确的 BBox)",
            "VLM prompt 配置基于意图的主谓宾层次分割",
            "不同后续 skill 对定位精度要求不同",
        ],
        # LLM 编排字段
        preconditions=[
            "机器人已到达目标区域 (Nav 完成)",
            "目标物体在视野范围内",
        ],
        postconditions=[
            "获得物体精确 3D 坐标 (x, y, z)",
            "输出 BBox 供后续 Grasp 使用",
        ],
        typical_predecessors=[SkillType.NAV],
        typical_successors=[SkillType.GRASP],
        capability_limits=[
            "需要物体在相机视野内",
            "依赖 VLM 识别准确性",
        ],
        llm_hints="Localize 必须在 Nav 之后执行。它的输出 (BBox) 是 Grasp 的必要输入。如果要抓取物体，必须先 Localize。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 3. GRASP - 抓取 (高度复用)
    # ═══════════════════════════════════════════════════════════════
    SkillType.GRASP: SkillMetadata(
        skill_id=3,
        skill_type=SkillType.GRASP,
        name="Grasp",
        name_cn="抓取",
        reusability=SkillReusability.HIGH,
        description="基于 VLM BBox 的精准坐标，实现抓取",
        core_technology=["强化学习", "BBox 坐标抓取"],
        ros_config_params={
            "object_policy": "为不同物体配置的抓取策略 (policy)",
            "bbox": "VLM 输出的 BBox 坐标 (由 LOCALIZE 传递)",
        },
        param_sources={
            "object_policy": "物体策略配置库",
            "bbox": "LOCALIZE skill 的输出结果",
        },
        notes=[
            "不同物体需要配置不同的 policy",
            "bbox 坐标由前置 LOCALIZE skill 提供",
        ],
        # LLM 编排字段
        preconditions=[
            "Localize 已完成，BBox 可用",
            "夹爪为空 (未持有物体)",
            "物体可达且可抓取",
        ],
        postconditions=[
            "机器人夹爪持有目标物体",
            "可以进行搬运或放置",
        ],
        typical_predecessors=[SkillType.LOCALIZE],
        typical_successors=[SkillType.NAV, SkillType.RELEASE],
        mutually_exclusive=[SkillType.RELEASE],  # 不能同时抓取和放置
        capability_limits=[
            "物体重量有限制",
            "需要合适的 policy 配置",
        ],
        llm_hints="Grasp 必须在 Localize 之后。抓取后通常需要 Nav 到目的地，然后 Release。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 4. TALK - 语音交互 (高度复用)
    # ═══════════════════════════════════════════════════════════════
    SkillType.TALK: SkillMetadata(
        skill_id=4,
        skill_type=SkillType.TALK,
        name="Talk",
        name_cn="语音交互",
        reusability=SkillReusability.HIGH,
        description="用于机器人与人交互的模块，传递基于任务需求触发的内容",
        core_technology=["TTS", "LLM QA"],
        ros_config_params={
            "template_id": "固定任务的语言模板序号",
            "dynamic_template": "动态任务的实时语言模板 (流式传输)",
        },
        param_sources={
            "template_id": "预定义语音模板库",
            "dynamic_template": "LLM 实时生成",
        },
        notes=[
            "支持固定模板和动态生成两种模式",
            "动态模板支持流式传输",
        ],
        # LLM 编排字段
        preconditions=[
            "机器人已到达交互对象附近",
        ],
        postconditions=[
            "完成语音播报或对话",
            "人已收到通知/信息",
        ],
        typical_predecessors=[SkillType.NAV],
        typical_successors=[SkillType.NAV, SkillType.RELEASE, SkillType.WAIT],
        capability_limits=[
            "需要人在听觉范围内",
        ],
        llm_hints="Talk 用于通知、引导、确认等场景。交付物品前用 Talk 通知接收者；引导任务中用 Talk 说'请跟我来'。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 5. RELEASE - 放置 (高度复用)
    # ═══════════════════════════════════════════════════════════════
    SkillType.RELEASE: SkillMetadata(
        skill_id=5,
        skill_type=SkillType.RELEASE,
        name="Release",
        name_cn="放置",
        reusability=SkillReusability.HIGH,
        description="放置物体，稳稳放置即可",
        core_technology=["强化学习"],
        ros_config_params={
            "bbox": "VLM BBox 目标位置 (可选)",
        },
        param_sources={
            "bbox": "上下文传递 / LOCALIZE 结果",
        },
        notes=[
            "当前能力不具备直接交到人手上的能力",
            "采用稳稳放置的策略",
        ],
        # LLM 编排字段
        preconditions=[
            "夹爪持有物体 (Grasp 已完成)",
            "已到达放置位置",
        ],
        postconditions=[
            "物体已放置在目标位置",
            "夹爪为空",
        ],
        typical_predecessors=[SkillType.NAV, SkillType.TALK],
        typical_successors=[],  # 通常是序列终点
        mutually_exclusive=[SkillType.GRASP],
        capability_limits=[
            "不能直接交到人手上",
            "只能放置在平面上",
        ],
        llm_hints="Release 是搬运/交付任务的终点。交付给人时，先 Talk 通知，再 Release 放在旁边。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 6. TURN_OFF_LIGHT - 关灯 (流程化)
    # ═══════════════════════════════════════════════════════════════
    SkillType.TURN_OFF_LIGHT: SkillMetadata(
        skill_id=6,
        skill_type=SkillType.TURN_OFF_LIGHT,
        name="TurnOffLight",
        name_cn="关灯",
        reusability=SkillReusability.PROCESS,
        description="关灯流程，直接应用基于蚂蚁的规划",
        core_technology=["蚂蚁规划", "BBox", "TCP"],
        ros_config_params={
            "switch_id": "开关标识",
            "bbox": "开关 BBox 坐标",
            "tcp_config": "TCP 配置",
        },
        param_sources={
            "switch_id": "知识库 / 意图解析",
            "bbox": "VLM 定位",
            "tcp_config": "预定义配置",
        },
        notes=[
            "流程化技能，固定执行流程",
        ],
        # LLM 编排字段
        preconditions=[
            "开关位置已知",
        ],
        postconditions=[
            "灯已关闭",
        ],
        typical_predecessors=[],  # 独立流程
        typical_successors=[],
        capability_limits=[
            "只支持预定义的开关类型",
        ],
        llm_hints="TurnOffLight 是独立的流程化技能，内部包含导航、定位、操作等步骤，不需要额外编排。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 7. RETURN_CHARGE - 回充电桩 (流程化)
    # ═══════════════════════════════════════════════════════════════
    SkillType.RETURN_CHARGE: SkillMetadata(
        skill_id=7,
        skill_type=SkillType.RETURN_CHARGE,
        name="ReturnCharge",
        name_cn="回充电桩",
        reusability=SkillReusability.PROCESS,
        description="回充电桩流程",
        core_technology=["导航", "对接"],
        ros_config_params={},
        param_sources={},
        notes=[
            "流程化技能，无需额外参数",
            "充电桩位置预定义",
        ],
        # LLM 编排字段
        preconditions=[
            "充电桩位置已知",
            "路径可达",
        ],
        postconditions=[
            "机器人已对接充电桩",
            "开始充电",
        ],
        typical_predecessors=[],
        typical_successors=[],
        capability_limits=[],
        llm_hints="ReturnCharge 是独立的流程化技能，通常作为任务结束后的收尾动作。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 8. SCAN - 扫描 (扩展)
    # ═══════════════════════════════════════════════════════════════
    SkillType.SCAN: SkillMetadata(
        skill_id=8,
        skill_type=SkillType.SCAN,
        name="Scan",
        name_cn="扫描",
        reusability=SkillReusability.EXTENDED,
        description="扫描区域，可由 LOCALIZE 扩展",
        core_technology=["VLM", "区域扫描"],
        ros_config_params={
            "area": "扫描区域标识",
        },
        param_sources={
            "area": "知识库 / 意图解析",
        },
        notes=[
            "扩展能力，可基于 LOCALIZE 实现",
        ],
        # LLM 编排字段
        preconditions=[
            "机器人已到达扫描区域",
        ],
        postconditions=[
            "完成区域扫描",
            "获得区域内物体/状态信息",
        ],
        typical_predecessors=[SkillType.NAV],
        typical_successors=[],
        capability_limits=[
            "扫描范围受相机视野限制",
        ],
        llm_hints="Scan 用于巡检、盘点等需要观察区域的任务。通常在 Nav 到达后执行。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 9. WAIT - 等待 (扩展)
    # ═══════════════════════════════════════════════════════════════
    SkillType.WAIT: SkillMetadata(
        skill_id=9,
        skill_type=SkillType.WAIT,
        name="Wait",
        name_cn="等待",
        reusability=SkillReusability.EXTENDED,
        description="等待指定时间或条件",
        core_technology=[],
        ros_config_params={
            "duration": "等待时长 (秒)",
        },
        param_sources={
            "duration": "意图解析 / 默认值",
        },
        notes=[],
        # LLM 编排字段
        preconditions=[],
        postconditions=[
            "等待时间结束",
        ],
        typical_predecessors=[SkillType.NAV, SkillType.TALK],
        typical_successors=[],
        capability_limits=[],
        llm_hints="Wait 用于待命、等待人响应等场景。可以在 Nav 到达后等待，或在 Talk 后等待人的反应。",
    ),

    # ═══════════════════════════════════════════════════════════════
    # 10. VERIFY - 验证 (扩展)
    # ═══════════════════════════════════════════════════════════════
    SkillType.VERIFY: SkillMetadata(
        skill_id=10,
        skill_type=SkillType.VERIFY,
        name="Verify",
        name_cn="验证",
        reusability=SkillReusability.EXTENDED,
        description="验证/确认目标状态",
        core_technology=["VLM", "状态检测"],
        ros_config_params={
            "target": "验证目标",
        },
        param_sources={
            "target": "意图解析",
        },
        notes=[],
        # LLM 编排字段
        preconditions=[
            "验证目标在视野内",
        ],
        postconditions=[
            "获得目标状态确认结果",
        ],
        typical_predecessors=[SkillType.NAV, SkillType.RELEASE],
        typical_successors=[SkillType.TALK],
        capability_limits=[
            "依赖 VLM 识别准确性",
        ],
        llm_hints="Verify 用于确认任务结果，如确认物品已放置、确认开关状态等。可在 Release 后验证放置结果。",
    ),
}


def get_skill_metadata(skill_type: SkillType) -> Optional[SkillMetadata]:
    """获取指定 Skill 类型的元数据"""
    return SKILL_METADATA.get(skill_type)


def get_all_skill_metadata() -> Dict[SkillType, SkillMetadata]:
    """获取所有 Skill 元数据"""
    return SKILL_METADATA


def get_skills_by_reusability(reusability: SkillReusability) -> List[SkillMetadata]:
    """按复用性级别获取 Skill 列表"""
    return [m for m in SKILL_METADATA.values() if m.reusability == reusability]


def generate_llm_skill_prompt(include_extended: bool = False) -> str:
    """生成供 LLM 编排时阅读的完整 Skill 描述

    Args:
        include_extended: 是否包含扩展类 Skill (默认不包含)

    Returns:
        格式化的 Skill 描述文本，供 LLM 阅读
    """
    lines = [
        "# 可用 Skill 列表",
        "",
        "以下是机器人可执行的所有 Skill，请根据任务需求选择合适的 Skill 进行编排。",
        "",
        "## 高度复用 Skills (通用原子能力)",
        "",
    ]

    # 高度复用 Skills
    for metadata in SKILL_METADATA.values():
        if metadata.reusability == SkillReusability.HIGH:
            lines.append(metadata.to_llm_prompt())
            lines.append("")

    # 流程化 Skills
    lines.append("## 流程化 Skills (特定场景固定流程)")
    lines.append("")
    for metadata in SKILL_METADATA.values():
        if metadata.reusability == SkillReusability.PROCESS:
            lines.append(metadata.to_llm_prompt())
            lines.append("")

    # 扩展 Skills (可选)
    if include_extended:
        lines.append("## 扩展 Skills (未来能力)")
        lines.append("")
        for metadata in SKILL_METADATA.values():
            if metadata.reusability == SkillReusability.EXTENDED:
                lines.append(metadata.to_llm_prompt())
                lines.append("")

    # 编排规则
    lines.extend([
        "## 编排规则",
        "",
        "1. **依赖关系**: 必须遵守 Skill 的前置条件，如 Grasp 必须在 Localize 之后",
        "2. **数据流**: 注意 Skill 之间的数据传递，如 Localize 输出 BBox 供 Grasp 使用",
        "3. **能力限制**: 注意机器人当前能力的限制，如不能直接交到人手上",
        "4. **流程化 Skill**: 流程化 Skill 是独立的，内部已包含完整流程",
        "",
    ])

    return "\n".join(lines)


def get_skill_dependency_graph() -> Dict[SkillType, Dict[str, List[SkillType]]]:
    """获取 Skill 依赖关系图

    Returns:
        {skill_type: {"predecessors": [...], "successors": [...], "exclusive": [...]}}
    """
    graph = {}
    for skill_type, metadata in SKILL_METADATA.items():
        graph[skill_type] = {
            "predecessors": metadata.typical_predecessors,
            "successors": metadata.typical_successors,
            "exclusive": metadata.mutually_exclusive,
        }
    return graph


class SkillTemplateStep(BaseModel):
    """模板中的单个 Skill 步骤"""
    skill_type: SkillType
    params: Dict[str, str] = Field(default_factory=dict)  # 参数占位符映射


class SkillTemplate(BaseModel):
    """Skill 模板定义"""
    name: str                                       # 模板名称
    skills: List[SkillTemplateStep]                 # Skill 步骤列表
    dependencies: List[str] = Field(default_factory=list)  # 依赖关系 (如 "S1→S2")
    confidence: float = 0.9                         # 模板置信度
    conditions: List[str] = Field(default_factory=list)    # 适用条件描述
    description: str = ""                           # 模板描述


# ==================== 预定义模板库 (基于实际机器人能力) ====================

SKILL_TEMPLATES: Dict[TaskType, List[SkillTemplate]] = {
    # ═══════════════════════════════════════════════════════════════
    # DELIVERY: 商品交付 (把X拿给Y)
    # 流程: 导航到物品区域 → 精确定位 → 抓取 → 导航到人 → 通知 → 放置
    # ═══════════════════════════════════════════════════════════════
    TaskType.DELIVERY: [
        SkillTemplate(
            name="standard_delivery",
            description="标准交付流程：导航到物品 → 定位 → 抓取 → 导航到接收者 → 通知 → 定位放置面 → 放置",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$item_area"}),
                SkillTemplateStep(skill_type=SkillType.LOCALIZE, params={
                    "entity": "$item",                    # 语义参数
                    "object_height": "$item_height",      # RAG 物体高度
                    "vlm_config": "$vlm_config",          # VLM 配置
                    "successor_context": "grasp",         # 后续是抓取，需要精确 BBox
                }),
                SkillTemplateStep(skill_type=SkillType.GRASP, params={"object_policy": "$item_policy"}),
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$recipient_workstation"}),
                SkillTemplateStep(skill_type=SkillType.TALK, params={"template_id": "1"}),  # "请接收物品"
                SkillTemplateStep(skill_type=SkillType.LOCALIZE, params={
                    "entity": "$release_surface",         # 放置面 (如 "桌面空白区域")
                    "vlm_config": "$vlm_release_config",  # VLM 扫描空白放置区域
                    "successor_context": "release",       # 后续是放置，扫描可放置的空白区域
                }),
                SkillTemplateStep(skill_type=SkillType.RELEASE, params={}),
            ],
            dependencies=["S1→S2", "S2→S3", "S3→S4", "S4→S5", "S5→S6", "S6→S7"],
            confidence=0.9,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # TRANSPORT: 商品搬运 (把X从A搬到B)
    # 流程: 导航到物品 → 定位 → 抓取 → 导航到目的地 → 放置
    # ═══════════════════════════════════════════════════════════════
    TaskType.TRANSPORT: [
        SkillTemplate(
            name="standard_transport",
            description="标准搬运流程：导航到物品 → 定位 → 抓取 → 导航到目的地 → 定位放置面 → 放置",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$item_area"}),
                SkillTemplateStep(skill_type=SkillType.LOCALIZE, params={
                    "entity": "$item",
                    "object_height": "$item_height",
                    "vlm_config": "$vlm_config",
                    "successor_context": "grasp",
                }),
                SkillTemplateStep(skill_type=SkillType.GRASP, params={"object_policy": "$item_policy"}),
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$destination"}),
                SkillTemplateStep(skill_type=SkillType.LOCALIZE, params={
                    "entity": "$release_surface",
                    "vlm_config": "$vlm_release_config",
                    "successor_context": "release",       # 扫描可放置的空白区域
                }),
                SkillTemplateStep(skill_type=SkillType.RELEASE, params={}),
            ],
            dependencies=["S1→S2", "S2→S3", "S3→S4", "S4→S5", "S5→S6"],
            confidence=0.9,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # SWITCH_CONTROL: 开关控制 (关灯/开灯)
    # 流程: 执行关灯流程 (蚂蚁规划 + TCP)
    # ═══════════════════════════════════════════════════════════════
    TaskType.SWITCH_CONTROL: [
        SkillTemplate(
            name="turn_off_light",
            description="关灯流程",
            skills=[
                SkillTemplateStep(skill_type=SkillType.TURN_OFF_LIGHT, params={"switch_id": "$switch"}),
            ],
            dependencies=[],
            confidence=0.95,
            conditions=["action == '关灯'"],
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # CHARGE: 回充电桩
    # 流程: 执行回充电桩流程
    # ═══════════════════════════════════════════════════════════════
    TaskType.CHARGE: [
        SkillTemplate(
            name="return_to_charge",
            description="回充电桩流程",
            skills=[
                SkillTemplateStep(skill_type=SkillType.RETURN_CHARGE, params={}),
            ],
            dependencies=[],
            confidence=0.95,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # NOTIFY: 通知/告知某人
    # 流程: 导航到人 → 语音通知
    # ═══════════════════════════════════════════════════════════════
    TaskType.NOTIFY: [
        SkillTemplate(
            name="notify_person",
            description="通知流程：导航到人 → 语音通知",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$person_workstation"}),
                SkillTemplateStep(skill_type=SkillType.TALK, params={"dynamic_template": "$message"}),
            ],
            dependencies=["S1→S2"],
            confidence=0.9,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # STANDBY: 等待待命 (在X等待)
    # 流程: 导航到位置 → 等待
    # ═══════════════════════════════════════════════════════════════
    TaskType.STANDBY: [
        SkillTemplate(
            name="standard_standby",
            description="标准待命流程：导航到位置 → 等待",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$location"}),
                SkillTemplateStep(skill_type=SkillType.WAIT, params={"duration": "$duration"}),
            ],
            dependencies=["S1→S2"],
            confidence=0.95,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # INVENTORY: 库存盘点 (检查/盘点X)
    # 流程: 导航到区域 → 扫描
    # ═══════════════════════════════════════════════════════════════
    TaskType.INVENTORY: [
        SkillTemplate(
            name="standard_inventory",
            description="标准盘点流程：导航到区域 → 扫描定位",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$area"}),
                SkillTemplateStep(skill_type=SkillType.LOCALIZE, params={"entity": "$target"}),
            ],
            dependencies=["S1→S2"],
            confidence=0.85,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # GUIDE: 顾客引导 (带Y去X)
    # 流程: 导航到人 → 通知 → 导航到目的地 → 通知到达
    # ═══════════════════════════════════════════════════════════════
    TaskType.GUIDE: [
        SkillTemplate(
            name="standard_guide",
            description="标准引导流程：导航到人 → 通知 → 导航到目的地 → 通知到达",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$person_workstation"}),
                SkillTemplateStep(skill_type=SkillType.TALK, params={"template_id": "2"}),  # "请跟我来"
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$destination"}),
                SkillTemplateStep(skill_type=SkillType.TALK, params={"template_id": "3"}),  # "已到达目的地"
            ],
            dependencies=["S1→S2", "S2→S3", "S3→S4"],
            confidence=0.85,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # PATROL: 安全巡检 (巡视X)
    # 流程: 导航到区域 → 扫描
    # ═══════════════════════════════════════════════════════════════
    TaskType.PATROL: [
        SkillTemplate(
            name="standard_patrol",
            description="标准巡检流程：导航到区域 → 扫描",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$area"}),
                SkillTemplateStep(skill_type=SkillType.SCAN, params={"area": "$area"}),
            ],
            dependencies=["S1→S2"],
            confidence=0.85,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # NAVIGATE: 简单导航 (去X/前往X)
    # 流程: 导航到目标位置
    # ═══════════════════════════════════════════════════════════════
    TaskType.NAVIGATE: [
        SkillTemplate(
            name="simple_navigation",
            description="简单导航流程：直接导航到目标位置",
            skills=[
                SkillTemplateStep(skill_type=SkillType.NAV, params={"target": "$location"}),
            ],
            dependencies=[],
            confidence=0.95,
            conditions=[],
        ),
    ],
}


class SkillTemplateLibrary:
    """Skill 模板库管理器"""

    def __init__(self):
        self.templates = SKILL_TEMPLATES

    def get_templates(self, task_type: TaskType) -> List[SkillTemplate]:
        """获取指定 Task 类型的所有模板"""
        return self.templates.get(task_type, [])

    def get_best_template(self, task_type: TaskType, conditions: Optional[List[str]] = None) -> Optional[SkillTemplate]:
        """获取最匹配的模板

        Args:
            task_type: Task 类型
            conditions: 当前条件列表 (用于匹配模板的 conditions)

        Returns:
            最匹配的模板，如果没有则返回 None
        """
        templates = self.get_templates(task_type)
        if not templates:
            return None

        # 如果没有指定条件，返回置信度最高的模板
        if not conditions:
            return max(templates, key=lambda t: t.confidence)

        # 根据条件匹配
        best_template = None
        best_score = -1

        for template in templates:
            if not template.conditions:
                # 无条件限制的模板作为默认选项
                score = template.confidence
            else:
                # 计算条件匹配度
                matched = sum(1 for c in template.conditions if c in conditions)
                score = (matched / len(template.conditions)) * template.confidence

            if score > best_score:
                best_score = score
                best_template = template

        return best_template

    def parse_dependencies(self, dep_strings: List[str]) -> List[tuple]:
        """解析依赖关系字符串为元组列表

        Args:
            dep_strings: 依赖关系字符串列表 (如 ["S1→S2", "S2→S3"])

        Returns:
            依赖关系元组列表 (如 [("S1", "S2"), ("S2", "S3")])
        """
        edges = []
        for dep in dep_strings:
            if "→" in dep:
                parts = dep.split("→")
                if len(parts) == 2:
                    edges.append((parts[0].strip(), parts[1].strip()))
        return edges
