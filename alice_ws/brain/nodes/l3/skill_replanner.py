# brain/nodes/l3/skill_replanner.py
"""Skill 级 Replan 节点

在 L3 层处理 Skill 执行失败后的重试和恢复策略。
"""
from typing import Any, Dict, List, Optional, Set
from enum import Enum
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskStatus
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType, SkillStatus


class ReplanAction(str, Enum):
    """Replan 动作类型"""
    RETRY = "retry"                 # 重试当前 Skill
    SUBSTITUTE = "substitute"       # 替换为其他 Skill
    SKIP = "skip"                   # 跳过（如果允许）
    ESCALATE_TO_TASK = "escalate"   # 上报 Task 层 Replan


# 可替代的 Skill 映射 (映射到实际 SkillType 枚举)
SKILL_ALTERNATIVES: Dict[SkillType, List[SkillType]] = {
    SkillType.NAV: [],           # 导航没有替代方案
    SkillType.GRASP: [],         # 抓取没有替代方案
    SkillType.RELEASE: [],       # 释放没有替代方案
    SkillType.LOCALIZE: [SkillType.SCAN],  # 定位失败可尝试扫描
}

# 可跳过的 Skill 类型
SKIPPABLE_SKILLS: Set[SkillType] = {
    SkillType.VERIFY,  # 验证可以跳过
    SkillType.SCAN,    # 扫描可以跳过
    SkillType.TALK,    # 语音交互可以跳过
}


class SkillReplannerNode(Node):
    """Skill 级 Replan 节点

    职责：
    1. 处理 Skill 执行失败
    2. 决定重试、替换、跳过或上报
    3. 不调用 LLM
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        failed_skill_info = shared.get("failed_skill_info")
        return task_dag, failed_skill_info

    def exec(self, inputs) -> Dict[str, Any]:
        """执行 Replan 决策"""
        task_dag, failed_skill_info = inputs

        if task_dag is None:
            return {"error": "task_dag 为空", "action": ReplanAction.ESCALATE_TO_TASK.value}

        if failed_skill_info is None:
            return {"error": "无失败信息", "action": ReplanAction.ESCALATE_TO_TASK.value}

        task_id = failed_skill_info.get("task_id")
        skill_id = failed_skill_info.get("skill_id")
        error_msg = failed_skill_info.get("error_msg", "")

        task_node = task_dag.nodes.get(task_id)
        if task_node is None or task_node.skill_dag is None:
            return {
                "error": f"Task {task_id} 不存在或无 Skill DAG",
                "action": ReplanAction.ESCALATE_TO_TASK.value,
            }

        skill_node = task_node.skill_dag.nodes.get(skill_id)
        if skill_node is None:
            return {
                "error": f"Skill {skill_id} 不存在",
                "action": ReplanAction.ESCALATE_TO_TASK.value,
            }

        # 执行 Replan 策略
        action, details = self._decide_replan_action(
            skill_node, error_msg, task_node.skill_dag
        )

        return {
            "task_id": task_id,
            "skill_id": skill_id,
            "action": action.value,
            "details": details,
        }

    def _decide_replan_action(
        self, skill_node: SkillNode, error_msg: str, skill_dag: SkillDAG
    ) -> tuple[ReplanAction, Dict[str, Any]]:
        """决定 Replan 动作"""
        # 1. 检查是否可重试
        if skill_node.retry_count < skill_node.max_retries:
            return ReplanAction.RETRY, {
                "retry_count": skill_node.retry_count + 1,
                "max_retries": skill_node.max_retries,
            }

        # 2. 检查是否有替代 Skill
        alternatives = SKILL_ALTERNATIVES.get(skill_node.skill_type, [])
        if alternatives:
            # 选择第一个可用的替代方案
            alternative = alternatives[0]
            return ReplanAction.SUBSTITUTE, {
                "original_type": skill_node.skill_type.value,
                "substitute_type": alternative.value,
            }

        # 3. 检查是否可跳过
        if skill_node.skill_type in SKIPPABLE_SKILLS:
            # 检查跳过是否会影响后续 Skill
            if self._can_skip_safely(skill_node, skill_dag):
                return ReplanAction.SKIP, {
                    "reason": "Skill 类型允许跳过且不影响后续执行",
                }

        # 4. 上报 Task 层
        return ReplanAction.ESCALATE_TO_TASK, {
            "reason": "无法在 Skill 层恢复",
            "error_msg": error_msg,
        }

    def _can_skip_safely(self, skill_node: SkillNode, skill_dag: SkillDAG) -> bool:
        """检查是否可以安全跳过"""
        # 检查是否有后续 Skill 依赖此 Skill 的结果
        skill_id = skill_node.skill_id

        for other_id, other_node in skill_dag.nodes.items():
            if skill_id in other_node.dependencies:
                # 有后续 Skill 依赖此 Skill
                # 检查后续 Skill 是否必须依赖此 Skill 的结果
                if other_node.skill_type in [SkillType.GRASP, SkillType.RELEASE]:
                    # 这些 Skill 通常需要前置 Skill 的结果
                    return False

        return True

    def post(self, shared, prep_res, exec_res):
        """后处理：执行 Replan 动作"""
        if "error" in exec_res:
            shared["replan_error"] = exec_res["error"]

        action = exec_res.get("action")
        task_id = exec_res.get("task_id")
        skill_id = exec_res.get("skill_id")
        details = exec_res.get("details", {})

        task_dag = shared.get("task_dag")
        if task_dag is None:
            return "escalate"

        task_node = task_dag.nodes.get(task_id)
        if task_node is None or task_node.skill_dag is None:
            return "escalate"

        skill_dag = task_node.skill_dag

        if action == ReplanAction.RETRY.value:
            # 标记为重试中
            skill_dag.mark_retrying(skill_id)
            shared["replan_result"] = {
                "action": "retry",
                "task_id": task_id,
                "skill_id": skill_id,
            }
            return "retry"

        elif action == ReplanAction.SUBSTITUTE.value:
            # 替换 Skill
            substitute_type = details.get("substitute_type")
            if substitute_type:
                self._substitute_skill(skill_dag, skill_id, substitute_type)
                shared["replan_result"] = {
                    "action": "substitute",
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "substitute_type": substitute_type,
                }
                return "substitute"

        elif action == ReplanAction.SKIP.value:
            # 跳过 Skill
            skill_dag.nodes[skill_id].status = SkillStatus.SKIPPED
            shared["replan_result"] = {
                "action": "skip",
                "task_id": task_id,
                "skill_id": skill_id,
            }
            return "skip"

        # 上报 Task 层
        shared["replan_result"] = {
            "action": "escalate",
            "task_id": task_id,
            "skill_id": skill_id,
            "reason": details.get("reason", ""),
        }
        return "escalate"

    def _substitute_skill(
        self, skill_dag: SkillDAG, skill_id: str, substitute_type: str
    ):
        """替换 Skill 类型"""
        skill_node = skill_dag.nodes.get(skill_id)
        if skill_node:
            # 更新 Skill 类型
            skill_node.skill_type = SkillType(substitute_type)
            # 重置状态
            skill_node.status = SkillStatus.PENDING
            skill_node.retry_count = 0
            skill_node.error_msg = None
