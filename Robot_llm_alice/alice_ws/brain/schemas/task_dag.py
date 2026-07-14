# brain/schemas/task_dag.py
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple, Set, TYPE_CHECKING
from datetime import datetime
from pydantic import BaseModel, Field

if TYPE_CHECKING:
    from brain.schemas.skill_dag import SkillDAG


class TaskType(str, Enum):
    """Task 类型定义 (无人商超场景)"""
    DELIVERY = "DELIVERY"        # 商品交付 (把X拿给Y)
    TRANSPORT = "TRANSPORT"      # 商品搬运 (把X从A搬到B)
    ARRANGE = "ARRANGE"          # 商品整理 (整理X)
    INVENTORY = "INVENTORY"      # 库存盘点 (检查/盘点X)
    MAINTENANCE = "MAINTENANCE"  # 清洁维护 (清理/维护X)
    GUIDE = "GUIDE"              # 顾客引导 (带Y去X)
    PATROL = "PATROL"            # 安全巡检 (巡视X)
    STANDBY = "STANDBY"          # 等待待命 (在X等待)
    # 新增类型
    NAVIGATE = "NAVIGATE"        # 简单导航 (去X/前往X)
    SWITCH_CONTROL = "SWITCH_CONTROL"  # 开关控制 (关灯/开灯)
    CHARGE = "CHARGE"            # 回充电桩
    NOTIFY = "NOTIFY"            # 通知/告知某人


class TaskStatus(str, Enum):
    """任务执行状态"""
    PENDING = "pending"          # 等待执行
    READY = "ready"              # 依赖已满足，可执行
    RUNNING = "running"          # 正在执行
    COMPLETED = "completed"      # 执行完成
    FAILED = "failed"            # 执行失败
    SKIPPED = "skipped"          # 跳过


class TaskNode(BaseModel):
    """Task DAG 中的单个任务节点"""
    task_id: str                              # 唯一标识 (如 "T1", "T2")
    task_type: TaskType                       # 任务类别

    # 主谓宾结构
    subject: str = "robot"                    # 主语 (通常是机器人)
    verb: str                                 # 谓语/动词 (拿给/搬到/整理...)
    objects: Dict[str, Any] = Field(default_factory=dict)  # 宾语/对象参数

    # DAG 依赖
    dependencies: List[str] = Field(default_factory=list)  # 前置任务ID列表

    # 元信息
    raw_text: str = ""                        # 原始自然语言片段
    confidence: float = 0.0                   # 解析置信度

    # 执行状态
    status: TaskStatus = TaskStatus.PENDING   # 当前状态
    error_msg: Optional[str] = None           # 失败时的错误信息
    result: Optional[Dict[str, Any]] = None   # 执行结果

    # L1 层构建的 Skill DAG (新增)
    skill_dag: Optional[Any] = None           # SkillDAG 实例，L1 构建后填充


class TaskDAG(BaseModel):
    """Task 级别的有向无环图"""
    raw_input: str                            # 原始用户输入
    nodes: Dict[str, TaskNode] = Field(default_factory=dict)  # {task_id: TaskNode}
    edges: List[Tuple[str, str]] = Field(default_factory=list)  # [(from_id, to_id)]
    parse_confidence: float = 0.0             # 整体解析置信度

    # ==================== 验证方法 ====================

    def validate_structure(self) -> Tuple[bool, List[str]]:
        """验证 DAG 结构合法性，返回 (是否合法, 错误列表)"""
        errors = []

        # 1. 检查依赖节点是否存在
        for task_id, node in self.nodes.items():
            for dep_id in node.dependencies:
                if dep_id not in self.nodes:
                    errors.append(f"任务 {task_id} 依赖不存在的任务 {dep_id}")

        # 2. 检查是否有环
        if self._has_cycle():
            errors.append("DAG 中存在循环依赖")

        # 3. 检查边与依赖一致性
        edge_set = set(self.edges)
        for task_id, node in self.nodes.items():
            for dep_id in node.dependencies:
                if (dep_id, task_id) not in edge_set:
                    errors.append(f"边 ({dep_id}, {task_id}) 缺失")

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

    def add_node(self, node: TaskNode) -> bool:
        """添加节点，返回是否成功"""
        if node.task_id in self.nodes:
            return False

        for dep_id in node.dependencies:
            if dep_id not in self.nodes:
                return False

        self.nodes[node.task_id] = node
        for dep_id in node.dependencies:
            self.edges.append((dep_id, node.task_id))

        return True

    def remove_node(self, task_id: str) -> bool:
        """删除节点，返回是否成功"""
        if task_id not in self.nodes:
            return False

        for other_id, other_node in self.nodes.items():
            if task_id in other_node.dependencies:
                return False

        del self.nodes[task_id]
        self.edges = [(f, t) for f, t in self.edges if f != task_id and t != task_id]
        return True

    def update_node(self, task_id: str, **kwargs) -> bool:
        """更新节点属性"""
        if task_id not in self.nodes:
            return False

        node = self.nodes[task_id]
        for key, value in kwargs.items():
            if hasattr(node, key):
                setattr(node, key, value)

        if "dependencies" in kwargs:
            self.edges = [(f, t) for f, t in self.edges if t != task_id]
            for dep_id in node.dependencies:
                self.edges.append((dep_id, task_id))

        return True

    def add_dependency(self, task_id: str, dep_id: str) -> bool:
        """添加依赖关系"""
        if task_id not in self.nodes or dep_id not in self.nodes:
            return False

        node = self.nodes[task_id]
        if dep_id in node.dependencies:
            return False

        node.dependencies.append(dep_id)
        self.edges.append((dep_id, task_id))

        if self._has_cycle():
            node.dependencies.remove(dep_id)
            self.edges.remove((dep_id, task_id))
            return False

        return True

    def remove_dependency(self, task_id: str, dep_id: str) -> bool:
        """移除依赖关系"""
        if task_id not in self.nodes:
            return False

        node = self.nodes[task_id]
        if dep_id not in node.dependencies:
            return False

        node.dependencies.remove(dep_id)
        self.edges = [(f, t) for f, t in self.edges if not (f == dep_id and t == task_id)]
        return True

    # ==================== 可视化方法 ====================

    def to_ascii(self) -> str:
        """生成 ASCII 格式的 DAG 可视化"""
        if not self.nodes:
            return "(空 DAG)"

        lines = []
        lines.append(f"TaskDAG: {self.raw_input[:50]}...")
        lines.append("=" * 60)

        # 拓扑排序获取层级
        levels = self._topological_levels()

        for level_idx, level_nodes in enumerate(levels):
            lines.append(f"\n层级 {level_idx}:")
            for task_id in level_nodes:
                node = self.nodes[task_id]
                status_icon = self._status_icon(node.status)
                deps_str = f" <- [{', '.join(node.dependencies)}]" if node.dependencies else ""
                lines.append(f"  {status_icon} [{task_id}] {node.task_type.value}: {node.verb}{deps_str}")

        # 边信息
        if self.edges:
            lines.append("\n依赖关系:")
            for from_id, to_id in self.edges:
                lines.append(f"  {from_id} --> {to_id}")

        return "\n".join(lines)

    def to_mermaid(self) -> str:
        """生成 Mermaid 格式的 DAG 图"""
        lines = ["graph TD"]

        for task_id, node in self.nodes.items():
            style = self._mermaid_style(node.status)
            label = f"{task_id}[{node.task_type.value}: {node.verb}]"
            lines.append(f"    {label}")
            if style:
                lines.append(f"    style {task_id} {style}")

        for from_id, to_id in self.edges:
            lines.append(f"    {from_id} --> {to_id}")

        return "\n".join(lines)

    def _topological_levels(self) -> List[List[str]]:
        """拓扑排序，返回按层级分组的节点"""
        in_degree = {task_id: len(node.dependencies) for task_id, node in self.nodes.items()}
        levels = []
        remaining = set(self.nodes.keys())

        while remaining:
            level = [task_id for task_id in remaining if in_degree[task_id] == 0]
            if not level:
                level = list(remaining)[:1]

            levels.append(level)
            for task_id in level:
                remaining.discard(task_id)
                for other_id in remaining:
                    if task_id in self.nodes[other_id].dependencies:
                        in_degree[other_id] -= 1

        return levels

    def _status_icon(self, status: TaskStatus) -> str:
        """状态图标"""
        icons = {
            TaskStatus.PENDING: "○",
            TaskStatus.READY: "◎",
            TaskStatus.RUNNING: "●",
            TaskStatus.COMPLETED: "✓",
            TaskStatus.FAILED: "✗",
            TaskStatus.SKIPPED: "⊘",
        }
        return icons.get(status, "?")

    def _mermaid_style(self, status: TaskStatus) -> str:
        """Mermaid 样式"""
        styles = {
            TaskStatus.COMPLETED: "fill:#90EE90",
            TaskStatus.FAILED: "fill:#FFB6C1",
            TaskStatus.RUNNING: "fill:#87CEEB",
            TaskStatus.READY: "fill:#FFFACD",
        }
        return styles.get(status, "")

    # ==================== 执行追踪方法 ====================

    def get_ready_tasks(self) -> List[str]:
        """获取所有可执行的任务（依赖已完成）"""
        ready = []
        for task_id, node in self.nodes.items():
            if node.status in [TaskStatus.PENDING, TaskStatus.READY]:
                deps_completed = all(
                    self.nodes[dep_id].status == TaskStatus.COMPLETED
                    for dep_id in node.dependencies
                )
                if deps_completed:
                    ready.append(task_id)
        return ready

    def mark_running(self, task_id: str) -> bool:
        """标记任务为运行中"""
        if task_id not in self.nodes:
            return False
        self.nodes[task_id].status = TaskStatus.RUNNING
        return True

    def mark_completed(self, task_id: str, result: Optional[Dict] = None) -> bool:
        """标记任务完成"""
        if task_id not in self.nodes:
            return False
        node = self.nodes[task_id]
        node.status = TaskStatus.COMPLETED
        node.result = result
        self._update_ready_status()
        return True

    def mark_failed(self, task_id: str, error_msg: str) -> bool:
        """标记任务失败"""
        if task_id not in self.nodes:
            return False
        node = self.nodes[task_id]
        node.status = TaskStatus.FAILED
        node.error_msg = error_msg
        self._propagate_skip(task_id)
        return True

    def _update_ready_status(self):
        """更新所有可执行任务的状态为 READY"""
        for task_id in self.get_ready_tasks():
            if self.nodes[task_id].status == TaskStatus.PENDING:
                self.nodes[task_id].status = TaskStatus.READY

    def _propagate_skip(self, failed_task_id: str):
        """传播跳过状态到依赖失败任务的后续任务"""
        to_skip = set()

        def find_dependents(task_id: str):
            for other_id, other_node in self.nodes.items():
                if task_id in other_node.dependencies:
                    if other_node.status in [TaskStatus.PENDING, TaskStatus.READY]:
                        to_skip.add(other_id)
                        find_dependents(other_id)

        find_dependents(failed_task_id)
        for task_id in to_skip:
            self.nodes[task_id].status = TaskStatus.SKIPPED

    def is_completed(self) -> bool:
        """检查 DAG 是否全部完成"""
        return all(
            node.status in [TaskStatus.COMPLETED, TaskStatus.SKIPPED]
            for node in self.nodes.values()
        )

    def get_progress(self) -> Dict[str, int]:
        """获取执行进度统计"""
        stats = {status.value: 0 for status in TaskStatus}
        for node in self.nodes.values():
            stats[node.status.value] += 1
        stats["total"] = len(self.nodes)
        return stats

    # ==================== Replan 支持方法 ====================

    def get_failed_subgraph(self) -> "TaskDAG":
        """提取失败任务及其所有后续任务组成的子图（用于 replan）"""
        failed_ids = {
            task_id for task_id, node in self.nodes.items()
            if node.status in [TaskStatus.FAILED, TaskStatus.SKIPPED]
        }
        return self._extract_subgraph(failed_ids)

    def get_downstream_tasks(self, task_id: str) -> Set[str]:
        """获取指定任务的所有下游任务（直接和间接依赖它的任务）"""
        downstream = set()

        def find_downstream(tid: str):
            for other_id, other_node in self.nodes.items():
                if tid in other_node.dependencies and other_id not in downstream:
                    downstream.add(other_id)
                    find_downstream(other_id)

        find_downstream(task_id)
        return downstream

    def get_upstream_tasks(self, task_id: str) -> Set[str]:
        """获取指定任务的所有上游任务（它直接和间接依赖的任务）"""
        upstream = set()

        def find_upstream(tid: str):
            node = self.nodes.get(tid)
            if node:
                for dep_id in node.dependencies:
                    if dep_id not in upstream:
                        upstream.add(dep_id)
                        find_upstream(dep_id)

        find_upstream(task_id)
        return upstream

    def _extract_subgraph(self, task_ids: Set[str]) -> "TaskDAG":
        """提取指定任务ID集合组成的子图"""
        sub_nodes = {tid: self.nodes[tid].model_copy(deep=True) for tid in task_ids if tid in self.nodes}

        # 过滤依赖：只保留子图内的依赖
        for node in sub_nodes.values():
            node.dependencies = [d for d in node.dependencies if d in task_ids]

        sub_edges = [(f, t) for f, t in self.edges if f in task_ids and t in task_ids]

        return TaskDAG(
            raw_input=f"[subgraph of: {self.raw_input[:30]}...]",
            nodes=sub_nodes,
            edges=sub_edges,
            parse_confidence=self.parse_confidence
        )

    def extract_subgraph_from(self, start_task_id: str) -> "TaskDAG":
        """从指定任务开始，提取它及其所有下游任务组成的子图"""
        if start_task_id not in self.nodes:
            return TaskDAG(raw_input="", nodes={}, edges=[])

        task_ids = {start_task_id} | self.get_downstream_tasks(start_task_id)
        return self._extract_subgraph(task_ids)

    def replace_subgraph(self, old_task_ids: Set[str], new_dag: "TaskDAG",
                         connect_to: Optional[List[str]] = None) -> bool:
        """
        替换子图：删除旧任务，插入新 DAG

        Args:
            old_task_ids: 要删除的旧任务ID集合
            new_dag: 新的 DAG 子图
            connect_to: 新 DAG 入口节点应该依赖的任务ID列表（可选）

        Returns:
            是否成功
        """
        # 找出旧子图的入口依赖（被删除节点依赖的、但不在删除集合中的节点）
        entry_deps = set()
        for tid in old_task_ids:
            if tid in self.nodes:
                for dep_id in self.nodes[tid].dependencies:
                    if dep_id not in old_task_ids:
                        entry_deps.add(dep_id)

        # 找出旧子图的出口（依赖被删除节点的、但不在删除集合中的节点）
        exit_dependents = set()
        for tid, node in self.nodes.items():
            if tid not in old_task_ids:
                for dep_id in node.dependencies:
                    if dep_id in old_task_ids:
                        exit_dependents.add(tid)

        # 删除旧节点
        for tid in old_task_ids:
            if tid in self.nodes:
                del self.nodes[tid]
        self.edges = [(f, t) for f, t in self.edges
                      if f not in old_task_ids and t not in old_task_ids]

        # 添加新节点
        for tid, node in new_dag.nodes.items():
            new_node = node.model_copy(deep=True)
            # 如果指定了连接点，更新入口节点的依赖
            if connect_to and not new_node.dependencies:
                new_node.dependencies = list(connect_to)
            elif not new_node.dependencies and entry_deps:
                new_node.dependencies = list(entry_deps)
            self.nodes[tid] = new_node

        # 添加新边
        for f, t in new_dag.edges:
            self.edges.append((f, t))

        # 连接入口节点到原有依赖
        new_entry_nodes = [tid for tid, node in new_dag.nodes.items()
                          if not node.dependencies]
        for entry_tid in new_entry_nodes:
            deps = connect_to if connect_to else list(entry_deps)
            for dep_id in deps:
                if dep_id in self.nodes and (dep_id, entry_tid) not in self.edges:
                    self.nodes[entry_tid].dependencies.append(dep_id)
                    self.edges.append((dep_id, entry_tid))

        # 连接出口依赖到新 DAG 的出口节点
        new_exit_nodes = [tid for tid in new_dag.nodes.keys()
                         if not any(tid in n.dependencies for n in new_dag.nodes.values())]
        for exit_tid in exit_dependents:
            if exit_tid in self.nodes:
                # 移除对旧节点的依赖
                self.nodes[exit_tid].dependencies = [
                    d for d in self.nodes[exit_tid].dependencies
                    if d not in old_task_ids
                ]
                # 添加对新出口节点的依赖
                for new_exit in new_exit_nodes:
                    if new_exit not in self.nodes[exit_tid].dependencies:
                        self.nodes[exit_tid].dependencies.append(new_exit)
                        self.edges.append((new_exit, exit_tid))

        return True

    def reset_failed_tasks(self) -> List[str]:
        """重置所有失败和跳过的任务为 PENDING 状态，返回被重置的任务ID列表"""
        reset_ids = []
        for task_id, node in self.nodes.items():
            if node.status in [TaskStatus.FAILED, TaskStatus.SKIPPED]:
                node.status = TaskStatus.PENDING
                node.error_msg = None
                reset_ids.append(task_id)
        self._update_ready_status()
        return reset_ids

    def clone(self) -> "TaskDAG":
        """深拷贝整个 DAG"""
        return self.model_copy(deep=True)


class ReplanRecord(BaseModel):
    """Replan 记录"""
    version: int                              # 版本号
    timestamp: str                            # 时间戳
    reason: str                               # replan 原因
    affected_tasks: List[str]                 # 受影响的任务ID
    old_subgraph: Optional[Dict] = None       # 旧子图快照 (JSON)
    new_subgraph: Optional[Dict] = None       # 新子图快照 (JSON)


class DAGSnapshot(BaseModel):
    """DAG 状态快照"""
    version: int
    timestamp: str
    dag_json: Dict                            # 完整 DAG 的 JSON 表示
    description: str = ""


class VersionedTaskDAG(BaseModel):
    """带版本追踪的 TaskDAG"""
    dag: TaskDAG
    version: int = 1
    replan_history: List[ReplanRecord] = Field(default_factory=list)
    snapshots: List[DAGSnapshot] = Field(default_factory=list)

    def create_snapshot(self, description: str = "") -> DAGSnapshot:
        """创建当前状态快照"""
        snapshot = DAGSnapshot(
            version=self.version,
            timestamp=datetime.now().isoformat(),
            dag_json=self.dag.model_dump(),
            description=description
        )
        self.snapshots.append(snapshot)
        return snapshot

    def rollback_to(self, version: int) -> bool:
        """回滚到指定版本"""
        for snapshot in self.snapshots:
            if snapshot.version == version:
                self.dag = TaskDAG.model_validate(snapshot.dag_json)
                self.version = version
                return True
        return False

    def record_replan(self, reason: str, affected_tasks: List[str],
                      old_subgraph: Optional[TaskDAG] = None,
                      new_subgraph: Optional[TaskDAG] = None):
        """记录一次 replan 操作"""
        self.version += 1
        record = ReplanRecord(
            version=self.version,
            timestamp=datetime.now().isoformat(),
            reason=reason,
            affected_tasks=affected_tasks,
            old_subgraph=old_subgraph.model_dump() if old_subgraph else None,
            new_subgraph=new_subgraph.model_dump() if new_subgraph else None
        )
        self.replan_history.append(record)

    def replan_failed_subgraph(self, new_dag: TaskDAG, reason: str) -> bool:
        """
        对失败的子图进行 replan

        Args:
            new_dag: 新的替代 DAG
            reason: replan 原因

        Returns:
            是否成功
        """
        # 创建快照
        self.create_snapshot(f"Before replan: {reason}")

        # 获取失败子图
        old_subgraph = self.dag.get_failed_subgraph()
        old_task_ids = set(old_subgraph.nodes.keys())

        if not old_task_ids:
            return False

        # 记录 replan
        self.record_replan(
            reason=reason,
            affected_tasks=list(old_task_ids),
            old_subgraph=old_subgraph,
            new_subgraph=new_dag
        )

        # 执行替换
        return self.dag.replace_subgraph(old_task_ids, new_dag)

    def get_replan_summary(self) -> str:
        """获取 replan 历史摘要"""
        if not self.replan_history:
            return "无 replan 历史"

        lines = [f"Replan 历史 (共 {len(self.replan_history)} 次):"]
        for record in self.replan_history:
            lines.append(f"  v{record.version} [{record.timestamp}]: {record.reason}")
            lines.append(f"    影响任务: {', '.join(record.affected_tasks)}")
        return "\n".join(lines)
