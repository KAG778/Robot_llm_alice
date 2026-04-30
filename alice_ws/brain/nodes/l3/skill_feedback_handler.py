# brain/nodes/l3/skill_feedback_handler.py
"""Skill 反馈处理器

处理 Controller 返回的执行反馈，更新 Skill DAG 状态。
"""
import time
from typing import Any, Dict, Optional
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskStatus
from brain.schemas.skill_dag import SkillStatus
from brain.schemas.actions import ControllerFeedback, FeedbackStatus
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType
from brain.observability.emit import emit_audit_event


class SkillFeedbackHandlerNode(Node):
    """Skill 反馈处理器节点

    职责：
    1. 接收 Controller 的执行反馈
    2. 更新对应 Skill 的状态
    3. 检查 Task 是否完成
    4. 触发 Replan（如果需要）
    """

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        feedback = shared.get("latest_controller_feedback")
        active_goals = shared.get("Global_State", {}).get("active_goals", {})
        return task_dag, feedback, active_goals

    def exec(self, inputs) -> Dict[str, Any]:
        """处理反馈"""
        task_dag, feedback, active_goals = inputs

        if not isinstance(feedback, ControllerFeedback):
            return {"action": "no_feedback"}

        if task_dag is None:
            return {"action": "no_task_dag"}

        # 查找对应的 Task 和 Skill
        goal_info = active_goals.get(feedback.goal_id)
        if goal_info is None:
            # 尝试通过 task_id 匹配
            goal_info = self._find_goal_by_task_id(feedback.task_id, active_goals)

        if goal_info is None:
            return {
                "action": "unknown_goal",
                "goal_id": feedback.goal_id,
                "task_id": feedback.task_id,
            }

        task_id = goal_info.get("task_id")
        skill_id = goal_info.get("skill_id")

        task_node = task_dag.nodes.get(task_id)
        if task_node is None or task_node.skill_dag is None:
            return {
                "action": "task_not_found",
                "task_id": task_id,
            }

        skill_dag = task_node.skill_dag
        skill_node = skill_dag.nodes.get(skill_id)
        if skill_node is None:
            return {
                "action": "skill_not_found",
                "task_id": task_id,
                "skill_id": skill_id,
            }

        # 根据反馈状态更新 Skill 状态
        if feedback.status == FeedbackStatus.SUCCEEDED:
            skill_dag.mark_completed(skill_id, result=feedback.result)

            # 检查 Skill DAG 是否完成
            if skill_dag.is_completed():
                task_dag.mark_completed(task_id)
                return {
                    "action": "task_completed",
                    "task_id": task_id,
                    "skill_id": skill_id,
                }

            return {
                "action": "skill_completed",
                "task_id": task_id,
                "skill_id": skill_id,
            }

        elif feedback.status == FeedbackStatus.FAILED:
            error_msg = feedback.error_message or "执行失败"

            # 检查是否可以重试
            if skill_node.retry_count < skill_node.max_retries:
                skill_dag.mark_retrying(skill_id)
                return {
                    "action": "skill_retry",
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "retry_count": skill_node.retry_count,
                }
            else:
                skill_dag.mark_failed(skill_id, error_msg)
                return {
                    "action": "skill_failed",
                    "task_id": task_id,
                    "skill_id": skill_id,
                    "error_msg": error_msg,
                    "need_replan": True,
                }

        elif feedback.status == FeedbackStatus.CANCELED:
            skill_node.status = SkillStatus.SKIPPED
            return {
                "action": "skill_canceled",
                "task_id": task_id,
                "skill_id": skill_id,
            }

        elif feedback.status == FeedbackStatus.IN_PROGRESS:
            return {
                "action": "skill_in_progress",
                "task_id": task_id,
                "skill_id": skill_id,
                "progress": feedback.progress,
            }

        return {"action": "unknown_status", "status": feedback.status}

    def _find_goal_by_task_id(
        self, task_id: str, active_goals: Dict
    ) -> Optional[Dict]:
        """通过 task_id 查找 goal 信息"""
        # task_id 格式可能是 "T1_S1_xxxx"
        for goal_id, info in active_goals.items():
            if task_id.startswith(f"{info['task_id']}_{info['skill_id']}"):
                return info
        return None

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        action = exec_res.get("action")

        # 清除已处理的反馈
        if action not in ["no_feedback", "no_task_dag"]:
            shared["latest_controller_feedback"] = None

        # 清除已完成的 goal
        if action in ["skill_completed", "task_completed", "skill_failed", "skill_canceled"]:
            active_goals = shared.get("Global_State", {}).get("active_goals", {})
            feedback = prep_res[1]  # 从 prep 结果获取 feedback
            if isinstance(feedback, ControllerFeedback) and feedback.goal_id in active_goals:
                del active_goals[feedback.goal_id]

        # 记录反馈处理结果
        shared["feedback_result"] = exec_res

        # 发送审计事件
        if action in ["skill_completed", "task_completed", "skill_failed"]:
            feedback = prep_res[1]
            if isinstance(feedback, ControllerFeedback):
                audit_event = AuditEvent(
                    event_type=EventType.FEEDBACK,
                    payload={
                        "action": action,
                        "task_id": exec_res.get("task_id"),
                        "skill_id": exec_res.get("skill_id"),
                        "feedback": feedback.model_dump(),
                    },
                    timestamp=time.time(),
                    session_id=shared.get("current_instruction", {}).session_id
                        if hasattr(shared.get("current_instruction", {}), "session_id")
                        else "unknown",
                    task_id=exec_res.get("task_id"),
                )
                emit_audit_event(shared, audit_event)

        # 根据 action 返回路由
        if action == "skill_failed" and exec_res.get("need_replan"):
            shared["failed_skill_info"] = {
                "task_id": exec_res.get("task_id"),
                "skill_id": exec_res.get("skill_id"),
                "error_msg": exec_res.get("error_msg"),
            }
            return "replan"
        elif action == "skill_retry":
            return "retry"
        elif action == "task_completed":
            return "task_completed"
        elif action == "skill_completed":
            return "continue"

        return "default"
