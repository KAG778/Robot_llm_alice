# brain/nodes/l3/skill_executor.py
"""Skill 执行器

在 L3 层负责将 Skill 转换为 Controller 可执行的 Action，并发送给 Controller。
"""
import time
import uuid
from typing import Any, Dict, List, Optional
from pocketflow import Node

from brain.schemas.skill_dag import SkillNode, SkillType, SkillStatus
from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType, Priority
from brain.schemas.state import AuditEvent, EventType
from brain.observability.emit import emit_audit_event


# Skill 到 Action 的映射 (映射到实际 SkillType 枚举)
# 注意：使用现有的 PrimitiveType (STOP_MOVE, MOVE_TO, OPEN_GRIPPER, CLOSE_GRIPPER, ROTATE_ARM)
SKILL_TO_ACTIONS: Dict[SkillType, List[Dict[str, Any]]] = {
    SkillType.LOCALIZE: [
        # 定位使用 ROTATE_ARM 来调整视角
        {"primitive": PrimitiveType.ROTATE_ARM, "param_map": {"target": "entity"}},
    ],
    SkillType.NAV: [
        {"primitive": PrimitiveType.MOVE_TO, "param_map": {"position": "target"}},
    ],
    SkillType.GRASP: [
        {"primitive": PrimitiveType.OPEN_GRIPPER, "params": {"width": 0.08}},
        {"primitive": PrimitiveType.CLOSE_GRIPPER, "params": {"force": 5.0}},
    ],
    SkillType.RELEASE: [
        {"primitive": PrimitiveType.OPEN_GRIPPER, "params": {"width": 0.08}},
    ],
    SkillType.TALK: [
        # 语音交互由上层处理，这里用 STOP_MOVE 占位
        {"primitive": PrimitiveType.STOP_MOVE, "params": {}},
    ],
    SkillType.TURN_OFF_LIGHT: [
        {"primitive": PrimitiveType.MOVE_TO, "param_map": {"position": "switch_position"}},
    ],
    SkillType.RETURN_CHARGE: [
        {"primitive": PrimitiveType.MOVE_TO, "param_map": {"position": "charge_station"}},
    ],
    SkillType.SCAN: [
        {"primitive": PrimitiveType.ROTATE_ARM, "param_map": {"target": "area"}},
    ],
    SkillType.WAIT: [
        {"primitive": PrimitiveType.STOP_MOVE, "params": {}},
    ],
    SkillType.VERIFY: [
        {"primitive": PrimitiveType.ROTATE_ARM, "param_map": {"target": "target"}},
    ],
}


class SkillExecutorNode(Node):
    """Skill 执行器节点

    职责：
    1. 将 Skill 转换为 ActionSequence
    2. 发送 ActionSequence 到 Controller
    3. 更新 Skill 状态
    4. 不调用 LLM
    """

    def prep(self, shared):
        """准备输入数据"""
        scheduled_skills = shared.get("scheduled_skills", [])
        task_dag = shared.get("task_dag")
        ports = shared.get("ports", {})
        controller = ports.get("controller")
        return scheduled_skills, task_dag, controller

    def exec(self, inputs) -> Dict[str, Any]:
        """执行 Skill"""
        scheduled_skills, task_dag, controller = inputs

        if not scheduled_skills:
            return {"error": "无调度的 Skill", "executed": []}

        if controller is None:
            return {"error": "Controller 未配置", "executed": []}

        executed = []
        for item in scheduled_skills:
            task_id = item["task_id"]
            skill_id = item["skill_id"]
            skill_node = item["skill_node"]

            # 标记 Skill 为运行中
            task_node = task_dag.nodes.get(task_id)
            if task_node and task_node.skill_dag:
                task_node.skill_dag.mark_running(skill_id)

            # 转换为 ActionSequence
            action_seq = self._skill_to_action_sequence(
                task_id, skill_id, skill_node
            )

            # 发送到 Controller
            try:
                goal_id = controller.send_action_sequence(action_seq)
                executed.append({
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "goal_id": goal_id,
                    "action_seq": action_seq,
                    "status": "sent",
                })
            except Exception as e:
                executed.append({
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "goal_id": None,
                    "error": str(e),
                    "status": "failed",
                })

        return {"executed": executed}

    def _skill_to_action_sequence(
        self, task_id: str, skill_id: str, skill_node: SkillNode
    ) -> ActionSequence:
        """将 Skill 转换为 ActionSequence"""
        action_task_id = f"{task_id}_{skill_id}_{uuid.uuid4().hex[:8]}"

        # 获取 Skill 对应的 Action 模板
        action_templates = SKILL_TO_ACTIONS.get(skill_node.skill_type, [])

        primitives = []
        for template in action_templates:
            primitive_type = template.get("primitive")
            if primitive_type is None:
                continue

            # 构建参数
            params = {}

            # 使用固定参数
            if "params" in template:
                params.update(template["params"])

            # 使用参数映射
            if "param_map" in template:
                for action_param, skill_param in template["param_map"].items():
                    if skill_param in skill_node.params:
                        value = skill_node.params[skill_param]
                        # 如果是位置参数，转换为 x, y, z
                        if action_param == "position" and isinstance(value, (list, tuple)):
                            if len(value) >= 3:
                                params["x"] = value[0]
                                params["y"] = value[1]
                                params["z"] = value[2]
                            elif len(value) >= 2:
                                params["x"] = value[0]
                                params["y"] = value[1]
                                params["z"] = 0.0
                        else:
                            params[action_param] = value

            primitives.append(ActionPrimitive(
                primitive=primitive_type,
                params=params,
            ))

        # 确定优先级
        priority = Priority.NORMAL
        if skill_node.skill_type == SkillType.HANDOVER:
            priority = Priority.HIGH

        return ActionSequence(
            task_id=action_task_id,
            priority=priority,
            primitives=primitives,
        )

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        if "error" in exec_res and not exec_res.get("executed"):
            shared["executor_error"] = exec_res["error"]
            return "error"

        executed = exec_res.get("executed", [])
        shared["executed_skills"] = executed

        # 记录执行的 goal_id
        if "Global_State" not in shared:
            shared["Global_State"] = {}

        active_goals = shared["Global_State"].get("active_goals", {})
        for item in executed:
            if item.get("goal_id"):
                active_goals[item["goal_id"]] = {
                    "task_id": item["task_id"],
                    "skill_id": item["skill_id"],
                }
        shared["Global_State"]["active_goals"] = active_goals

        # 发送审计事件
        for item in executed:
            if item.get("status") == "sent":
                audit_event = AuditEvent(
                    event_type=EventType.ACTION_SENT,
                    payload={
                        "task_id": item["task_id"],
                        "skill_id": item["skill_id"],
                        "goal_id": item["goal_id"],
                    },
                    timestamp=time.time(),
                    session_id=shared.get("current_instruction", {}).session_id
                        if hasattr(shared.get("current_instruction", {}), "session_id")
                        else "unknown",
                    task_id=item["task_id"],
                )
                emit_audit_event(shared, audit_event)

        return "default"
