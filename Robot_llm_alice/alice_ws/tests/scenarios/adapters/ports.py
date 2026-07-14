"""
Simulated ports for testing.

These ports replace the real Brain system ports to enable
isolated testing without ROS2 or actual hardware.
"""

import uuid
from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..world import SupermarketWorld
    from ..runtime.clock import SimulatedClock


class GoalStatus(Enum):
    """Status of an action goal."""
    PENDING = "pending"
    EXECUTING = "executing"
    SUCCEEDED = "succeeded"
    FAILED = "failed"
    CANCELED = "canceled"


@dataclass
class GoalState:
    """State of an executing goal."""
    id: str
    action_type: str
    params: Dict[str, Any]
    status: GoalStatus = GoalStatus.PENDING
    start_time: float = 0.0
    estimated_duration: float = 0.0
    progress: float = 0.0  # 0-1
    result: Optional[Dict[str, Any]] = None
    failure_reason: Optional[str] = None


@dataclass
class ActionResult:
    """Result of an action execution."""
    success: bool
    duration: float  # Simulated time taken
    error: Optional[str] = None
    data: Dict[str, Any] = field(default_factory=dict)


class SimulatedControllerPort:
    """
    Simulated controller port that executes actions in the world model.

    Replaces the real ControllerPort to enable testing without ROS2.
    Actions are simulated by updating the world model directly.
    """

    def __init__(self, world: "SupermarketWorld", clock: "SimulatedClock"):
        self.world = world
        self.clock = clock
        self.active_goals: Dict[str, GoalState] = {}
        self.completed_goals: List[GoalState] = []

        # Action handlers
        self.action_handlers: Dict[str, Callable] = {
            "GOTO": self._handle_goto,
            "PICK": self._handle_pick,
            "PLACE": self._handle_place,
            "SAY": self._handle_say,
            "SCAN": self._handle_scan,
            "CHARGE": self._handle_charge,
            "WAIT": self._handle_wait,
        }

        # Callbacks
        self.feedback_callbacks: List[Callable] = []
        self.result_callbacks: List[Callable] = []

    def send_action(
        self,
        action_type: str,
        params: Dict[str, Any],
    ) -> str:
        """
        Send a single action for execution.

        Returns goal_id for tracking.
        """
        goal_id = f"goal_{uuid.uuid4().hex[:8]}"

        goal = GoalState(
            id=goal_id,
            action_type=action_type,
            params=params,
            status=GoalStatus.EXECUTING,
            start_time=self.clock.now,
        )
        self.active_goals[goal_id] = goal

        # Execute immediately (simplified for Phase 1)
        self._execute_goal(goal)

        return goal_id

    def cancel(self, goal_id: str) -> bool:
        """Cancel an active goal."""
        if goal_id in self.active_goals:
            goal = self.active_goals[goal_id]
            goal.status = GoalStatus.CANCELED
            self._complete_goal(goal)
            return True
        return False

    def tick(self, current_time: float):
        """Update all active goals (for async execution in later phases)."""
        # For Phase 1, actions complete immediately
        pass

    def _execute_goal(self, goal: GoalState):
        """Execute a goal using the appropriate handler."""
        handler = self.action_handlers.get(goal.action_type)

        if handler:
            try:
                result = handler(goal.params)
                if result.success:
                    goal.status = GoalStatus.SUCCEEDED
                    goal.result = result.data
                else:
                    goal.status = GoalStatus.FAILED
                    goal.failure_reason = result.error
            except Exception as e:
                goal.status = GoalStatus.FAILED
                goal.failure_reason = str(e)
        else:
            goal.status = GoalStatus.FAILED
            goal.failure_reason = f"Unknown action type: {goal.action_type}"

        self._complete_goal(goal)

    def _complete_goal(self, goal: GoalState):
        """Mark goal as complete and notify callbacks."""
        if goal.id in self.active_goals:
            del self.active_goals[goal.id]
        self.completed_goals.append(goal)

        # Trigger callbacks
        for callback in self.result_callbacks:
            callback(goal.id, goal.status, goal.result)

    # =========================================================================
    # Action Handlers
    # =========================================================================

    def _handle_goto(self, params: Dict[str, Any]) -> ActionResult:
        """Handle GOTO action - move robot to target location."""
        target = params.get("target", "")

        # Resolve target to position
        target_pos = self.world.resolve_location(target)
        if target_pos is None:
            return ActionResult(
                success=False,
                duration=0,
                error=f"Unknown location: {target}"
            )

        # Calculate duration based on distance
        current_pos = self.world.robot.position
        distance = current_pos.distance_to(target_pos)
        duration = distance / self.world.robot.speed

        # Update robot position
        self.world.move_robot_to(target_pos)

        return ActionResult(
            success=True,
            duration=duration,
            data={"distance": distance, "target": target}
        )

    def _handle_pick(self, params: Dict[str, Any]) -> ActionResult:
        """Handle PICK action - pick up an item."""
        sku = params.get("sku", params.get("item", ""))

        if self.world.robot.payload is not None:
            return ActionResult(
                success=False,
                duration=0,
                error="Robot already holding an item"
            )

        success = self.world.robot_pick(sku)
        if not success:
            return ActionResult(
                success=False,
                duration=0,
                error=f"Failed to pick item: {sku}"
            )

        return ActionResult(
            success=True,
            duration=2.0,  # Simulated manipulation time
            data={"picked": sku}
        )

    def _handle_place(self, params: Dict[str, Any]) -> ActionResult:
        """Handle PLACE action - place held item."""
        target = params.get("target", "")

        if self.world.robot.payload is None:
            return ActionResult(
                success=False,
                duration=0,
                error="Robot not holding any item"
            )

        success = self.world.robot_place(target)
        if not success:
            return ActionResult(
                success=False,
                duration=0,
                error="Failed to place item"
            )

        return ActionResult(
            success=True,
            duration=2.0,
            data={"placed_at": target}
        )

    def _handle_say(self, params: Dict[str, Any]) -> ActionResult:
        """Handle SAY action - robot speaks."""
        text = params.get("text", "")
        customer_id = params.get("customer_id", params.get("target"))

        # Record speech
        self.world.record_robot_speech(text, self.clock.now, customer_id)

        # Estimate duration based on text length
        duration = max(1.0, len(text) * 0.08)

        return ActionResult(
            success=True,
            duration=duration,
            data={"text": text}
        )

    def _handle_scan(self, params: Dict[str, Any]) -> ActionResult:
        """Handle SCAN action - scan shelf or area."""
        target = params.get("target", "")

        # For now, just simulate a scan duration
        return ActionResult(
            success=True,
            duration=3.0,
            data={"scanned": target}
        )

    def _handle_charge(self, params: Dict[str, Any]) -> ActionResult:
        """Handle CHARGE action - charge robot battery."""
        duration = params.get("duration", 60.0)  # Default 60 seconds
        charge_rate = params.get("rate", 1.0)  # % per second

        charge_amount = duration * charge_rate
        self.world.robot.charge(charge_amount)

        return ActionResult(
            success=True,
            duration=duration,
            data={"charged": charge_amount, "battery": self.world.robot.battery}
        )

    def _handle_wait(self, params: Dict[str, Any]) -> ActionResult:
        """Handle WAIT action - robot waits."""
        duration = params.get("duration", 1.0)

        return ActionResult(
            success=True,
            duration=duration,
            data={"waited": duration}
        )

    # =========================================================================
    # Callbacks
    # =========================================================================

    def on_feedback(self, callback: Callable):
        """Register a feedback callback."""
        self.feedback_callbacks.append(callback)

    def on_result(self, callback: Callable):
        """Register a result callback."""
        self.result_callbacks.append(callback)


class SimulatedTopicBus:
    """
    Simulated topic bus for pub/sub communication.

    Replaces the real TopicBus to enable testing without ROS2.
    """

    def __init__(self, world: "SupermarketWorld", clock: "SimulatedClock"):
        self.world = world
        self.clock = clock
        self.topics: Dict[str, List[Any]] = {}
        self.subscribers: Dict[str, List[Callable]] = {}

    def publish(self, topic: str, message: Any):
        """Publish a message to a topic."""
        if topic not in self.topics:
            self.topics[topic] = []
        self.topics[topic].append({
            "timestamp": self.clock.now,
            "data": message,
        })

        # Notify subscribers
        for callback in self.subscribers.get(topic, []):
            callback(message)

    def subscribe(self, topic: str, callback: Callable) -> int:
        """Subscribe to a topic. Returns subscription ID."""
        if topic not in self.subscribers:
            self.subscribers[topic] = []
        self.subscribers[topic].append(callback)
        return len(self.subscribers[topic]) - 1

    def take(self, topic: str) -> Optional[Any]:
        """Take the latest message from a topic (polling)."""
        if topic in self.topics and self.topics[topic]:
            return self.topics[topic][-1]["data"]
        return None

    def get_history(self, topic: str, limit: int = 10) -> List[Any]:
        """Get recent messages from a topic."""
        if topic not in self.topics:
            return []
        return self.topics[topic][-limit:]


class SimulatedLlmPort:
    """
    Simulated LLM port for testing.

    Can operate in different modes:
    - "mock": Returns predefined responses based on pattern matching
    - "real": Uses actual LLM (requires API key)
    - "hybrid": Uses mock for simple cases, real for complex
    """

    def __init__(
        self,
        mode: str = "mock",
        mock_responses: Optional[Dict[str, str]] = None,
    ):
        self.mode = mode
        self.mock_responses = mock_responses or self._default_mock_responses()
        self.call_log: List[Dict[str, Any]] = []
        self._real_client = None

    @staticmethod
    def _default_mock_responses() -> Dict[str, str]:
        """Default mock responses for common patterns."""
        return {
            r"牛奶|milk": '{"intent": "find_product", "product": "牛奶", "confidence": 0.95}',
            r"薯片|chips": '{"intent": "find_product", "product": "薯片", "confidence": 0.95}',
            r"帮.*拿|reach|取": '{"intent": "fetch_product", "action": "reach_high", "confidence": 0.9}',
            r"在哪|where|位置": '{"intent": "find_product", "confidence": 0.85}',
            r"多少钱|price|价格": '{"intent": "query_price", "confidence": 0.9}',
            r"补货|restock": '{"intent": "restock", "confidence": 0.95}',
            r"清洁|clean|spill": '{"intent": "clean", "confidence": 0.9}',
        }

    def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.2,
    ) -> Dict[str, Any]:
        """
        Send a chat completion request.

        Args:
            messages: List of {"role": "...", "content": "..."}
            temperature: Sampling temperature

        Returns:
            {"content": "...", "usage": {...}}
        """
        import re

        # Log the call
        self.call_log.append({
            "messages": messages,
            "temperature": temperature,
            "timestamp": len(self.call_log),
        })

        if self.mode == "mock":
            return self._mock_response(messages)
        elif self.mode == "real":
            return self._real_response(messages, temperature)
        else:  # hybrid
            if self._is_simple_query(messages):
                return self._mock_response(messages)
            return self._real_response(messages, temperature)

    def _mock_response(self, messages: List[Dict[str, str]]) -> Dict[str, Any]:
        """Generate a mock response based on pattern matching."""
        import re

        last_content = messages[-1].get("content", "") if messages else ""

        for pattern, response in self.mock_responses.items():
            if re.search(pattern, last_content, re.IGNORECASE):
                return {
                    "content": response,
                    "usage": {"prompt_tokens": 10, "completion_tokens": 20},
                }

        # Default response
        return {
            "content": '{"intent": "unknown", "confidence": 0.5}',
            "usage": {"prompt_tokens": 10, "completion_tokens": 10},
        }

    def _real_response(
        self,
        messages: List[Dict[str, str]],
        temperature: float,
    ) -> Dict[str, Any]:
        """Get response from real LLM."""
        # Placeholder - would use actual LLM client
        raise NotImplementedError("Real LLM mode not implemented in test framework")

    def _is_simple_query(self, messages: List[Dict[str, str]]) -> bool:
        """Check if query can be handled by mock."""
        last_content = messages[-1].get("content", "") if messages else ""
        return len(last_content) < 100  # Simple heuristic

    def add_mock_response(self, pattern: str, response: str):
        """Add a custom mock response pattern."""
        self.mock_responses[pattern] = response

    def get_call_log(self) -> List[Dict[str, Any]]:
        """Get the log of all LLM calls."""
        return self.call_log

    def clear_log(self):
        """Clear the call log."""
        self.call_log.clear()
