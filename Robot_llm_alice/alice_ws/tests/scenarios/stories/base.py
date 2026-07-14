"""
Base classes for story definitions.

Stories define scenario test cases at different levels of complexity.
"""

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..world import SupermarketWorld
    from ..events.types import WorldEvent
    from ..metrics.collector import MetricsCollector


@dataclass
class StoryMeta:
    """Metadata for a story."""
    id: str
    name: str
    level: int                    # 1-4 (single task → full day)
    duration_minutes: float       # Expected scenario duration
    tags: List[str] = field(default_factory=list)
    dependencies: List[str] = field(default_factory=list)  # Other story IDs needed
    description: str = ""


@dataclass
class AssertionResult:
    """Result of an assertion check."""
    passed: bool
    assertion_name: str
    message: str
    details: Optional[Dict[str, Any]] = None

    def __bool__(self) -> bool:
        return self.passed


class Assertion(ABC):
    """
    Base class for test assertions.

    Assertions verify that the scenario met expected criteria.
    """

    @abstractmethod
    def check(
        self,
        metrics: "MetricsCollector",
        events: List[Any],
        world: "SupermarketWorld",
    ) -> AssertionResult:
        """
        Check if the assertion passes.

        Args:
            metrics: Metrics collected during the scenario
            events: Events that occurred during the scenario
            world: Final world state

        Returns:
            AssertionResult indicating pass/fail
        """
        pass


class Story(ABC):
    """
    Base class for scenario stories.

    A story defines:
    - Initial world setup
    - Script events (core plot points)
    - Stochastic event configuration (random disturbances)
    - Success criteria (assertions)
    """

    meta: StoryMeta

    @abstractmethod
    def setup(self, world: "SupermarketWorld") -> None:
        """
        Set up the initial world state for this story.

        Args:
            world: The world to configure
        """
        pass

    @abstractmethod
    def get_script_events(self) -> List["WorldEvent"]:
        """
        Get the predefined script events for this story.

        These are the core plot points that must happen.

        Returns:
            List of WorldEvent objects with timestamps
        """
        pass

    def get_stochastic_config(self) -> Optional[Dict[str, Any]]:
        """
        Get stochastic event configuration.

        Returns configuration for random event generation.
        For Phase 1, this is optional and defaults to None.

        Returns:
            Stochastic config dict or None
        """
        return None

    @abstractmethod
    def get_assertions(self) -> List[Assertion]:
        """
        Get the assertions that define success for this story.

        Returns:
            List of Assertion objects
        """
        pass


# =============================================================================
# Built-in Assertions (Phase 1)
# =============================================================================

class TaskCompleted(Assertion):
    """Assert that a task was completed within a timeout."""

    def __init__(self, task_pattern: str, timeout: float):
        self.task_pattern = task_pattern
        self.timeout = timeout

    def check(self, metrics, events, world) -> AssertionResult:
        matching_tasks = metrics.find_tasks(self.task_pattern)

        if not matching_tasks:
            return AssertionResult(
                passed=False,
                assertion_name="TaskCompleted",
                message=f"No tasks found matching '{self.task_pattern}'"
            )

        for task in matching_tasks:
            if task.status != "completed":
                return AssertionResult(
                    passed=False,
                    assertion_name="TaskCompleted",
                    message=f"Task {task.task_id} not completed (status: {task.status})"
                )

            duration = task.completed_at - task.started_at if task.completed_at else 0
            if duration > self.timeout:
                return AssertionResult(
                    passed=False,
                    assertion_name="TaskCompleted",
                    message=f"Task {task.task_id} exceeded timeout: {duration:.1f}s > {self.timeout}s"
                )

        return AssertionResult(
            passed=True,
            assertion_name="TaskCompleted",
            message=f"All {len(matching_tasks)} matching tasks completed in time"
        )


class RobotSaid(Assertion):
    """Assert that the robot said something matching a pattern."""

    def __init__(self, pattern: str):
        self.pattern = pattern

    def check(self, metrics, events, world) -> AssertionResult:
        import re

        regex = re.compile(self.pattern, re.IGNORECASE)

        for record in world.speech_records:
            if regex.search(record.text):
                return AssertionResult(
                    passed=True,
                    assertion_name="RobotSaid",
                    message=f"Robot said: '{record.text}' (matches '{self.pattern}')"
                )

        return AssertionResult(
            passed=False,
            assertion_name="RobotSaid",
            message=f"Robot never said anything matching '{self.pattern}'"
        )


class CustomerReached(Assertion):
    """Assert that a customer reached a target zone."""

    def __init__(self, customer_id: str, zone: str, timeout: float):
        self.customer_id = customer_id
        self.zone = zone
        self.timeout = timeout

    def check(self, metrics, events, world) -> AssertionResult:
        if self.customer_id not in world.customers:
            return AssertionResult(
                passed=False,
                assertion_name="CustomerReached",
                message=f"Customer {self.customer_id} not found in world"
            )

        customer = world.customers[self.customer_id]
        customer_zone = customer.position.zone

        if self.zone in customer_zone or customer_zone == self.zone:
            return AssertionResult(
                passed=True,
                assertion_name="CustomerReached",
                message=f"Customer {self.customer_id} at zone {customer_zone}"
            )

        return AssertionResult(
            passed=False,
            assertion_name="CustomerReached",
            message=f"Customer {self.customer_id} at zone {customer_zone}, expected {self.zone}"
        )


class NoStateLeaks(Assertion):
    """Assert no state leaks (simplified for Phase 1)."""

    def check(self, metrics, events, world) -> AssertionResult:
        # For Phase 1, check basic invariants
        issues = []

        # Check robot not stuck with payload
        if world.robot.payload is not None:
            issues.append(f"Robot still holding {world.robot.payload}")

        # Check all tasks are completed or failed (none in limbo)
        for task in metrics.tasks.values():
            if task.status == "in_progress":
                issues.append(f"Task {task.task_id} still in progress")

        if issues:
            return AssertionResult(
                passed=False,
                assertion_name="NoStateLeaks",
                message=f"State leaks detected: {', '.join(issues)}"
            )

        return AssertionResult(
            passed=True,
            assertion_name="NoStateLeaks",
            message="No state leaks detected"
        )


class BatteryAbove(Assertion):
    """Assert battery level is above threshold."""

    def __init__(self, percent: float, at_end: bool = True):
        self.threshold = percent
        self.at_end = at_end

    def check(self, metrics, events, world) -> AssertionResult:
        if self.at_end:
            level = world.robot.battery
        else:
            # Check minimum during run
            summary = metrics.get_health_summary()
            level = summary.get("min_battery", 100)

        passed = level >= self.threshold

        return AssertionResult(
            passed=passed,
            assertion_name="BatteryAbove",
            message=f"Battery: {level:.1f}% (threshold: {self.threshold}%)"
        )


class MaxWaitTime(Assertion):
    """Assert customer wait time doesn't exceed maximum."""

    def __init__(self, seconds: float):
        self.max_seconds = seconds

    def check(self, metrics, events, world) -> AssertionResult:
        summary = metrics.get_timing_summary()
        max_wait = summary.get("max_wait", 0)

        passed = max_wait <= self.max_seconds

        return AssertionResult(
            passed=passed,
            assertion_name="MaxWaitTime",
            message=f"Max wait: {max_wait:.1f}s (limit: {self.max_seconds}s)"
        )


class EventOccurred(Assertion):
    """Assert that an event of a specific type occurred."""

    def __init__(self, event_type: str):
        self.event_type = event_type

    def check(self, metrics, events, world) -> AssertionResult:
        for event in events:
            if hasattr(event, 'event_type') and event.event_type == self.event_type:
                return AssertionResult(
                    passed=True,
                    assertion_name="EventOccurred",
                    message=f"Event '{self.event_type}' occurred at t={event.timestamp:.1f}"
                )

        return AssertionResult(
            passed=False,
            assertion_name="EventOccurred",
            message=f"Event '{self.event_type}' never occurred"
        )


class RobotMovedTo(Assertion):
    """Assert that robot moved to a specific location."""

    def __init__(self, location: str):
        self.location = location

    def check(self, metrics, events, world) -> AssertionResult:
        # Check if robot is at or near the location
        target_pos = world.resolve_location(self.location)
        if target_pos is None:
            return AssertionResult(
                passed=False,
                assertion_name="RobotMovedTo",
                message=f"Location '{self.location}' not found"
            )

        current_pos = world.robot.position
        distance = current_pos.distance_to(target_pos)

        # Consider "at location" if within 1 meter
        passed = distance < 1.0

        return AssertionResult(
            passed=passed,
            assertion_name="RobotMovedTo",
            message=f"Robot at {current_pos.x:.1f},{current_pos.y:.1f} (distance to {self.location}: {distance:.1f}m)"
        )
