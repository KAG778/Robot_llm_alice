from abc import ABC, abstractmethod
from typing import Dict, List
from brain.schemas.actions import ActionSequence


class ControllerPort(ABC):
    """Abstract interface for controller communication.

    Two dispatch modes:
      - send_action_sequence(): low-level ActionSequence dispatch (ROS2Sim)
      - dispatch_task_dag(): high-level TaskDAG/SkillDAG dispatch (HTTP)

    Subclasses implement the mode they support; the other raises NotImplementedError.
    """

    def send_action_sequence(self, seq: ActionSequence) -> str:
        """Send low-level ActionSequence, returns goal_id.

        Default: not supported. Override in ROS2Sim-style implementations.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not support send_action_sequence()"
        )

    def dispatch_task_dag(self, task_dag, operator_id: str = "") -> list:
        """Dispatch a TaskDAG (with bound SkillDAGs) via HTTP, returns list of results.

        Default: not supported. Override in HTTP-style implementations.
        """
        raise NotImplementedError(
            f"{type(self).__name__} does not support dispatch_task_dag()"
        )

    @abstractmethod
    def cancel(self, task_id: str) -> None:
        """Cancel ongoing task"""
        pass


class Ros2SimControllerPort(ControllerPort):
    """ROS2Sim implementation — dispatches ActionSequence via ROS2 action bus."""

    def __init__(self, action_bus):
        self._action_bus = action_bus
        self._task_to_goal: Dict[str, str] = {}

    def send_action_sequence(self, seq: ActionSequence) -> str:
        goal_id = self._action_bus.send_goal(
            "/controller/execute_action_sequence",
            seq.model_dump()
        )
        self._task_to_goal[seq.task_id] = goal_id
        return goal_id

    def cancel(self, task_id: str) -> None:
        goal_id = self._task_to_goal.get(task_id)
        if goal_id:
            self._action_bus.cancel_goal(goal_id)
