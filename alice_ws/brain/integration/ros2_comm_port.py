"""ros2_comm_port.py — ControllerPort 的 HTTP 实现

通过 HttpDispatchClient 下发 TaskDAG (含 SkillDAG) 给机器人。
通过 BrainHttpServer 接收机器人推送的上行数据和执行反馈。
无状态设计: dispatch_task_dag() 直接接收 TaskDAG 参数。
"""
from __future__ import annotations

import logging
from typing import Callable, List, Optional

from brain.interfaces.controller_ports import ControllerPort
from brain.interfaces.ros2_comm import (
    BrainHttpServer,
    HttpDispatchClient,
    ExecutionResult,
    SkillDAGFeedback,
    UpstreamReport,
)
from brain.schemas.task_dag import TaskDAG

logger = logging.getLogger(__name__)


class Ros2CommControllerPort(ControllerPort):
    """通过 HTTP 下发 SkillDAG 的 ControllerPort 实现"""

    def __init__(
        self,
        http_client: HttpDispatchClient,
        brain_server: Optional[BrainHttpServer] = None,
        on_upstream: Optional[Callable[[UpstreamReport], None]] = None,
        on_feedback: Optional[Callable[[SkillDAGFeedback], None]] = None,
    ):
        self._client = http_client
        self._server = brain_server
        self._last_results: List[ExecutionResult] = []

        if self._server:
            self._server.on_upstream = on_upstream
            self._server.on_feedback = on_feedback
            self._server.start()

    @property
    def last_results(self) -> List[ExecutionResult]:
        return self._last_results

    def dispatch_task_dag(self, task_dag: TaskDAG, operator_id: str = "") -> List[ExecutionResult]:
        """下发 TaskDAG (含绑定参数的 SkillDAG) via HTTP"""
        logger.info(
            "Dispatching TaskDAG via HTTP (%d tasks)",
            len(task_dag.nodes),
        )
        self._last_results = self._client.execute_task_dag(
            task_dag, operator_id=operator_id,
        )
        return self._last_results

    def cancel(self, task_id: str) -> None:
        logger.warning(
            "cancel() not supported in HTTP mode (task_id=%s)", task_id
        )

    def close(self):
        """关闭底层 HTTP client 和 server"""
        self._client.close()
        if self._server:
            self._server.stop()
