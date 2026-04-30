from typing import Any, Dict, List, Optional
from pocketflow import Node
from brain.schemas.instruction import Intent
from brain.schemas.task_dag import TaskDAG
from brain.schemas.skill_dag import SkillDAG, SkillType


# 静态安全约束规则
SAFETY_RULES = {
    # 危险操作类型
    "dangerous_operations": [
        "release_valuable",      # 释放贵重物品
        "operate_near_human",    # 在人附近操作
        "high_speed_movement",   # 高速移动
    ],
    # 需要确认的操作
    "requires_confirmation": [
        "release_object",        # 释放物品
        "enter_restricted_area", # 进入限制区域
    ],
}

# Skill 类型的安全等级 (映射到实际 SkillType 枚举)
SKILL_SAFETY_LEVELS = {
    SkillType.GRASP: "medium",           # 抓取需要注意
    SkillType.RELEASE: "medium",         # 放置/释放需要注意
    SkillType.NAV: "low",                # 导航相对安全
    SkillType.LOCALIZE: "low",           # 定位安全
    SkillType.SCAN: "low",               # 扫描安全
    SkillType.TALK: "low",               # 语音交互安全
    SkillType.TURN_OFF_LIGHT: "medium",  # 开关操作需要注意
    SkillType.RETURN_CHARGE: "low",      # 回充安全
    SkillType.WAIT: "low",               # 等待安全
    SkillType.VERIFY: "low",             # 验证安全
}


class SafetyValidatorNode(Node):
    """L2 安全验证节点

    支持两种模式：
    1. 传统 Intent 模式（兼容旧代码）
    2. Skill DAG 模式（新架构）

    Routing:
    - 'invalid': 被安全规则拒绝
    - 'clarify': 需要人工确认
    - 'default': 安全，可以继续
    """

    def prep(self, shared):
        # 尝试获取 Skill DAG 模式的数据
        task_dag = shared.get("task_dag")

        # 兼容旧的 Intent 模式
        intent = shared.get("current_intent")
        physical = shared.get("Physical_Snapshot", {})
        ports = shared.get("ports", {})
        safety_rag = ports.get("safety_rag")

        return task_dag, intent, physical, safety_rag

    def exec(self, inputs) -> Dict[str, Any]:
        task_dag, intent, physical, safety_rag = inputs

        # 优先使用 Skill DAG 模式
        if task_dag is not None and self._has_skill_dags(task_dag):
            return self._validate_skill_dags(task_dag, physical, safety_rag)

        # 回退到 Intent 模式
        return self._validate_intent(intent, physical, safety_rag)

    def _has_skill_dags(self, task_dag: TaskDAG) -> bool:
        """检查 TaskDAG 是否包含 Skill DAG"""
        for task_node in task_dag.nodes.values():
            if task_node.skill_dag is not None:
                return True
        return False

    def _validate_skill_dags(
        self, task_dag: TaskDAG, physical: Dict, safety_rag
    ) -> Dict[str, Any]:
        """验证所有 Skill DAG 的安全性"""
        issues = []
        needs_clarify = False
        is_invalid = False

        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                continue

            skill_dag = task_node.skill_dag
            for skill_id, skill_node in skill_dag.nodes.items():
                # 检查安全等级
                safety_level = SKILL_SAFETY_LEVELS.get(
                    skill_node.skill_type, "low"
                )

                # 高安全等级的 Skill 需要额外检查
                if safety_level == "high":
                    issue = self._check_high_safety_skill(
                        task_id, skill_id, skill_node, physical
                    )
                    if issue:
                        issues.append(issue)
                        if issue["severity"] == "clarify":
                            needs_clarify = True
                        elif issue["severity"] == "invalid":
                            is_invalid = True

                # 检查 RELEASE 特殊规则 (释放物品时需要额外安全检查)
                if skill_node.skill_type == SkillType.RELEASE:
                    issue = self._check_handover_safety(
                        task_id, skill_id, skill_node, physical
                    )
                    if issue:
                        issues.append(issue)
                        needs_clarify = True

        # 使用 Safety RAG 进行额外检查
        if safety_rag is not None:
            rag_issues = self._check_with_safety_rag(task_dag, safety_rag)
            issues.extend(rag_issues)
            for issue in rag_issues:
                if issue["severity"] == "invalid":
                    is_invalid = True

        # 确定路由
        if is_invalid:
            route = "invalid"
        elif needs_clarify:
            route = "clarify"
        else:
            route = "default"

        return {
            "route": route,
            "issues": issues,
            "mode": "skill_dag",
        }

    def _check_high_safety_skill(
        self, task_id: str, skill_id: str, skill_node, physical: Dict
    ) -> Optional[Dict]:
        """检查高安全等级的 Skill"""
        # 检查是否有人在附近
        humans_nearby = physical.get("humans_nearby", [])
        if humans_nearby:
            return {
                "task_id": task_id,
                "skill_id": skill_id,
                "skill_type": skill_node.skill_type.value,
                "issue": "有人在附近，需要确认是否继续",
                "severity": "clarify",
            }
        return None

    def _check_handover_safety(
        self, task_id: str, skill_id: str, skill_node, physical: Dict
    ) -> Optional[Dict]:
        """检查 HANDOVER 的安全性"""
        # 检查持有的物品是否贵重
        held_object = physical.get("grasped_object")
        held_is_valuable = physical.get("held_object_is_valuable", False)

        if held_object and held_is_valuable:
            return {
                "task_id": task_id,
                "skill_id": skill_id,
                "skill_type": skill_node.skill_type.value,
                "issue": f"即将交付贵重物品 {held_object}，需要确认",
                "severity": "clarify",
            }
        return None

    def _check_with_safety_rag(
        self, task_dag: TaskDAG, safety_rag
    ) -> List[Dict]:
        """使用 Safety RAG 进行检查"""
        issues = []

        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                continue

            for skill_id, skill_node in task_node.skill_dag.nodes.items():
                query = f"skill:{skill_node.skill_type.value}"
                hits = safety_rag.search(query=query, k=3)

                for hit in hits:
                    rule_id = getattr(hit, "rule_id", None)
                    if rule_id == "DENY_ALL":
                        issues.append({
                            "task_id": task_id,
                            "skill_id": skill_id,
                            "skill_type": skill_node.skill_type.value,
                            "issue": "被安全规则拒绝",
                            "severity": "invalid",
                            "rule_id": rule_id,
                        })

        return issues

    def _validate_intent(
        self, intent, physical: Dict, safety_rag
    ) -> Dict[str, Any]:
        """验证 Intent（兼容旧模式）"""
        if not isinstance(intent, Intent):
            return {"route": "clarify", "issues": [], "mode": "intent"}

        held_object = physical.get("grasped_object")
        held_is_valuable = bool(physical.get("held_object_is_valuable", False))

        # 检查释放贵重物品
        if intent.intent_type == "release_object" and held_object and held_is_valuable:
            return {
                "route": "clarify",
                "issues": [{
                    "intent_type": intent.intent_type,
                    "issue": "即将释放贵重物品",
                    "severity": "clarify",
                }],
                "mode": "intent",
            }

        # 使用 Safety RAG
        if safety_rag is not None:
            hits = safety_rag.search(
                query=f"intent:{intent.intent_type}",
                k=3,
            )
            if any(getattr(h, "rule_id", None) == "DENY_ALL" for h in hits):
                return {
                    "route": "invalid",
                    "issues": [{
                        "intent_type": intent.intent_type,
                        "issue": "被安全规则拒绝",
                        "severity": "invalid",
                    }],
                    "mode": "intent",
                }

        return {"route": "default", "issues": [], "mode": "intent"}

    def post(self, shared, prep_res, exec_res):
        route = exec_res.get("route", "default")

        # 记录安全检查结果
        shared["safety_validation_result"] = exec_res

        if route == "invalid":
            if "Global_State" not in shared:
                shared["Global_State"] = {}
            shared["Global_State"]["last_error"] = "SAFETY_INVALID"

        return route
