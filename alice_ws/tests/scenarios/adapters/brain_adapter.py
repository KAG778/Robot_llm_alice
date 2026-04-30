"""
Brain System Adapter for scenario testing.

Bridges the test framework with the actual Brain system,
allowing controlled testing with simulated ports.
"""

from typing import Any, Callable, Dict, List, Optional, TYPE_CHECKING

from .ports import SimulatedControllerPort, SimulatedTopicBus, SimulatedLlmPort

if TYPE_CHECKING:
    from ..world import SupermarketWorld
    from ..runtime.clock import SimulatedClock
    from ..events.types import WorldEvent


class BrainSystemAdapter:
    """
    Adapter that bridges the scenario test framework with the Brain system.

    Responsibilities:
    - Create simulated ports (controller, topic bus, LLM)
    - Convert world events to Brain system inputs
    - Expose Brain state for metrics collection
    - Provide tick() for stepping the Brain system

    For Phase 1, this is a minimal implementation that can be
    expanded to integrate with the real Brain system in later phases.
    """

    def __init__(
        self,
        world: "SupermarketWorld",
        clock: "SimulatedClock",
        llm_mode: str = "mock",
    ):
        self.world = world
        self.clock = clock

        # Create simulated ports
        self.controller_port = SimulatedControllerPort(world, clock)
        self.topic_bus = SimulatedTopicBus(world, clock)
        self.llm_port = SimulatedLlmPort(mode=llm_mode)

        # Brain state (simplified for Phase 1)
        self._status = "idle"  # "idle" | "planning" | "executing" | "paused"
        self._current_task_id: Optional[str] = None
        self._pending_events: List["WorldEvent"] = []
        self._processed_events: List["WorldEvent"] = []

        # Action queue
        self._action_queue: List[Dict[str, Any]] = []

        # Event handlers for different event types
        self._event_handlers: Dict[str, Callable] = {
            "customer_ask_help": self._handle_customer_ask_help,
            "customer_arrived": self._handle_customer_arrived,
            "low_stock": self._handle_low_stock,
            "anomaly": self._handle_anomaly,
        }

    # =========================================================================
    # Event Injection
    # =========================================================================

    def inject_event(self, event: "WorldEvent"):
        """
        Inject a world event into the Brain system.

        The event is converted to an appropriate Brain input
        and queued for processing.
        """
        self._pending_events.append(event)

        # If idle, start processing
        if self._status == "idle":
            self._status = "planning"

    def _handle_customer_ask_help(self, event: "WorldEvent"):
        """Handle customer help request."""
        from ..events.types import CustomerAskHelpEvent

        if isinstance(event, CustomerAskHelpEvent):
            # Use LLM to understand intent (simplified)
            response = self.llm_port.chat([
                {"role": "user", "content": event.content}
            ])

            # Generate action based on request type
            if event.request_type == "find_product":
                # Find product location and guide customer
                product = self.world.find_product_by_name(event.content)
                if product:
                    self._queue_action("GOTO", {"target": product.shelf_id})
                    self._queue_action("SAY", {
                        "text": f"{product.name}在{product.location_description}",
                        "customer_id": event.customer_id,
                    })
                else:
                    # Product not found, try to find from target_product SKU
                    if event.target_product and event.target_product in self.world.products:
                        product = self.world.products[event.target_product]
                        self._queue_action("GOTO", {"target": product.shelf_id})
                        self._queue_action("SAY", {
                            "text": f"{product.name}在{product.location_description}",
                            "customer_id": event.customer_id,
                        })
                    else:
                        # Still not found, apologize
                        self._queue_action("SAY", {
                            "text": "抱歉，我没有找到这个商品",
                            "customer_id": event.customer_id,
                        })

            elif event.request_type == "reach_high":
                # Help reach high item
                self._queue_action("SAY", {
                    "text": "好的，我来帮您",
                    "customer_id": event.customer_id,
                })
                # Would add PICK action here with proper item

    def _handle_customer_arrived(self, event: "WorldEvent"):
        """Handle new customer arrival."""
        # Greet if robot is idle and nearby
        if self._status == "idle":
            self._queue_action("SAY", {"text": "欢迎光临，请问有什么可以帮您？"})

    def _handle_low_stock(self, event: "WorldEvent"):
        """Handle low stock alert."""
        from ..events.types import LowStockEvent

        if isinstance(event, LowStockEvent):
            # Queue restock task (lower priority than customer requests)
            self._queue_action("GOTO", {"target": "storage"})
            self._queue_action("PICK", {"sku": event.product_sku})
            self._queue_action("GOTO", {"target": event.shelf_id})
            self._queue_action("PLACE", {"target": event.shelf_id})

    def _handle_anomaly(self, event: "WorldEvent"):
        """Handle anomaly detection."""
        from ..events.types import AnomalyEvent

        if isinstance(event, AnomalyEvent):
            if event.anomaly_type == "spill":
                self._queue_action("GOTO", {
                    "target": f"zone:{event.zone_id}"
                })
                self._queue_action("SAY", {"text": "检测到地面有液体，正在处理"})
                # Would trigger cleaning action

    def _queue_action(self, action_type: str, params: Dict[str, Any]):
        """Add an action to the queue."""
        self._action_queue.append({
            "type": action_type,
            "params": params,
        })

    # =========================================================================
    # Tick / Step
    # =========================================================================

    def tick(self):
        """
        Advance the Brain system by one step.

        Processes pending events and executes queued actions.
        """
        # Process pending events (process one per tick for better control)
        if self._pending_events:
            event = self._pending_events.pop(0)
            self._process_event(event)
            self._processed_events.append(event)

            # After processing event, set status based on queued actions
            if self._action_queue:
                self._status = "executing"
            else:
                self._status = "idle"

        # Execute queued actions (execute one per tick)
        if self._action_queue and self._status != "paused":
            self._status = "executing"
            action = self._action_queue.pop(0)
            self.controller_port.send_action(action["type"], action["params"])

            # If no more actions and no pending events, return to idle
            if not self._action_queue and not self._pending_events:
                self._status = "idle"

    def _process_event(self, event: "WorldEvent"):
        """Process a single event."""
        handler = self._event_handlers.get(event.event_type)
        if handler:
            handler(event)
        else:
            # Default: log and ignore
            pass

    # =========================================================================
    # State Queries
    # =========================================================================

    @property
    def is_idle(self) -> bool:
        """Check if the Brain is idle."""
        return (self._status == "idle" and
                not self._pending_events and
                not self._action_queue)

    @property
    def status(self) -> str:
        """Get current Brain status."""
        return self._status

    @property
    def current_task_id(self) -> Optional[str]:
        """Get current task ID."""
        return self._current_task_id

    def get_state(self) -> Dict[str, Any]:
        """Get Brain state for metrics collection."""
        return {
            "status": self._status,
            "current_task_id": self._current_task_id,
            "pending_events": len(self._pending_events),
            "action_queue_size": len(self._action_queue),
            "processed_events": len(self._processed_events),
        }

    # =========================================================================
    # Control
    # =========================================================================

    def pause(self):
        """Pause the Brain system."""
        self._status = "paused"

    def resume(self):
        """Resume the Brain system."""
        if self._action_queue:
            self._status = "executing"
        elif self._pending_events:
            self._status = "planning"
        else:
            self._status = "idle"

    def reset(self):
        """Reset Brain state."""
        self._status = "idle"
        self._current_task_id = None
        self._pending_events.clear()
        self._processed_events.clear()
        self._action_queue.clear()

    def shutdown(self):
        """Shutdown the Brain system."""
        self.reset()

    # =========================================================================
    # Audit / Debugging
    # =========================================================================

    def get_processed_events(self) -> List["WorldEvent"]:
        """Get list of processed events."""
        return self._processed_events

    def get_action_history(self) -> List[Dict[str, Any]]:
        """Get history of executed actions from controller port."""
        return [
            {
                "id": g.id,
                "action_type": g.action_type,
                "params": g.params,
                "status": g.status.value,
                "result": g.result,
            }
            for g in self.controller_port.completed_goals
        ]

    def get_speech_records(self) -> List[Dict[str, Any]]:
        """Get robot speech records from world."""
        return [
            {
                "text": r.text,
                "timestamp": r.timestamp,
                "target": r.target_customer_id,
            }
            for r in self.world.speech_records
        ]
