# brain/nodes/l3/skill_dag_listener.py
"""SkillDAG 完成监听节点

在 L3 执行循环中，当 Scheduler 派发 skill 后等待控制器反馈。
轮询 TopicBus 获取:
  1. /controller/feedback  — 单个 skill 的执行反馈
  2. /controller/skill_dag_complete — 整个 SkillDAG 完成信号
  3. /controller/result — 兜底结果

返回路由:
  - "feedback_received" → SkillFeedbackHandlerNode
  - "dag_complete"      → SkillSchedulerNode (调度下一个)
  - "timeout"           → 自循环继续轮询
"""
import time
from typing import Any, Dict

from pocketflow import Node

from brain.schemas.actions import ControllerFeedback
from brain.contracts.topics import TopicName


POLL_INTERVAL_S = 0.05   # 50ms
POLL_TIMEOUT_S = 30.0    # 最大等待时间


class SkillDAGCompletionListenerNode(Node):
    """监听控制器反馈和 SkillDAG 完成信号"""

    def prep(self, shared):
        topic_bus = shared.get("ports", {}).get("topic_bus")
        scheduler = shared.get("ports", {}).get("scheduler")
        return topic_bus, scheduler

    def exec(self, inputs) -> Dict[str, Any]:
        topic_bus, scheduler = inputs
        if topic_bus is None:
            return {"action": "no_bus"}

        start = time.time()
        while time.time() - start < POLL_TIMEOUT_S:
            # 推进仿真事件队列
            if scheduler is not None:
                scheduler.run_until_idle()

            # 1. 检查单个 skill 反馈
            feedback_msg = topic_bus.take(TopicName.CONTROLLER_FEEDBACK.value)
            if feedback_msg is not None:
                return {"action": "feedback_received", "msg": feedback_msg}

            # 2. 检查 SkillDAG 完成信号
            complete_msg = topic_bus.take(TopicName.SKILL_DAG_COMPLETE.value)
            if complete_msg is not None:
                return {"action": "dag_complete", "msg": complete_msg}

            # 3. 兜底: 检查 result topic
            result_msg = topic_bus.take(TopicName.CONTROLLER_RESULT.value)
            if result_msg is not None:
                return {"action": "feedback_received", "msg": result_msg}

            time.sleep(POLL_INTERVAL_S)

        return {"action": "timeout"}

    def post(self, shared, prep_res, exec_res):
        action = exec_res.get("action")
        msg = exec_res.get("msg")

        if action == "feedback_received" and msg is not None:
            try:
                if isinstance(msg, ControllerFeedback):
                    shared["latest_controller_feedback"] = msg
                else:
                    shared["latest_controller_feedback"] = (
                        ControllerFeedback.model_validate(msg)
                    )
            except Exception:
                shared["latest_controller_feedback"] = None
            return "feedback_received"

        if action == "dag_complete" and msg is not None:
            shared["skill_dag_complete_signal"] = msg
            return "dag_complete"

        return "timeout"
