# brain/nodes/l3/runtime_precondition_checker.py
"""运行时前置条件检查器

在 L3 层执行前检查运行时前置条件，这些条件依赖于当前的运行时状态。
与 L2 层的静态验证不同，这里检查的是动态条件。
"""
from typing import Any, Dict, List, Optional, Tuple
from enum import Enum
from pocketflow import Node

from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType, SkillStatus


class PreconditionResult(str, Enum):
    """前置条件检查结果"""
    SATISFIED = "satisfied"       # 满足
    NOT_SATISFIED = "not_satisfied"  # 不满足
    UNKNOWN = "unknown"           # 无法确定


# 运行时前置条件定义 (映射到实际 SkillType 枚举)
RUNTIME_PRECONDITIONS: Dict[SkillType, List[str]] = {
    SkillType.GRASP: [
        "gripper_empty",           # 夹爪必须为空
        "object_reachable",        # 物体可达
    ],
    SkillType.RELEASE: [
        "gripper_holding",         # 夹爪必须持有物体
        "destination_clear",       # 目标位置无障碍
    ],
    SkillType.NAV: [
        "path_exists",             # 路径可达（动态障碍物）
    ],
    SkillType.TURN_OFF_LIGHT: [
        "target_reachable",        # 开关可达
    ],
}


class RuntimePreconditionChecker(Node):
    """运行时前置条件检查器

    职责：
    1. 在 Skill 执行前检查运行时前置条件
    2. 返回检查结果，决定是否可以执行
    3. 不调用 LLM
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        physical = shared.get("Physical_Snapshot", {})
        current_skill_id = shared.get("current_skill_id")
        current_task_id = shared.get("current_task_id")
        return task_dag, physical, current_task_id, current_skill_id

    def exec(self, inputs) -> Dict[str, Any]:
        """执行前置条件检查"""
        task_dag, physical, current_task_id, current_skill_id = inputs

        if task_dag is None:
            return {"error": "task_dag 为空", "can_execute": False}

        # 如果指定了特定的 Skill，只检查该 Skill
        if current_task_id and current_skill_id:
            task_node = task_dag.nodes.get(current_task_id)
            if task_node and task_node.skill_dag:
                skill_node = task_node.skill_dag.nodes.get(current_skill_id)
                if skill_node:
                    result = self._check_skill_preconditions(
                        skill_node, physical
                    )
                    return {
                        "task_id": current_task_id,
                        "skill_id": current_skill_id,
                        "result": result["result"].value,
                        "failed_conditions": result["failed_conditions"],
                        "can_execute": result["result"] == PreconditionResult.SATISFIED,
                    }

        # 否则检查所有 READY 状态的 Skill
        results = []
        all_can_execute = True

        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                continue

            for skill_id in task_node.skill_dag.get_ready_skills():
                skill_node = task_node.skill_dag.nodes[skill_id]
                result = self._check_skill_preconditions(skill_node, physical)
                results.append({
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "result": result["result"].value,
                    "failed_conditions": result["failed_conditions"],
                })
                if result["result"] != PreconditionResult.SATISFIED:
                    all_can_execute = False

        return {
            "results": results,
            "all_can_execute": all_can_execute,
        }

    def _check_skill_preconditions(
        self, skill_node: SkillNode, physical: Dict
    ) -> Dict[str, Any]:
        """检查单个 Skill 的前置条件"""
        preconditions = RUNTIME_PRECONDITIONS.get(skill_node.skill_type, [])
        failed_conditions = []

        for condition in preconditions:
            satisfied = self._check_condition(
                condition, skill_node, physical
            )
            if not satisfied:
                failed_conditions.append(condition)

        if failed_conditions:
            return {
                "result": PreconditionResult.NOT_SATISFIED,
                "failed_conditions": failed_conditions,
            }

        return {
            "result": PreconditionResult.SATISFIED,
            "failed_conditions": [],
        }

    def _check_condition(
        self, condition: str, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查单个条件"""
        if condition == "gripper_empty":
            return self._check_gripper_empty(physical)
        elif condition == "gripper_holding":
            return self._check_gripper_holding(physical)
        elif condition == "object_reachable":
            return self._check_object_reachable(skill_node, physical)
        elif condition == "destination_clear":
            return self._check_destination_clear(skill_node, physical)
        elif condition == "recipient_present":
            return self._check_recipient_present(skill_node, physical)
        elif condition == "path_exists":
            return self._check_path_exists(skill_node, physical)
        elif condition == "target_closed":
            return self._check_target_closed(skill_node, physical)
        elif condition == "target_open":
            return self._check_target_open(skill_node, physical)
        return True  # 未知条件默认满足

    def _check_gripper_empty(self, physical: Dict) -> bool:
        """检查夹爪是否为空"""
        grasped_object = physical.get("grasped_object")
        return grasped_object is None or grasped_object == ""

    def _check_gripper_holding(self, physical: Dict) -> bool:
        """检查夹爪是否持有物体"""
        grasped_object = physical.get("grasped_object")
        return grasped_object is not None and grasped_object != ""

    def _check_object_reachable(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查物体是否可达"""
        object_id = skill_node.params.get("object")
        if not object_id:
            return True

        # 从物理状态获取可达性信息
        reachable_objects = physical.get("reachable_objects", [])
        if reachable_objects:
            return object_id in reachable_objects

        # 如果没有可达性信息，默认可达
        return True

    def _check_destination_clear(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查目标位置是否无障碍"""
        location = skill_node.params.get("location")
        if not location:
            return True

        # 从物理状态获取障碍物信息
        obstacles = physical.get("obstacles", [])
        if isinstance(location, str):
            return location not in obstacles

        # 如果是坐标，检查是否在障碍物范围内
        if isinstance(location, (list, tuple)) and len(location) >= 2:
            obstacle_positions = physical.get("obstacle_positions", [])
            for obs_pos in obstacle_positions:
                if self._positions_overlap(location, obs_pos):
                    return False

        return True

    def _check_recipient_present(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查接收者是否在场"""
        recipient = skill_node.params.get("recipient")
        if not recipient:
            return True

        # 从物理状态获取在场人员
        present_persons = physical.get("present_persons", [])
        if present_persons:
            return recipient in present_persons

        # 如果没有人员信息，默认在场
        return True

    def _check_path_exists(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查路径是否存在"""
        target = skill_node.params.get("target")
        if not target:
            return True

        # 从物理状态获取路径可达性
        blocked_paths = physical.get("blocked_paths", [])
        if isinstance(target, str):
            return target not in blocked_paths

        return True

    def _check_target_closed(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查目标是否关闭"""
        target = skill_node.params.get("target")
        if not target:
            return True

        open_objects = physical.get("open_objects", [])
        return target not in open_objects

    def _check_target_open(
        self, skill_node: SkillNode, physical: Dict
    ) -> bool:
        """检查目标是否打开"""
        target = skill_node.params.get("target")
        if not target:
            return True

        open_objects = physical.get("open_objects", [])
        return target in open_objects

    def _positions_overlap(
        self, pos1: List[float], pos2: List[float], threshold: float = 0.5
    ) -> bool:
        """检查两个位置是否重叠"""
        if len(pos1) < 2 or len(pos2) < 2:
            return False
        dx = pos1[0] - pos2[0]
        dy = pos1[1] - pos2[1]
        distance = (dx * dx + dy * dy) ** 0.5
        return distance < threshold

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        if "error" in exec_res:
            shared["precondition_error"] = exec_res["error"]
            return "error"

        shared["precondition_results"] = exec_res

        if exec_res.get("can_execute", True) and exec_res.get("all_can_execute", True):
            return "default"
        else:
            return "precondition_failed"
