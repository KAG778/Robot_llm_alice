"""
Script-based event source.

Generates events from a predefined timeline (list of events with timestamps).
"""

from pathlib import Path
from typing import Any, Dict, List, Optional, TYPE_CHECKING

import yaml

from ..types import (
    WorldEvent,
    CustomerAskHelpEvent,
    CustomerArrivedEvent,
    LowStockEvent,
    AnomalyEvent,
    SpillEvent,
    SystemEvent,
    ShiftStartEvent,
    ScheduledTaskEvent,
)

if TYPE_CHECKING:
    from ...world import SupermarketWorld


class ScriptEventSource:
    """
    Event source that generates events from a predefined script.

    The script is a list of events with timestamps. Events are yielded
    when the simulation time reaches their timestamp.
    """

    def __init__(self, events: Optional[List[WorldEvent]] = None):
        self.events: List[WorldEvent] = events or []
        self.events.sort(key=lambda e: e.timestamp)
        self.current_index = 0

    @classmethod
    def from_yaml(cls, path: str) -> "ScriptEventSource":
        """Load events from a YAML file."""
        with open(path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        events = []
        for evt_data in data.get("events", []):
            event = cls._parse_event(evt_data)
            if event:
                events.append(event)

        return cls(events)

    @classmethod
    def from_list(cls, event_list: List[WorldEvent]) -> "ScriptEventSource":
        """Create from a list of WorldEvent objects."""
        return cls(event_list)

    @staticmethod
    def _parse_event(data: Dict[str, Any]) -> Optional[WorldEvent]:
        """Parse a single event from dict data."""
        event_type = data.get("type", data.get("event_type", ""))
        timestamp = data.get("timestamp", 0.0)
        priority = data.get("priority", 2)

        if event_type == "customer_ask_help":
            return CustomerAskHelpEvent(
                timestamp=timestamp,
                priority=priority,
                customer_id=data.get("customer_id", ""),
                request_type=data.get("request_type", ""),
                content=data.get("content", ""),
                target_product=data.get("target_product"),
            )

        elif event_type == "customer_arrived":
            return CustomerArrivedEvent(
                timestamp=timestamp,
                priority=priority,
                customer_id=data.get("customer_id", ""),
                entry_point=data.get("entry_point", "entrance"),
                intent=data.get("intent"),
            )

        elif event_type == "low_stock":
            return LowStockEvent(
                timestamp=timestamp,
                priority=priority,
                shelf_id=data.get("shelf_id", ""),
                product_sku=data.get("product_sku", ""),
                current_quantity=data.get("current_quantity", 0),
                threshold=data.get("threshold", 3),
            )

        elif event_type == "spill":
            return SpillEvent(
                timestamp=timestamp,
                priority=priority,
                location_x=data.get("location", {}).get("x", 0),
                location_y=data.get("location", {}).get("y", 0),
                zone_id=data.get("zone_id", ""),
                severity=data.get("severity", "medium"),
                spill_size=data.get("spill_size", "small"),
            )

        elif event_type == "anomaly":
            return AnomalyEvent(
                timestamp=timestamp,
                priority=priority,
                anomaly_type=data.get("anomaly_type", ""),
                location_x=data.get("location", {}).get("x", 0),
                location_y=data.get("location", {}).get("y", 0),
                zone_id=data.get("zone_id", ""),
                severity=data.get("severity", "medium"),
                description=data.get("description", ""),
            )

        elif event_type == "shift_start":
            return ShiftStartEvent(
                timestamp=timestamp,
                priority=priority,
                shift_name=data.get("shift_name", ""),
                tasks=data.get("tasks", []),
            )

        elif event_type == "scheduled_task":
            return ScheduledTaskEvent(
                timestamp=timestamp,
                priority=priority,
                task_type=data.get("task_type", ""),
                zone_ids=data.get("zone_ids", []),
                deadline=data.get("deadline"),
            )

        elif event_type in ("system", "rush_hour_start", "rush_hour_end"):
            return SystemEvent(
                timestamp=timestamp,
                priority=priority,
                event_type=event_type,
                payload=data.get("payload", {}),
            )

        # Generic event
        return WorldEvent(
            timestamp=timestamp,
            priority=priority,
            event_type=event_type,
            payload=data.get("payload", {}),
        )

    def generate(
        self,
        current_time: float,
        world: "SupermarketWorld"
    ) -> List[WorldEvent]:
        """
        Generate events for the current time.

        Returns all events whose timestamp has been reached.
        """
        events = []

        while (self.current_index < len(self.events) and
               self.events[self.current_index].timestamp <= current_time):
            event = self.events[self.current_index]
            if not event.handled:
                event.source = "script"
                events.append(event)
            self.current_index += 1

        return events

    def reset(self):
        """Reset the source to replay events."""
        self.current_index = 0
        for event in self.events:
            event.handled = False

    def add_event(self, event: WorldEvent):
        """Add an event to the script."""
        self.events.append(event)
        self.events.sort(key=lambda e: e.timestamp)

    def get_next_event_time(self) -> Optional[float]:
        """Get the timestamp of the next unhandled event."""
        if self.current_index < len(self.events):
            return self.events[self.current_index].timestamp
        return None

    def has_pending_events(self) -> bool:
        """Check if there are more events to generate."""
        return self.current_index < len(self.events)
