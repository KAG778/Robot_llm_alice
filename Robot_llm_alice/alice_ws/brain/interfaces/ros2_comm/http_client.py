# brain/interfaces/ros2_comm/http_client.py
"""HTTP 客户端 — 下发精简 ROS 指令（不等待反馈）

工作流程:
    TaskDAG 包含多个 TaskNode，每个 TaskNode 有一个 SkillDAG。
    客户端逐个下发:
      1. POST /api/dispatch  → 发送精简格式 {"ID": "...", "skills": [...]}
      2. 机器人端通过 HTTP 推送反馈到 Brain Server

用法:
    client = HttpDispatchClient("http://192.168.1.100:8080")
    results = client.execute_task_dag(task_dag, operator_id="001")
"""
from __future__ import annotations

import json
import logging
from dataclasses import dataclass
from typing import List, Optional

import requests

from brain.interfaces.ros2_comm.schemas import RosTaskDispatch
from brain.interfaces.ros2_comm.skill_dispatch import (
    build_ros_dispatch,
    dump_ros_dispatch,
)
from brain.schemas.task_dag import TaskDAG

logger = logging.getLogger(__name__)


@dataclass
class SendResult:
    """单次下发结果"""
    task_id: str
    success: bool
    status_code: int = 0
    response: Optional[dict] = None
    error: Optional[str] = None


@dataclass
class ExecutionResult:
    """单个任务的完整执行结果"""
    task_id: str
    send_result: SendResult
    feedback: Optional[dict] = None
    aborted: bool = False


class HttpDispatchClient:
    """HTTP 下发客户端 — 精简格式

    Args:
        base_url: 机器人端 HTTP 地址 (如 "http://192.168.1.100:8080")
        dispatch_endpoint: 下发任务的路径
        timeout: HTTP 请求超时 (秒)
        output_dir: 同时落盘 JSON 的目录 (None 则不落盘)
    """

    def __init__(
        self,
        base_url: str,
        dispatch_endpoint: str = "/api/dispatch",
        timeout: float = 10.0,
        output_dir: Optional[str] = None,
    ):
        self._base = base_url.rstrip("/")
        self._dispatch_url = self._base + dispatch_endpoint
        self.timeout = timeout
        self.output_dir = output_dir
        self._session = requests.Session()
        self._session.headers.update({"Content-Type": "application/json"})

    def execute_task_dag(
        self,
        task_dag: TaskDAG,
        operator_id: str = "",
        stop_on_failure: bool = True,
    ) -> List[ExecutionResult]:
        """顺序下发 TaskDAG 中的所有 SkillDAG (不等待反馈)

        Args:
            task_dag: 要下发的 TaskDAG
            operator_id: 操作员 ID
            stop_on_failure: 下发失败时是否停止 (默认 True)

        Returns:
            下发结果列表
        """
        results = []
        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                logger.warning(f"Task {task_id} has no SkillDAG, skipping")
                continue

            dispatch = build_ros_dispatch(task_node.skill_dag, operator_id, task_id)
            send_result = self.send(task_id, dispatch)

            result = ExecutionResult(
                task_id=task_id,
                send_result=send_result,
                feedback=None,
                aborted=not send_result.success,
            )
            results.append(result)

            if not send_result.success and stop_on_failure:
                logger.error(f"Failed to dispatch task {task_id}, stopping")
                break

        return results

    def send(self, task_id: str, dispatch: RosTaskDispatch) -> SendResult:
        """POST 下发精简格式"""
        if self.output_dir:
            dump_ros_dispatch(dispatch, self.output_dir)

        payload = json.dumps(dispatch.model_dump(), ensure_ascii=False)

        try:
            resp = self._session.post(
                self._dispatch_url,
                data=payload,
                timeout=self.timeout,
            )
            logger.info(
                "POST %s ID=%s status=%d",
                self._dispatch_url, dispatch.ID, resp.status_code,
            )
            return SendResult(
                task_id=task_id,
                success=resp.status_code in (200, 201, 202),
                status_code=resp.status_code,
                response=resp.json() if resp.text else None,
            )
        except requests.ConnectionError as e:
            return SendResult(
                task_id=task_id, success=False,
                error=f"连接失败: {e}",
            )
        except requests.Timeout as e:
            return SendResult(
                task_id=task_id, success=False,
                error=f"超时: {e}",
            )
        except Exception as e:
            return SendResult(
                task_id=task_id, success=False,
                error=str(e),
            )

    def close(self):
        self._session.close()
