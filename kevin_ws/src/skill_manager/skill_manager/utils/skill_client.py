"""ROS2 Action Client封装 - 每个skill独立路由到对应的action server"""

from __future__ import annotations

import json
import threading
from typing import Any, Dict, Optional, Tuple

from rclpy.action import ActionClient
from rclpy.node import Node

try:
    from task_interfaces.action import ExecuteSkill
    from task_interfaces.msg import KeyValue
except ImportError:
    ExecuteSkill = None
    KeyValue = None

from ..skill_manager import SkillStatus


class SkillActionClient:
    """ROS2 Action客户端封装 - 每个skill独立路由到对应的action server

    topic规则: {topic_prefix}/{skill_name}/execute
    例如: /skill/Nav/execute, /skill/Localize/execute

    Skill Server 由外部 launch 文件统一启动，本类只负责 Action 路由。
    """

    def __init__(self, node: Node, topic_prefix: str = '/skill'):
        self.node = node
        self.logger = node.get_logger()
        self.topic_prefix = topic_prefix
        self._clients: Dict[str, ActionClient] = {}
        self._clients_lock = threading.Lock()

        if ExecuteSkill is None:
            self.logger.error('ExecuteSkill action not available')
        else:
            self.logger.info(f'Skill Action Client initialized, prefix={topic_prefix}')

    def _get_client(self, skill_name: str) -> Optional[ActionClient]:
        """获取或创建指定skill的ActionClient（懒加载）"""
        if ExecuteSkill is None:
            return None

        if skill_name not in self._clients:
            topic = f'{self.topic_prefix}/{skill_name}/execute'
            self._clients[skill_name] = ActionClient(self.node, ExecuteSkill, topic)
            self.logger.info(f'Created action client for [{skill_name}] on {topic}')

        return self._clients[skill_name]

    def destroy(self):
        """销毁所有ActionClient"""
        for skill_name in list(self._clients):
            self.logger.info(f'Destroying action client: [{skill_name}]')
            self._clients[skill_name].destroy()
        self._clients.clear()

    def execute_skill(self, skill_name: str, params: dict) -> Tuple[SkillStatus, Any]:
        """
        执行技能（通过ROS2 Action，路由到skill独立的action server）

        Args:
            skill_name: 技能名称，决定路由到哪个action server
            params: 技能参数

        Returns:
            (状态, 结果数据)
        """
        client = self._get_client(skill_name)
        if client is None:
            self.logger.error('Action client not initialized')
            return (SkillStatus.ERROR, 'Client not initialized')

        self.logger.info(f'Executing skill: {skill_name}')

        if not client.wait_for_server(timeout_sec=5.0):
            self.logger.error(f'Action server not available for [{skill_name}]')
            return (SkillStatus.ERROR, 'Server not available')

        goal_msg = ExecuteSkill.Goal()
        goal_msg.skill_name = skill_name
        goal_msg.params = self._dict_to_keyvalues(params)

        try:
            future = client.send_goal_async(goal_msg)

            # 用 threading.Event 等待 future 完成，不阻塞 ROS2 executor 线程
            goal_event = threading.Event()
            future.add_done_callback(lambda _: goal_event.set())

            if not goal_event.wait(timeout=5.0):
                self.logger.error(f'Goal response timeout: {skill_name}')
                return (SkillStatus.ERROR, 'Goal response timeout')

            goal_handle = future.result()
            if not goal_handle.accepted:
                self.logger.error(f'Goal rejected: {skill_name}')
                return (SkillStatus.FAILURE, 'Goal rejected')

            result_future = goal_handle.get_result_async()

            result_event = threading.Event()
            result_future.add_done_callback(lambda _: result_event.set())

            if not result_event.wait(timeout=30.0):
                self.logger.error(f'Execution timeout: {skill_name}')
                return (SkillStatus.ERROR, 'Execution timeout')

            result = result_future.result().result
            if result.success:
                self.logger.info(f'Skill succeeded: {skill_name}')
                return (SkillStatus.SUCCESS, result.result_data)
            else:
                self.logger.warning(f'Skill failed: {skill_name} - {result.error_message}')
                return (SkillStatus.FAILURE, result.error_message)

        except Exception as e:
            self.logger.error(f'Exception during skill execution: {e}')
            return (SkillStatus.ERROR, str(e))

    @staticmethod
    def _dict_to_keyvalues(params: dict) -> list:
        """字典转KeyValue列表（ROS2消息格式）"""
        if KeyValue is None:
            return []

        result = []
        for key, value in params.items():
            kv = KeyValue()
            kv.key = str(key)
            kv.value = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
            result.append(kv)

        return result
