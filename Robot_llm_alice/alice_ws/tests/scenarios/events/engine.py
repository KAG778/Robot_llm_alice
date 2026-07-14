"""
Event Engine - manages event sources and dispatches events.

The engine collects events from multiple sources (script, stochastic, interactive)
and provides them to the scenario runner in priority order.
"""

from queue import PriorityQueue, Queue
from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from .types import WorldEvent
from .sources.script import ScriptEventSource

if TYPE_CHECKING:
    from ..world import SupermarketWorld


class EventSource:
    """Base class for event sources."""

    def generate(
        self,
        current_time: float,
        world: "SupermarketWorld"
    ) -> List[WorldEvent]:
        """Generate events for the current time."""
        raise NotImplementedError


class EventEngine:
    """
    Event engine that manages multiple event sources.

    Collects events from:
    - Script sources (predefined timelines)
    - Stochastic sources (probability-based generation) - Phase 3
    - Interactive sources (manual injection) - Always available

    Events are returned in priority order (higher priority first,
    then earlier timestamp).
    """

    def __init__(self, world: "SupermarketWorld"):
        self.world = world
        self.sources: List[EventSource] = []
        self.injected_events: Queue[WorldEvent] = Queue()
        self.event_history: List[WorldEvent] = []
        self.event_handlers: Dict[str, List[Callable]] = {}

    # =========================================================================
    # Source Management
    # =========================================================================

    def add_script(self, events: List[WorldEvent]):
        """Add a script event source from a list of events."""
        source = ScriptEventSource.from_list(events)
        self.sources.append(source)

    def add_script_from_yaml(self, path: str):
        """Add a script event source from a YAML file."""
        source = ScriptEventSource.from_yaml(path)
        self.sources.append(source)

    def add_source(self, source: EventSource):
        """Add a custom event source."""
        self.sources.append(source)

    # =========================================================================
    # Interactive Injection
    # =========================================================================

    def inject(self, event: WorldEvent):
        """
        Inject an event immediately.

        This is used for:
        - Interactive testing (manual event injection)
        - Programmatic event injection during tests
        """
        event.source = "interactive"
        self.injected_events.put(event)

    def inject_customer_ask(
        self,
        customer_id: str,
        content: str,
        request_type: str = "question",
        priority: int = 3,
    ):
        """Convenience method to inject a customer help request."""
        from .types import CustomerAskHelpEvent

        event = CustomerAskHelpEvent(
            timestamp=self.world.current_time,
            priority=priority,
            customer_id=customer_id,
            request_type=request_type,
            content=content,
        )
        self.inject(event)

    # =========================================================================
    # Event Generation
    # =========================================================================

    def tick(self, current_time: float) -> List[WorldEvent]:
        """
        Get all events for the current time.

        Collects events from all sources and manual injections,
        returns them sorted by priority (higher first) then timestamp.
        """
        events: List[WorldEvent] = []

        # 1. Collect from all sources
        for source in self.sources:
            source_events = source.generate(current_time, self.world)
            events.extend(source_events)

        # 2. Collect manually injected events
        while not self.injected_events.empty():
            event = self.injected_events.get()
            # Update timestamp to current time if not set
            if event.timestamp == 0:
                event.timestamp = current_time
            events.append(event)

        # 3. Sort by priority (descending) then timestamp (ascending)
        events.sort(key=lambda e: (-e.priority, e.timestamp))

        # 4. Record in history
        self.event_history.extend(events)

        # 5. Trigger handlers
        for event in events:
            self._trigger_handlers(event)

        return events

    # =========================================================================
    # Event Handlers
    # =========================================================================

    def on(self, event_type: str, handler: Callable[[WorldEvent], None]):
        """Register an event handler for a specific event type."""
        if event_type not in self.event_handlers:
            self.event_handlers[event_type] = []
        self.event_handlers[event_type].append(handler)

    def _trigger_handlers(self, event: WorldEvent):
        """Trigger handlers for an event."""
        # Type-specific handlers
        if event.event_type in self.event_handlers:
            for handler in self.event_handlers[event.event_type]:
                handler(event)

        # Category handlers
        category_key = f"category:{event.category.value}"
        if category_key in self.event_handlers:
            for handler in self.event_handlers[category_key]:
                handler(event)

        # Global handlers
        if "*" in self.event_handlers:
            for handler in self.event_handlers["*"]:
                handler(event)

    # =========================================================================
    # Queries
    # =========================================================================

    def get_pending_events_count(self) -> int:
        """Get count of pending events across all sources."""
        count = self.injected_events.qsize()
        for source in self.sources:
            if isinstance(source, ScriptEventSource) and source.has_pending_events():
                count += len(source.events) - source.current_index
        return count

    def get_next_event_time(self) -> Optional[float]:
        """Get the timestamp of the next scheduled event."""
        next_times = []
        for source in self.sources:
            if isinstance(source, ScriptEventSource):
                t = source.get_next_event_time()
                if t is not None:
                    next_times.append(t)
        return min(next_times) if next_times else None

    def get_history(
        self,
        event_type: Optional[str] = None,
        category: Optional[str] = None,
    ) -> List[WorldEvent]:
        """Get event history, optionally filtered."""
        events = self.event_history

        if event_type:
            events = [e for e in events if e.event_type == event_type]

        if category:
            events = [e for e in events if e.category.value == category]

        return events

    # =========================================================================
    # State Management
    # =========================================================================

    def reset(self):
        """Reset the engine for replay."""
        for source in self.sources:
            if hasattr(source, "reset"):
                source.reset()
        self.event_history.clear()
        # Clear injection queue
        while not self.injected_events.empty():
            self.injected_events.get()

    def serialize(self) -> Dict[str, Any]:
        """Serialize engine state."""
        return {
            "event_history": [
                {
                    "id": e.id,
                    "event_type": e.event_type,
                    "category": e.category.value,
                    "timestamp": e.timestamp,
                    "priority": e.priority,
                    "payload": e.payload,
                    "source": e.source,
                    "handled": e.handled,
                }
                for e in self.event_history
            ],
        }
