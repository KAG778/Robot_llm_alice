"""
Metrics collector for scenario tests.

Phase 1: Basic metrics collection and storage.
Will be expanded with dimension-specific collectors in Phase 2.
"""

from dataclasses import dataclass, field
from typing import Any, Dict, List, Optional, TYPE_CHECKING

if TYPE_CHECKING:
    from ..world import SupermarketWorld


@dataclass
class MetricPoint:
    """A single metric data point."""
    timestamp: float
    dimension: str      # "completion" | "timing" | "consistency" | "behavior" | "health"
    name: str           # Specific metric name
    value: Any
    tags: Dict[str, str] = field(default_factory=dict)


@dataclass
class TaskRecord:
    """Record of a task execution."""
    task_id: str
    task_type: str
    started_at: float
    completed_at: Optional[float] = None
    status: str = "pending"  # "pending" | "in_progress" | "completed" | "failed" | "paused"
    failure_reason: Optional[str] = None


class MetricsCollector:
    """
    Collects metrics during scenario execution.

    Phase 1 implementation focuses on basic data collection.
    Phase 2 will add dimension-specific collectors and analysis.
    """

    def __init__(self):
        self.points: List[MetricPoint] = []
        self.tasks: Dict[str, TaskRecord] = {}
        self._last_collect_time = 0.0

    def collect(
        self,
        timestamp: float,
        world: "SupermarketWorld",
        brain: Optional[Any] = None,
    ):
        """
        Collect metrics for the current tick.

        Args:
            timestamp: Current simulated time
            world: The world model
            brain: Optional brain system adapter
        """
        self._last_collect_time = timestamp

        # Health metrics - robot state
        self.points.append(MetricPoint(
            timestamp=timestamp,
            dimension="health",
            name="battery_level",
            value=world.robot.battery,
        ))

        self.points.append(MetricPoint(
            timestamp=timestamp,
            dimension="health",
            name="robot_status",
            value=world.robot.status.value,
        ))

        # Customer metrics
        for customer in world.customers.values():
            self.points.append(MetricPoint(
                timestamp=timestamp,
                dimension="timing",
                name="customer_patience",
                value=customer.patience,
                tags={"customer_id": customer.id},
            ))

            if customer.wait_start_time is not None:
                wait_time = timestamp - customer.wait_start_time
                self.points.append(MetricPoint(
                    timestamp=timestamp,
                    dimension="timing",
                    name="customer_wait_time",
                    value=wait_time,
                    tags={"customer_id": customer.id},
                ))

        # Inventory metrics
        low_stock_count = len(world.get_low_stock_shelves())
        self.points.append(MetricPoint(
            timestamp=timestamp,
            dimension="completion",
            name="low_stock_shelves",
            value=low_stock_count,
        ))

    # =========================================================================
    # Task Tracking
    # =========================================================================

    def start_task(self, task_id: str, task_type: str, timestamp: float):
        """Record task start."""
        self.tasks[task_id] = TaskRecord(
            task_id=task_id,
            task_type=task_type,
            started_at=timestamp,
            status="in_progress",
        )

    def complete_task(self, task_id: str, timestamp: float):
        """Record task completion."""
        if task_id in self.tasks:
            self.tasks[task_id].completed_at = timestamp
            self.tasks[task_id].status = "completed"

    def fail_task(self, task_id: str, timestamp: float, reason: str = ""):
        """Record task failure."""
        if task_id in self.tasks:
            self.tasks[task_id].completed_at = timestamp
            self.tasks[task_id].status = "failed"
            self.tasks[task_id].failure_reason = reason

    def pause_task(self, task_id: str, timestamp: float):
        """Record task pause."""
        if task_id in self.tasks:
            self.tasks[task_id].status = "paused"

    def resume_task(self, task_id: str, timestamp: float):
        """Record task resume."""
        if task_id in self.tasks:
            self.tasks[task_id].status = "in_progress"

    # =========================================================================
    # Queries
    # =========================================================================

    def get_task(self, task_id: str) -> Optional[TaskRecord]:
        """Get task record by ID."""
        return self.tasks.get(task_id)

    def find_tasks(self, pattern: str) -> List[TaskRecord]:
        """Find tasks matching a pattern."""
        import re
        regex = re.compile(pattern)
        return [t for t in self.tasks.values() if regex.search(t.task_id) or regex.search(t.task_type)]

    def get_points(
        self,
        dimension: Optional[str] = None,
        name: Optional[str] = None,
        start_time: Optional[float] = None,
        end_time: Optional[float] = None,
    ) -> List[MetricPoint]:
        """Query metric points with optional filters."""
        points = self.points

        if dimension:
            points = [p for p in points if p.dimension == dimension]
        if name:
            points = [p for p in points if p.name == name]
        if start_time is not None:
            points = [p for p in points if p.timestamp >= start_time]
        if end_time is not None:
            points = [p for p in points if p.timestamp <= end_time]

        return points

    def get_latest(self, dimension: str, name: str) -> Optional[MetricPoint]:
        """Get the most recent metric point."""
        points = self.get_points(dimension=dimension, name=name)
        return points[-1] if points else None

    # =========================================================================
    # Summary Statistics
    # =========================================================================

    def get_completion_summary(self) -> Dict[str, Any]:
        """Get task completion summary."""
        completed = [t for t in self.tasks.values() if t.status == "completed"]
        failed = [t for t in self.tasks.values() if t.status == "failed"]
        total = len(self.tasks)

        return {
            "total_tasks": total,
            "completed": len(completed),
            "failed": len(failed),
            "success_rate": len(completed) / total if total > 0 else 1.0,
            "failure_reasons": [t.failure_reason for t in failed if t.failure_reason],
        }

    def get_timing_summary(self) -> Dict[str, Any]:
        """Get timing summary."""
        wait_times = [
            p.value for p in self.points
            if p.dimension == "timing" and p.name == "customer_wait_time"
        ]

        if not wait_times:
            return {"avg_wait": 0, "max_wait": 0, "samples": 0}

        return {
            "avg_wait": sum(wait_times) / len(wait_times),
            "max_wait": max(wait_times),
            "samples": len(wait_times),
        }

    def get_health_summary(self) -> Dict[str, Any]:
        """Get health summary."""
        battery_points = [
            p.value for p in self.points
            if p.dimension == "health" and p.name == "battery_level"
        ]

        if not battery_points:
            return {"min_battery": 100, "final_battery": 100}

        return {
            "min_battery": min(battery_points),
            "final_battery": battery_points[-1] if battery_points else 100,
        }

    # =========================================================================
    # Serialization
    # =========================================================================

    def snapshot(self) -> Dict[str, Any]:
        """Create a snapshot of current metrics state."""
        return {
            "points_count": len(self.points),
            "tasks": {
                tid: {
                    "task_id": t.task_id,
                    "task_type": t.task_type,
                    "started_at": t.started_at,
                    "completed_at": t.completed_at,
                    "status": t.status,
                    "failure_reason": t.failure_reason,
                }
                for tid, t in self.tasks.items()
            },
            "completion": self.get_completion_summary(),
            "timing": self.get_timing_summary(),
            "health": self.get_health_summary(),
        }

    def restore(self, data: Dict[str, Any]):
        """Restore from a snapshot (partial - tasks only for now)."""
        for tid, t_data in data.get("tasks", {}).items():
            self.tasks[tid] = TaskRecord(
                task_id=t_data["task_id"],
                task_type=t_data["task_type"],
                started_at=t_data["started_at"],
                completed_at=t_data.get("completed_at"),
                status=t_data.get("status", "pending"),
                failure_reason=t_data.get("failure_reason"),
            )
