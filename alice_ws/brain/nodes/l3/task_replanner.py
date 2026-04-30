"""Task 级重规划器 (HTTP 模式专用)

根据 SkillDAGFeedback.severity 路由到不同的重规划策略:
- minor: L1 重规划当前 Task
- major: L1 重规划失败 Task + 所有后续 Task
- critical: L0 废弃整个 TaskDAG，重新解析
"""
import logging
from typing import Any, Dict

from pocketflow import Node

from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback

logger = logging.getLogger(__name__)


class TaskReplannerNode(Node):
    """Task 级重规划器"""

    def exec(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """根据 severity 路由重规划策略

        Args:
            inputs: {"feedback": SkillDAGFeedback}

        Returns:
            {"action": str, "task_id": str, "context": str}
        """
        feedback: SkillDAGFeedback = inputs.get("feedback")
        if feedback is None:
            raise ValueError("Missing 'feedback' in inputs")

        # 成功: 标记完成，调度下一个
        if feedback.code == 1:
            logger.info(f"Task {feedback.task_id} completed successfully")
            return {
                "action": "next_task",
                "task_id": feedback.task_id,
            }

        # 失败: 根据 severity 路由
        severity = feedback.severity or "minor"
        logger.warning(
            f"Task {feedback.task_id} failed with severity={severity}, "
            f"failed_skill={feedback.failed_skill}"
        )

        if severity == "minor":
            # 重规划当前 Task
            return {
                "action": "replan_current",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
        elif severity == "major":
            # 重规划失败 Task + 所有后续 Task
            return {
                "action": "replan_downstream",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
        elif severity == "critical":
            # 废弃整个 TaskDAG，回到 L0
            return {
                "action": "replan_all",
                "reason": feedback.vlm_summary or "Critical failure",
            }
        else:
            logger.error(f"Unknown severity: {severity}, treating as minor")
            return {
                "action": "replan_current",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
