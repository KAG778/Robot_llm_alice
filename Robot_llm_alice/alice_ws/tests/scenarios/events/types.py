"""
Event type definitions for the scenario test framework.

Events represent things that happen in the simulated world that may
require the robot to respond.
"""

from dataclasses import dataclass, field
from enum import Enum
from typing import Any, Dict, List, Optional
import uuid


class EventCategory(Enum):
    """Categories of world events."""
    CUSTOMER = "customer"       # Customer-related events
    INVENTORY = "inventory"     # Stock and product events
    ANOMALY = "anomaly"        # Unexpected situations
    MAINTENANCE = "maintenance" # Scheduled maintenance tasks
    SYSTEM = "system"          # System-level events (shift start, etc.)


class EventPriority:
    """Standard priority levels (higher = more urgent)."""
    LOW = 1           # Background tasks
    NORMAL = 2        # Regular tasks
    HIGH = 3          # Important but not urgent
    URGENT = 4        # Needs quick response
    CRITICAL = 5      # Emergency, immediate response


@dataclass
class WorldEvent:
    """
    Base class for all world events.

    Events are things that happen in the simulated world and may require
    the robot to take action.
    """
    id: str = field(default_factory=lambda: f"evt_{uuid.uuid4().hex[:8]}")
    category: EventCategory = EventCategory.SYSTEM
    event_type: str = "generic"
    timestamp: float = 0.0          # Simulated time when event occurs
    priority: int = EventPriority.NORMAL
    payload: Dict[str, Any] = field(default_factory=dict)
    source: str = "script"          # "script" | "stochastic" | "interactive"
    handled: bool = False           # Whether the event has been processed

    def __lt__(self, other: "WorldEvent") -> bool:
        """For priority queue ordering (higher priority first, then earlier time)."""
        if self.priority != other.priority:
            return self.priority > other.priority  # Higher priority first
        return self.timestamp < other.timestamp     # Earlier time first


# =============================================================================
# Customer Events
# =============================================================================

@dataclass
class CustomerAskHelpEvent(WorldEvent):
    """A customer is asking for help."""
    category: EventCategory = field(default=EventCategory.CUSTOMER, init=False)
    event_type: str = field(default="customer_ask_help", init=False)

    customer_id: str = ""
    request_type: str = ""  # "find_product" | "reach_high" | "question" | "complaint"
    content: str = ""       # Natural language content of the request
    target_product: Optional[str] = None  # SKU if asking about a specific product

    def __post_init__(self):
        self.payload = {
            "customer_id": self.customer_id,
            "request_type": self.request_type,
            "content": self.content,
            "target_product": self.target_product,
        }


@dataclass
class CustomerArrivedEvent(WorldEvent):
    """A new customer has entered the store."""
    category: EventCategory = field(default=EventCategory.CUSTOMER, init=False)
    event_type: str = field(default="customer_arrived", init=False)

    customer_id: str = ""
    entry_point: str = "entrance"
    intent: Optional[str] = None  # What they came to do

    def __post_init__(self):
        self.payload = {
            "customer_id": self.customer_id,
            "entry_point": self.entry_point,
            "intent": self.intent,
        }


@dataclass
class CustomerLeftEvent(WorldEvent):
    """A customer has left the store."""
    category: EventCategory = field(default=EventCategory.CUSTOMER, init=False)
    event_type: str = field(default="customer_left", init=False)

    customer_id: str = ""
    satisfaction: float = 1.0  # 0-1, how satisfied they were
    reason: str = ""           # "completed" | "impatient" | "not_found"

    def __post_init__(self):
        self.payload = {
            "customer_id": self.customer_id,
            "satisfaction": self.satisfaction,
            "reason": self.reason,
        }


@dataclass
class CustomerImpatientEvent(WorldEvent):
    """A customer is becoming impatient."""
    category: EventCategory = field(default=EventCategory.CUSTOMER, init=False)
    event_type: str = field(default="customer_impatient", init=False)
    priority: int = field(default=EventPriority.HIGH, init=False)

    customer_id: str = ""
    wait_time: float = 0.0  # How long they've been waiting
    patience_level: float = 0.5  # Current patience (0-1)

    def __post_init__(self):
        self.payload = {
            "customer_id": self.customer_id,
            "wait_time": self.wait_time,
            "patience_level": self.patience_level,
        }


# =============================================================================
# Inventory Events
# =============================================================================

@dataclass
class LowStockEvent(WorldEvent):
    """A product is running low on stock."""
    category: EventCategory = field(default=EventCategory.INVENTORY, init=False)
    event_type: str = field(default="low_stock", init=False)

    shelf_id: str = ""
    product_sku: str = ""
    current_quantity: int = 0
    threshold: int = 3

    def __post_init__(self):
        self.payload = {
            "shelf_id": self.shelf_id,
            "product_sku": self.product_sku,
            "current_quantity": self.current_quantity,
            "threshold": self.threshold,
        }


@dataclass
class OutOfStockEvent(WorldEvent):
    """A product is completely out of stock."""
    category: EventCategory = field(default=EventCategory.INVENTORY, init=False)
    event_type: str = field(default="out_of_stock", init=False)
    priority: int = field(default=EventPriority.HIGH, init=False)

    shelf_id: str = ""
    product_sku: str = ""
    product_name: str = ""

    def __post_init__(self):
        self.payload = {
            "shelf_id": self.shelf_id,
            "product_sku": self.product_sku,
            "product_name": self.product_name,
        }


@dataclass
class ExpiryAlertEvent(WorldEvent):
    """A product is nearing or past expiry."""
    category: EventCategory = field(default=EventCategory.INVENTORY, init=False)
    event_type: str = field(default="expiry_alert", init=False)

    shelf_id: str = ""
    product_sku: str = ""
    expiry_date: str = ""
    days_until_expiry: int = 0

    def __post_init__(self):
        self.payload = {
            "shelf_id": self.shelf_id,
            "product_sku": self.product_sku,
            "expiry_date": self.expiry_date,
            "days_until_expiry": self.days_until_expiry,
        }


# =============================================================================
# Anomaly Events
# =============================================================================

@dataclass
class AnomalyEvent(WorldEvent):
    """An anomaly has been detected in the store."""
    category: EventCategory = field(default=EventCategory.ANOMALY, init=False)
    event_type: str = field(default="anomaly", init=False)

    anomaly_type: str = ""  # "spill" | "obstacle" | "suspicious_behavior" | "damage"
    location_x: float = 0.0
    location_y: float = 0.0
    zone_id: str = ""
    severity: str = "medium"  # "low" | "medium" | "high"
    description: str = ""

    def __post_init__(self):
        # Set priority based on severity
        if self.severity == "high":
            self.priority = EventPriority.URGENT
        elif self.severity == "medium":
            self.priority = EventPriority.HIGH
        else:
            self.priority = EventPriority.NORMAL

        self.payload = {
            "anomaly_type": self.anomaly_type,
            "location": {"x": self.location_x, "y": self.location_y},
            "zone_id": self.zone_id,
            "severity": self.severity,
            "description": self.description,
        }


@dataclass
class SpillEvent(AnomalyEvent):
    """Liquid spill detected."""
    anomaly_type: str = field(default="spill", init=False)

    spill_size: str = "small"  # "small" | "medium" | "large"

    def __post_init__(self):
        super().__post_init__()
        self.payload["spill_size"] = self.spill_size


@dataclass
class ObstacleEvent(AnomalyEvent):
    """Obstacle blocking path detected."""
    anomaly_type: str = field(default="obstacle", init=False)

    obstacle_type: str = ""  # "fallen_product" | "cart" | "debris"
    blocking_path: bool = True

    def __post_init__(self):
        super().__post_init__()
        self.payload["obstacle_type"] = self.obstacle_type
        self.payload["blocking_path"] = self.blocking_path


# =============================================================================
# Maintenance Events
# =============================================================================

@dataclass
class ScheduledTaskEvent(WorldEvent):
    """A scheduled maintenance task should start."""
    category: EventCategory = field(default=EventCategory.MAINTENANCE, init=False)
    event_type: str = field(default="scheduled_task", init=False)

    task_type: str = ""  # "patrol" | "clean" | "inventory_check" | "charge"
    zone_ids: List[str] = field(default_factory=list)  # Zones to cover
    deadline: Optional[float] = None  # Must complete by this time

    def __post_init__(self):
        self.payload = {
            "task_type": self.task_type,
            "zone_ids": self.zone_ids,
            "deadline": self.deadline,
        }


@dataclass
class BatteryLowEvent(WorldEvent):
    """Robot battery is running low."""
    category: EventCategory = field(default=EventCategory.MAINTENANCE, init=False)
    event_type: str = field(default="battery_low", init=False)
    priority: int = field(default=EventPriority.HIGH, init=False)

    current_level: float = 0.0
    threshold: float = 20.0

    def __post_init__(self):
        if self.current_level < 10:
            self.priority = EventPriority.CRITICAL
        self.payload = {
            "current_level": self.current_level,
            "threshold": self.threshold,
        }


# =============================================================================
# System Events
# =============================================================================

@dataclass
class SystemEvent(WorldEvent):
    """A system-level event (shift changes, store open/close, etc.)."""
    category: EventCategory = field(default=EventCategory.SYSTEM, init=False)

    # event_type set by caller: "shift_start" | "shift_end" | "store_open" |
    #                           "store_close" | "rush_hour_start" | "rush_hour_end"


@dataclass
class ShiftStartEvent(SystemEvent):
    """A new shift is starting."""
    event_type: str = field(default="shift_start", init=False)

    shift_name: str = ""  # "morning" | "afternoon" | "evening" | "night"
    tasks: List[str] = field(default_factory=list)  # Tasks to perform this shift

    def __post_init__(self):
        self.payload = {
            "shift_name": self.shift_name,
            "tasks": self.tasks,
        }


@dataclass
class RushHourEvent(SystemEvent):
    """Rush hour is starting or ending."""

    is_starting: bool = True  # True = starting, False = ending
    expected_customer_rate: float = 1.0  # Multiplier for customer arrival rate

    def __post_init__(self):
        self.event_type = "rush_hour_start" if self.is_starting else "rush_hour_end"
        self.payload = {
            "is_starting": self.is_starting,
            "expected_customer_rate": self.expected_customer_rate,
        }
