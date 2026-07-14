import uuid
import inspect
from typing import Callable, Any, Dict, Optional, DefaultDict, List
from collections import defaultdict
from .scheduler import SimScheduler


class ActionBus:
    """Simulated action goal/feedback/result bus"""

    def __init__(self, scheduler: SimScheduler, latency_s: float = 0.001, topic_bus=None):
        self._scheduler = scheduler
        self._latency_s = latency_s
        self._topic_bus = topic_bus
        self._servers: Dict[str, Callable] = {}
        self._active_goals: Dict[str, tuple] = {}
        self._feedback_subs: DefaultDict[str, List[Callable[[Any], None]]] = defaultdict(list)
        self._result_subs: DefaultDict[str, List[Callable[[Any], None]]] = defaultdict(list)

    def send_goal(self, action: str, goal: Any) -> str:
        """Send goal to action server, returns goal_id"""
        if action not in self._servers:
            raise ValueError(f"No server registered for action: {action}")

        goal_id = str(uuid.uuid4())
        self._active_goals[goal_id] = (action, False)  # (action_name, cancel_requested)

        # Schedule async execution
        self._scheduler.schedule_after(self._latency_s, self._execute_goal, goal_id, goal)

        return goal_id

    def cancel_goal(self, goal_id: str) -> None:
        """Request goal cancellation"""
        if goal_id in self._active_goals:
            action, _ = self._active_goals[goal_id]
            self._active_goals[goal_id] = (action, True)

    def register_server(self, action: str, handler: Callable[[str, Any], None]) -> None:
        """Register action server handler"""
        self._servers[action] = handler

    def subscribe_feedback(self, action: str, callback: Callable[[Any], None]) -> None:
        self._feedback_subs[action].append(callback)

    def subscribe_result(self, action: str, callback: Callable[[Any], None]) -> None:
        self._result_subs[action].append(callback)

    def _execute_goal(self, goal_id: str, goal: Any) -> None:
        """Internal: execute goal via registered handler"""
        if goal_id not in self._active_goals:
            return

        action, cancel_requested = self._active_goals[goal_id]
        if cancel_requested:
            return

        handler = self._servers[action]

        def send_feedback(msg: Any) -> None:
            for cb in self._feedback_subs[action]:
                cb(msg)
            if self._topic_bus is not None:
                self._topic_bus.publish("/controller/feedback", msg)

        def set_result(msg: Any) -> None:
            for cb in self._result_subs[action]:
                cb(msg)
            if self._topic_bus is not None:
                self._topic_bus.publish("/controller/result", msg)
            self._active_goals.pop(goal_id, None)

        try:
            sig = inspect.signature(handler)
            argc = len(sig.parameters)
        except Exception:
            argc = 2

        if argc >= 4:
            res = handler(goal_id, goal, send_feedback, set_result)
        elif argc == 3:
            res = handler(goal_id, goal, send_feedback)
        else:
            res = handler(goal_id, goal)

        if res is not None:
            # Treat returned value as final result for convenience.
            set_result(res)
