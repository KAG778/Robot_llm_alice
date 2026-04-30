# brain/nodes/l0/resource_conflict_detector.py
"""Task 间资源冲突检测器

在 L0 层检测 Task 间的资源冲突，调整 DAG 依赖关系。
资源冲突发生在多个 Task 并行执行时，因此应在构建 Task DAG 时检测。
"""
from typing import Any, Dict, List, Optional, Set, Tuple
from enum import Enum
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType


class ResourceType(str, Enum):
    """互斥资源类型"""
    GRIPPER = "gripper"           # 机械臂/夹爪
    NAVIGATION = "navigation"     # 导航路径
    WORKSPACE = "workspace"       # 操作区域
    TARGET_OBJECT = "target_object"  # 目标物体


# Task 类型与所需资源的映射
TASK_RESOURCE_REQUIREMENTS: Dict[TaskType, Set[ResourceType]] = {
    TaskType.DELIVERY: {ResourceType.GRIPPER, ResourceType.NAVIGATION},
    TaskType.TRANSPORT: {ResourceType.GRIPPER, ResourceType.NAVIGATION},
    TaskType.ARRANGE: {ResourceType.GRIPPER, ResourceType.WORKSPACE},
    TaskType.INVENTORY: {ResourceType.NAVIGATION},
    TaskType.MAINTENANCE: {ResourceType.NAVIGATION, ResourceType.WORKSPACE},
    TaskType.GUIDE: {ResourceType.NAVIGATION},
    TaskType.PATROL: {ResourceType.NAVIGATION},
    TaskType.STANDBY: set(),  # 待命不需要互斥资源
}


class ResourceConflictDetector(Node):
    """Task 间资源冲突检测器

    职责：
    1. 检测并行 Task 之间的资源冲突
    2. 通过添加依赖关系解决冲突
    3. 不调用 LLM，纯规则检测
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        return task_dag

    def exec(self, task_dag: Optional[TaskDAG]) -> Dict[str, Any]:
        """执行资源冲突检测"""
        if task_dag is None:
            return {"error": "task_dag 为空", "conflicts": [], "resolved": False}

        # Step 1: 检测冲突
        conflicts = self.detect_conflicts(task_dag)

        if not conflicts:
            return {
                "conflicts": [],
                "resolved": True,
                "added_dependencies": [],
            }

        # Step 2: 解决冲突
        added_deps = self.resolve_conflicts(task_dag, conflicts)

        return {
            "conflicts": conflicts,
            "resolved": True,
            "added_dependencies": added_deps,
        }

    def detect_conflicts(self, dag: TaskDAG) -> List[Tuple[str, str, str]]:
        """检测 Task 间的资源冲突

        Returns:
            List of (task_id_1, task_id_2, conflict_type)
        """
        conflicts = []
        task_ids = list(dag.nodes.keys())

        # 检查所有可能并行的 Task 对
        for i, t1_id in enumerate(task_ids):
            for t2_id in task_ids[i + 1:]:
                t1 = dag.nodes[t1_id]
                t2 = dag.nodes[t2_id]

                # 如果已有依赖关系，则不会并行执行
                if self._has_dependency(dag, t1_id, t2_id):
                    continue

                # 检查资源冲突
                conflict_type = self.share_exclusive_resource(t1, t2)
                if conflict_type:
                    conflicts.append((t1_id, t2_id, conflict_type))

        return conflicts

    def _has_dependency(self, dag: TaskDAG, t1_id: str, t2_id: str) -> bool:
        """检查两个 Task 之间是否已有依赖关系（直接或间接）"""
        # t1 依赖 t2
        if t2_id in dag.get_upstream_tasks(t1_id):
            return True
        # t2 依赖 t1
        if t1_id in dag.get_upstream_tasks(t2_id):
            return True
        return False

    def resolve_conflicts(
        self, dag: TaskDAG, conflicts: List[Tuple[str, str, str]]
    ) -> List[Tuple[str, str]]:
        """通过添加依赖关系解决冲突

        策略: 按 task_id 顺序串行化冲突的 Task (T1 → T2)

        Returns:
            添加的依赖关系列表 [(from_id, to_id)]
        """
        added_deps = []

        for t1_id, t2_id, conflict_type in conflicts:
            # 按 task_id 排序，较小的先执行
            if t1_id < t2_id:
                from_id, to_id = t1_id, t2_id
            else:
                from_id, to_id = t2_id, t1_id

            # 检查是否已有依赖
            if from_id in dag.nodes[to_id].dependencies:
                continue

            # 添加依赖
            success = dag.add_dependency(to_id, from_id)
            if success:
                added_deps.append((from_id, to_id))

        return added_deps

    def share_exclusive_resource(
        self, t1: TaskNode, t2: TaskNode
    ) -> Optional[str]:
        """检查两个 Task 是否共享互斥资源

        Returns:
            冲突的资源类型，无冲突返回 None
        """
        # 获取两个 Task 所需的资源
        t1_resources = TASK_RESOURCE_REQUIREMENTS.get(t1.task_type, set())
        t2_resources = TASK_RESOURCE_REQUIREMENTS.get(t2.task_type, set())

        # 检查机械臂互斥
        if ResourceType.GRIPPER in t1_resources and ResourceType.GRIPPER in t2_resources:
            return ResourceType.GRIPPER.value

        # 检查同一区域操作互斥
        if self._overlapping_workspace(t1, t2):
            return ResourceType.WORKSPACE.value

        # 检查同一物体操作互斥
        if self._same_target_object(t1, t2):
            return ResourceType.TARGET_OBJECT.value

        # 注意：导航路径冲突通常由底层控制器处理，这里不做强制串行化
        # 如果需要严格串行化导航，可以取消下面的注释
        # if ResourceType.NAVIGATION in t1_resources and ResourceType.NAVIGATION in t2_resources:
        #     return ResourceType.NAVIGATION.value

        return None

    def _overlapping_workspace(self, t1: TaskNode, t2: TaskNode) -> bool:
        """检查两个 Task 是否在同一工作区域操作"""
        # 从 objects 中提取区域信息
        t1_area = t1.objects.get("area") or t1.objects.get("target") or t1.objects.get("location")
        t2_area = t2.objects.get("area") or t2.objects.get("target") or t2.objects.get("location")

        if t1_area and t2_area:
            # 简单字符串匹配，实际应用中可能需要更复杂的空间推理
            t1_area_str = str(t1_area).lower()
            t2_area_str = str(t2_area).lower()
            return t1_area_str == t2_area_str

        return False

    def _same_target_object(self, t1: TaskNode, t2: TaskNode) -> bool:
        """检查两个 Task 是否操作同一物体"""
        # 从 objects 中提取物体信息
        t1_item = t1.objects.get("item") or t1.objects.get("object")
        t2_item = t2.objects.get("item") or t2.objects.get("object")

        if t1_item and t2_item:
            t1_item_str = str(t1_item).lower()
            t2_item_str = str(t2_item).lower()
            return t1_item_str == t2_item_str

        return False

    def post(self, shared, prep_res, exec_res):
        """后处理：更新 shared 中的 task_dag"""
        if "error" in exec_res:
            shared["resource_conflict_error"] = exec_res["error"]
            return "error"

        # 记录冲突检测结果
        shared["resource_conflicts"] = exec_res.get("conflicts", [])
        shared["resource_conflict_resolved"] = exec_res.get("resolved", False)
        shared["added_dependencies"] = exec_res.get("added_dependencies", [])

        return "default"
