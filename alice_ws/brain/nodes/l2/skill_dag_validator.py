# brain/nodes/l2/skill_dag_validator.py
"""Skill DAG 静态验证节点

在 L2 层对 Skill DAG 进行静态验证，包括：
1. DAG 结构验证
2. 参数完整性检查
3. 静态安全约束验证

注意：运行时前置条件（如 gripper_empty）由 L3 层检查。
"""
from typing import Any, Dict, List, Optional, Tuple
from enum import Enum
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskNode
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType


class ValidationResult(str, Enum):
    """验证结果类型"""
    VALID = "valid"
    INVALID_STRUCTURE = "invalid_structure"
    MISSING_PARAMS = "missing_params"
    SAFETY_VIOLATION = "safety_violation"


# 各 Skill 类型的必需参数 (映射到实际 SkillType 枚举)
REQUIRED_PARAMS: Dict[SkillType, List[str]] = {
    SkillType.NAV: ["target"],
    SkillType.LOCALIZE: ["entity"],
    SkillType.GRASP: [],
    SkillType.RELEASE: [],
    SkillType.TALK: [],
    SkillType.TURN_OFF_LIGHT: [],
    SkillType.RETURN_CHARGE: [],
    SkillType.SCAN: ["area"],
    SkillType.WAIT: [],
    SkillType.VERIFY: ["target"],
}

# 静态安全约束（不依赖运行时状态）
STATIC_SAFETY_CONSTRAINTS: Dict[SkillType, List[str]] = {
    SkillType.GRASP: [
        "object_weight_limit",     # 物体重量限制
        "object_graspable",        # 物体可抓取性
    ],
    SkillType.NAV: [
        "destination_valid",       # 目标位置有效
    ],
    SkillType.RELEASE: [
        "location_valid",          # 放置位置有效
    ],
}

# 物体重量限制（kg）
MAX_OBJECT_WEIGHT = 5.0

# 不可抓取的物体类型
NON_GRASPABLE_TYPES = ["liquid", "gas", "fire", "electricity"]


class SkillDAGValidatorNode(Node):
    """Skill DAG 静态验证节点

    职责：
    1. 验证 DAG 结构（无环、依赖存在）
    2. 检查参数完整性
    3. 验证静态安全约束
    4. 不调用 LLM
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        world_model = shared.get("Physical_Snapshot", {})
        return task_dag, world_model

    def exec(self, inputs) -> Dict[str, Any]:
        """执行验证"""
        task_dag, world_model = inputs

        if task_dag is None:
            return {"error": "task_dag 为空", "results": []}

        results = []
        all_valid = True

        # 遍历所有 Task，验证其 Skill DAG
        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                results.append({
                    "task_id": task_id,
                    "result": ValidationResult.INVALID_STRUCTURE.value,
                    "errors": ["Skill DAG 未构建"],
                })
                all_valid = False
                continue

            # 执行验证
            validation = self._validate_skill_dag(
                task_node.skill_dag, world_model
            )
            results.append({
                "task_id": task_id,
                **validation,
            })

            if validation["result"] != ValidationResult.VALID.value:
                all_valid = False

        return {
            "results": results,
            "all_valid": all_valid,
        }

    def _validate_skill_dag(
        self, skill_dag: SkillDAG, world_model: Dict
    ) -> Dict[str, Any]:
        """验证单个 Skill DAG"""
        errors = []

        # Step 1: DAG 结构验证
        structure_valid, structure_errors = skill_dag.validate_structure()
        if not structure_valid:
            return {
                "result": ValidationResult.INVALID_STRUCTURE.value,
                "errors": structure_errors,
            }

        # Step 2: 参数完整性检查
        param_errors = self._check_params(skill_dag)
        if param_errors:
            return {
                "result": ValidationResult.MISSING_PARAMS.value,
                "errors": param_errors,
            }

        # Step 3: 静态安全约束验证
        safety_errors = self._check_safety_constraints(skill_dag, world_model)
        if safety_errors:
            return {
                "result": ValidationResult.SAFETY_VIOLATION.value,
                "errors": safety_errors,
            }

        return {
            "result": ValidationResult.VALID.value,
            "errors": [],
        }

    def _check_params(self, skill_dag: SkillDAG) -> List[str]:
        """检查参数完整性"""
        errors = []

        for skill_id, skill_node in skill_dag.nodes.items():
            required = REQUIRED_PARAMS.get(skill_node.skill_type, [])

            for param_name in required:
                if param_name not in skill_node.params:
                    errors.append(
                        f"Skill {skill_id} ({skill_node.skill_type.value}) "
                        f"缺少必需参数: {param_name}"
                    )
                elif self._is_unbound_placeholder(skill_node.params[param_name]):
                    errors.append(
                        f"Skill {skill_id} ({skill_node.skill_type.value}) "
                        f"参数 {param_name} 未绑定: {skill_node.params[param_name]}"
                    )

        return errors

    def _is_unbound_placeholder(self, value: Any) -> bool:
        """检查值是否为未绑定的占位符"""
        if isinstance(value, str) and value.startswith("$"):
            return True
        return False

    def _check_safety_constraints(
        self, skill_dag: SkillDAG, world_model: Dict
    ) -> List[str]:
        """检查静态安全约束"""
        errors = []

        for skill_id, skill_node in skill_dag.nodes.items():
            constraints = STATIC_SAFETY_CONSTRAINTS.get(skill_node.skill_type, [])

            for constraint in constraints:
                error = self._check_constraint(
                    skill_id, skill_node, constraint, world_model
                )
                if error:
                    errors.append(error)

        return errors

    def _check_constraint(
        self,
        skill_id: str,
        skill_node: SkillNode,
        constraint: str,
        world_model: Dict,
    ) -> Optional[str]:
        """检查单个约束"""
        if constraint == "object_weight_limit":
            return self._check_weight_limit(skill_id, skill_node, world_model)
        elif constraint == "object_graspable":
            return self._check_graspable(skill_id, skill_node, world_model)
        elif constraint == "destination_valid":
            return self._check_destination_valid(skill_id, skill_node, world_model)
        elif constraint == "location_valid":
            return self._check_location_valid(skill_id, skill_node, world_model)
        return None

    def _check_weight_limit(
        self, skill_id: str, skill_node: SkillNode, world_model: Dict
    ) -> Optional[str]:
        """检查物体重量限制"""
        object_id = skill_node.params.get("object")
        if not object_id:
            return None

        # 从世界模型获取物体信息
        objects = world_model.get("objects", {})
        obj_info = objects.get(object_id, {})
        weight = obj_info.get("weight", 0)

        if weight > MAX_OBJECT_WEIGHT:
            return (
                f"Skill {skill_id}: 物体 {object_id} 重量 ({weight}kg) "
                f"超过限制 ({MAX_OBJECT_WEIGHT}kg)"
            )
        return None

    def _check_graspable(
        self, skill_id: str, skill_node: SkillNode, world_model: Dict
    ) -> Optional[str]:
        """检查物体可抓取性"""
        object_id = skill_node.params.get("object")
        if not object_id:
            return None

        objects = world_model.get("objects", {})
        obj_info = objects.get(object_id, {})
        obj_type = obj_info.get("type", "").lower()

        if obj_type in NON_GRASPABLE_TYPES:
            return (
                f"Skill {skill_id}: 物体 {object_id} 类型 ({obj_type}) "
                f"不可抓取"
            )
        return None

    def _check_destination_valid(
        self, skill_id: str, skill_node: SkillNode, world_model: Dict
    ) -> Optional[str]:
        """检查导航目标有效性"""
        target = skill_node.params.get("target")
        if not target:
            return None

        # 如果是坐标，检查是否在有效范围内
        if isinstance(target, (list, tuple)) and len(target) >= 2:
            x, y = target[0], target[1]
            bounds = world_model.get("bounds", {})
            min_x = bounds.get("min_x", -100)
            max_x = bounds.get("max_x", 100)
            min_y = bounds.get("min_y", -100)
            max_y = bounds.get("max_y", 100)

            if not (min_x <= x <= max_x and min_y <= y <= max_y):
                return (
                    f"Skill {skill_id}: 目标位置 ({x}, {y}) 超出有效范围"
                )

        return None

    def _check_location_valid(
        self, skill_id: str, skill_node: SkillNode, world_model: Dict
    ) -> Optional[str]:
        """检查放置位置有效性"""
        location = skill_node.params.get("location")
        if not location:
            return None

        # 检查位置是否在禁止区域
        forbidden_zones = world_model.get("forbidden_zones", [])
        if isinstance(location, str) and location in forbidden_zones:
            return (
                f"Skill {skill_id}: 放置位置 {location} 在禁止区域内"
            )

        return None

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        if "error" in exec_res:
            shared["skill_dag_validation_error"] = exec_res["error"]
            return "error"

        shared["skill_dag_validation_results"] = exec_res.get("results", [])

        if exec_res.get("all_valid", False):
            return "default"
        else:
            # 验证失败，返回需要处理的路由
            return "validation_failed"
