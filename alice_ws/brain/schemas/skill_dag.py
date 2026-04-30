# brain/schemas/skill_dag.py
"""Skill DAG 数据结构定义

Skill 是 Task 的细粒度分解，每个 Task 包含一个 Skill DAG。
"""
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Set
from pydantic import BaseModel, Field


class SkillType(str, Enum):
    """预定义的 Skill 类型 (基于实际机器人能力)

    分类:
    - 高度复用 Skills: 通用原子能力，可组合成各种任务
    - 流程化 Skills: 特定场景的固定流程
    """

    # ═══════════════════════════════════════════════════════════════
    # 高度复用 Skills (通用原子能力)
    # ═══════════════════════════════════════════════════════════════

    # 移动类
    NAV = "nav"                     # 基于知识库二维坐标导航 (SLAM)
                                   # 输入: 位置知识库中的 2D 坐标 (x, y)
                                   # 注: 人的定位基于工位

    # 感知类
    LOCALIZE = "localize"          # VLM 精确定位物体 (x, y, z)
                                   # 输入: 实体语义参数, RAG 物体高度, VLM 配置
                                   # 技术: VLM + Prompt 推理定位

    # 操作类
    GRASP = "grasp"                # 基于 VLM BBox 抓取物体
                                   # 输入: VLM BBox 坐标, 物体 policy 配置
                                   # 技术: 强化学习

    RELEASE = "release"            # 放置物体 (稳稳放下)
                                   # 输入: VLM BBox 目标位置
                                   # 技术: 强化学习
                                   # 注: 当前不具备直接交到人手上的能力

    # 交互类
    TALK = "talk"                  # 人机语音交互
                                   # 输入: 固定任务语言模板序号 / 动态实时语言模板
                                   # 技术: TTS + LLM QA

    # ═══════════════════════════════════════════════════════════════
    # 流程化 Skills (特定场景固定流程)
    # ═══════════════════════════════════════════════════════════════

    TURN_OFF_LIGHT = "turn_off_light"  # 关灯流程
                                        # 技术: 蚂蚁规划 + BBox + TCP

    RETURN_CHARGE = "return_charge"    # 回充电桩
                                        # 技术: 导航

    # ═══════════════════════════════════════════════════════════════
    # 扩展 Skills (未来能力)
    # ═══════════════════════════════════════════════════════════════

    SCAN = "scan"                  # 扫描区域 (可由 LOCALIZE 扩展)
    WAIT = "wait"                  # 等待
    VERIFY = "verify"              # 验证/确认


# ═══════════════════════════════════════════════════════════════════════════
# Skill 参数配置
# ═══════════════════════════════════════════════════════════════════════════

# 各 Skill 的必需参数
SKILL_REQUIRED_PARAMS: Dict[SkillType, List[str]] = {
    SkillType.NAV: ["target"],              # 2D 坐标 (x, y)
    SkillType.LOCALIZE: ["entity"],         # 实体语义参数
    SkillType.GRASP: [],                    # bbox 由 LOCALIZE 传递
    SkillType.RELEASE: [],                  # bbox 由上下文传递
    SkillType.TALK: [],                     # template_id 或 dynamic_template 至少一个
    SkillType.TURN_OFF_LIGHT: [],           # 流程化，无必需参数
    SkillType.RETURN_CHARGE: [],            # 流程化，无必需参数
    SkillType.SCAN: ["area"],
    SkillType.WAIT: [],
    SkillType.VERIFY: ["target"],
}

# 各 Skill 的可选参数
SKILL_OPTIONAL_PARAMS: Dict[SkillType, List[str]] = {
    SkillType.NAV: [],
    SkillType.LOCALIZE: ["vlm_config", "object_height"],
    SkillType.GRASP: ["object_policy", "bbox"],
    SkillType.RELEASE: ["bbox"],
    SkillType.TALK: ["template_id", "dynamic_template"],
    SkillType.TURN_OFF_LIGHT: ["switch_id", "bbox", "tcp_config"],
    SkillType.RETURN_CHARGE: [],
    SkillType.SCAN: [],
    SkillType.WAIT: ["duration"],
    SkillType.VERIFY: [],
}

# L2 静态安全约束 (不依赖运行时状态)
SKILL_STATIC_CONSTRAINTS: Dict[SkillType, List[str]] = {
    SkillType.GRASP: [
        "object_weight_limit",     # 物体重量限制 (从世界模型获取)
        "object_graspable",        # 物体可抓取性
    ],
    SkillType.NAV: [
        "destination_valid",       # 目标位置在知识库中有效
    ],
}

# L3 运行时前置条件 (依赖运行时状态，执行前检查)
SKILL_RUNTIME_PRECONDITIONS: Dict[SkillType, List[str]] = {
    SkillType.GRASP: [
        "gripper_empty",           # 夹爪必须为空
        "object_reachable",        # 物体可达
        "bbox_available",          # LOCALIZE 结果可用
    ],
    SkillType.RELEASE: [
        "gripper_holding",         # 夹爪必须持有物体
        "destination_clear",       # 目标位置无障碍
    ],
    SkillType.NAV: [
        "path_exists",             # 路径可达 (动态障碍物)
    ],
    SkillType.LOCALIZE: [
        "robot_at_target_area",    # 机器人已到达目标区域
    ],
}


class SkillStatus(str, Enum):
    """Skill 执行状态"""
    PENDING = "pending"         # 等待执行
    READY = "ready"             # 依赖已满足，可执行
    RUNNING = "running"         # 正在执行
    COMPLETED = "completed"     # 执行完成
    FAILED = "failed"           # 执行失败
    SKIPPED = "skipped"         # 跳过
    RETRYING = "retrying"       # Skill 级重试中


class SkillNode(BaseModel):
    """Skill DAG 中的单个节点"""
    skill_id: str                                   # 唯一标识 (如 "S1", "S2")
    skill_type: SkillType                           # Skill 类型

    # 参数
    params: Dict[str, Any] = Field(default_factory=dict)  # Skill 参数 (如 target_id, position)

    # DAG 依赖
    dependencies: List[str] = Field(default_factory=list)  # 前置 Skill ID 列表

    # 执行状态
    status: SkillStatus = SkillStatus.PENDING
    retry_count: int = 0                            # 当前重试次数
    max_retries: int = 2                            # 最大重试次数
    error_msg: Optional[str] = None
    result: Optional[Dict[str, Any]] = None

    # 元信息
    estimated_duration: Optional[float] = None      # 预估执行时间 (秒)
    preconditions: List[str] = Field(default_factory=list)  # 前置条件描述


class SkillDAG(BaseModel):
    """Skill 级别的有向无环图"""
    task_id: str                                    # 所属 Task ID
    nodes: Dict[str, SkillNode] = Field(default_factory=dict)  # {skill_id: SkillNode}
    edges: List[Tuple[str, str]] = Field(default_factory=list)  # [(from_id, to_id)]

    # 构建信息
    template_used: Optional[str] = None             # 使用的模板名称
    llm_adjusted: bool = False                      # 是否经过 LLM 调整
    confidence: float = 0.0                         # 构建置信度

    # ==================== 验证方法 ====================

    def validate_structure(self) -> Tuple[bool, List[str]]:
        """验证 DAG 结构合法性，返回 (是否合法, 错误列表)"""
        errors = []

        # 1. 检查依赖节点是否存在
        for skill_id, node in self.nodes.items():
            for dep_id in node.dependencies:
                if dep_id not in self.nodes:
                    errors.append(f"Skill {skill_id} 依赖不存在的 Skill {dep_id}")

        # 2. 检查是否有环
        if self._has_cycle():
            errors.append("Skill DAG 中存在循环依赖")

        # 3. 检查边与依赖一致性
        edge_set = set(self.edges)
        for skill_id, node in self.nodes.items():
            for dep_id in node.dependencies:
                if (dep_id, skill_id) not in edge_set:
                    errors.append(f"边 ({dep_id}, {skill_id}) 缺失")

        return len(errors) == 0, errors

    def _has_cycle(self) -> bool:
        """检测 DAG 中是否存在环"""
        visited = set()
        rec_stack = set()

        def dfs(node_id: str) -> bool:
            visited.add(node_id)
            rec_stack.add(node_id)

            node = self.nodes.get(node_id)
            if node:
                for other_id, other_node in self.nodes.items():
                    if node_id in other_node.dependencies:
                        if other_id not in visited:
                            if dfs(other_id):
                                return True
                        elif other_id in rec_stack:
                            return True

            rec_stack.remove(node_id)
            return False

        for node_id in self.nodes:
            if node_id not in visited:
                if dfs(node_id):
                    return True
        return False

    # ==================== 操作方法 ====================

    def add_node(self, node: SkillNode) -> bool:
        """添加节点，返回是否成功"""
        if node.skill_id in self.nodes:
            return False

        for dep_id in node.dependencies:
            if dep_id not in self.nodes:
                return False

        self.nodes[node.skill_id] = node
        for dep_id in node.dependencies:
            self.edges.append((dep_id, node.skill_id))

        return True

    def remove_node(self, skill_id: str) -> bool:
        """删除节点，返回是否成功"""
        if skill_id not in self.nodes:
            return False

        for other_id, other_node in self.nodes.items():
            if skill_id in other_node.dependencies:
                return False

        del self.nodes[skill_id]
        self.edges = [(f, t) for f, t in self.edges if f != skill_id and t != skill_id]
        return True

    # ==================== 执行追踪方法 ====================

    def get_ready_skills(self) -> List[str]:
        """获取所有可执行的 Skill（依赖已完成）"""
        ready = []
        for skill_id, node in self.nodes.items():
            if node.status in [SkillStatus.PENDING, SkillStatus.READY]:
                deps_completed = all(
                    self.nodes[dep_id].status == SkillStatus.COMPLETED
                    for dep_id in node.dependencies
                )
                if deps_completed:
                    ready.append(skill_id)
        return ready

    def mark_running(self, skill_id: str) -> bool:
        """标记 Skill 为运行中"""
        if skill_id not in self.nodes:
            return False
        self.nodes[skill_id].status = SkillStatus.RUNNING
        return True

    def mark_completed(self, skill_id: str, result: Optional[Dict] = None) -> bool:
        """标记 Skill 完成"""
        if skill_id not in self.nodes:
            return False
        node = self.nodes[skill_id]
        node.status = SkillStatus.COMPLETED
        node.result = result
        self._update_ready_status()
        return True

    def mark_failed(self, skill_id: str, error_msg: str) -> bool:
        """标记 Skill 失败"""
        if skill_id not in self.nodes:
            return False
        node = self.nodes[skill_id]
        node.status = SkillStatus.FAILED
        node.error_msg = error_msg
        self._propagate_skip(skill_id)
        return True

    def mark_retrying(self, skill_id: str) -> bool:
        """标记 Skill 为重试中"""
        if skill_id not in self.nodes:
            return False
        node = self.nodes[skill_id]
        node.status = SkillStatus.RETRYING
        node.retry_count += 1
        return True

    def _update_ready_status(self):
        """更新所有可执行 Skill 的状态为 READY"""
        for skill_id in self.get_ready_skills():
            if self.nodes[skill_id].status == SkillStatus.PENDING:
                self.nodes[skill_id].status = SkillStatus.READY

    def _propagate_skip(self, failed_skill_id: str):
        """传播跳过状态到依赖失败 Skill 的后续 Skill"""
        to_skip = set()

        def find_dependents(skill_id: str):
            for other_id, other_node in self.nodes.items():
                if skill_id in other_node.dependencies:
                    if other_node.status in [SkillStatus.PENDING, SkillStatus.READY]:
                        to_skip.add(other_id)
                        find_dependents(other_id)

        find_dependents(failed_skill_id)
        for skill_id in to_skip:
            self.nodes[skill_id].status = SkillStatus.SKIPPED

    def is_completed(self) -> bool:
        """检查 Skill DAG 是否全部完成"""
        return all(
            node.status in [SkillStatus.COMPLETED, SkillStatus.SKIPPED]
            for node in self.nodes.values()
        )

    def has_failed(self) -> bool:
        """检查是否有失败的 Skill"""
        return any(
            node.status == SkillStatus.FAILED
            for node in self.nodes.values()
        )

    def get_progress(self) -> Dict[str, int]:
        """获取执行进度统计"""
        stats = {status.value: 0 for status in SkillStatus}
        for node in self.nodes.values():
            stats[node.status.value] += 1
        stats["total"] = len(self.nodes)
        return stats

    # ==================== 可视化方法 ====================

    def to_ascii(self) -> str:
        """生成 ASCII 格式的 DAG 可视化"""
        if not self.nodes:
            return "(�� Skill DAG)"

        lines = []
        lines.append(f"SkillDAG for Task: {self.task_id}")
        lines.append("=" * 50)

        # 拓扑排序获取层级
        levels = self._topological_levels()

        for level_idx, level_nodes in enumerate(levels):
            lines.append(f"\n层级 {level_idx}:")
            for skill_id in level_nodes:
                node = self.nodes[skill_id]
                status_icon = self._status_icon(node.status)
                deps_str = f" <- [{', '.join(node.dependencies)}]" if node.dependencies else ""
                params_str = f" {node.params}" if node.params else ""
                lines.append(f"  {status_icon} [{skill_id}] {node.skill_type.value}{params_str}{deps_str}")

        return "\n".join(lines)

    def _topological_levels(self) -> List[List[str]]:
        """拓扑排序，返回按层级分组的节点"""
        in_degree = {skill_id: len(node.dependencies) for skill_id, node in self.nodes.items()}
        levels = []
        remaining = set(self.nodes.keys())

        while remaining:
            level = [skill_id for skill_id in remaining if in_degree[skill_id] == 0]
            if not level:
                level = list(remaining)[:1]

            levels.append(level)
            for skill_id in level:
                remaining.discard(skill_id)
                for other_id in remaining:
                    if skill_id in self.nodes[other_id].dependencies:
                        in_degree[other_id] -= 1

        return levels

    def _status_icon(self, status: SkillStatus) -> str:
        """状态图标"""
        icons = {
            SkillStatus.PENDING: "○",
            SkillStatus.READY: "◎",
            SkillStatus.RUNNING: "●",
            SkillStatus.COMPLETED: "✓",
            SkillStatus.FAILED: "✗",
            SkillStatus.SKIPPED: "⊘",
            SkillStatus.RETRYING: "↻",
        }
        return icons.get(status, "?")
