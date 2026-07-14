"""带契约验证的 Bus 包装器"""
from typing import Callable, Any, Optional

from .topics import TopicBus
from .actions import ActionBus
from .scheduler import SimScheduler
from .qos import QoSProfile
from brain.contracts.registry import ContractValidator


class ValidatedTopicBus(TopicBus):
    """带契约验证的 TopicBus"""

    def __init__(self, scheduler: SimScheduler, validator: Optional[ContractValidator] = None):
        super().__init__(scheduler)
        self._validator = validator or ContractValidator(strict=False)

    def publish(self, topic: str, msg: Any, qos: QoSProfile = None) -> None:
        """发布消息（带契约验证）"""
        self._validator.validate_topic_msg(topic, msg)
        super().publish(topic, msg, qos)

    def get_violations(self):
        return self._validator.violations


class ValidatedActionBus(ActionBus):
    """带契约验证的 ActionBus"""

    def __init__(
        self,
        scheduler: SimScheduler,
        latency_s: float = 0.001,
        topic_bus=None,
        validator: Optional[ContractValidator] = None
    ):
        super().__init__(scheduler, latency_s, topic_bus)
        self._validator = validator or ContractValidator(strict=False)

    def send_goal(self, action: str, goal: Any) -> str:
        """发送 Goal（带契约验证）"""
        self._validator.validate_action_goal(action, goal)
        return super().send_goal(action, goal)

    def get_violations(self):
        return self._validator.violations
