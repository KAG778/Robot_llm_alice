"""
Entity definitions for the supermarket world model.

Defines all entities that exist in the simulated environment:
- Spatial: Position, Zone
- Fixtures: Shelf, ShelfSlot
- Items: Product
- Actors: Customer, Robot
"""

from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


# =============================================================================
# Enums
# =============================================================================

class ZoneType(Enum):
    """Types of zones in the supermarket."""
    ENTRANCE = "entrance"
    AISLE = "aisle"
    CHECKOUT = "checkout"
    STORAGE = "storage"
    CHARGING = "charging"
    SERVICE = "service"  # Customer service area


class CustomerState(Enum):
    """Customer behavior states."""
    ENTERING = "entering"       # Just entered the store
    BROWSING = "browsing"       # Looking at products
    WAITING_HELP = "waiting_help"  # Waiting for robot assistance
    FOLLOWING = "following"     # Following the robot
    SATISFIED = "satisfied"     # Got help, satisfied
    LEAVING = "leaving"         # Heading to exit


class RobotStatus(Enum):
    """Robot operational status."""
    IDLE = "idle"
    MOVING = "moving"
    MANIPULATING = "manipulating"
    SPEAKING = "speaking"
    CHARGING = "charging"
    ERROR = "error"


# =============================================================================
# Spatial Entities
# =============================================================================

@dataclass
class Position:
    """2D position in the supermarket."""
    x: float
    y: float
    zone: str = ""  # Zone ID this position belongs to

    def distance_to(self, other: "Position") -> float:
        """Calculate Euclidean distance to another position."""
        return ((self.x - other.x) ** 2 + (self.y - other.y) ** 2) ** 0.5

    def __eq__(self, other: object) -> bool:
        if not isinstance(other, Position):
            return False
        return abs(self.x - other.x) < 0.01 and abs(self.y - other.y) < 0.01

    def __hash__(self) -> int:
        return hash((round(self.x, 2), round(self.y, 2)))


@dataclass
class Zone:
    """A named area in the supermarket."""
    id: str
    name: str
    zone_type: ZoneType
    bounds: Tuple[Position, Position]  # (min_corner, max_corner)
    shelves: List[str] = field(default_factory=list)  # Shelf IDs in this zone

    def contains(self, pos: Position) -> bool:
        """Check if a position is within this zone."""
        min_pos, max_pos = self.bounds
        return (min_pos.x <= pos.x <= max_pos.x and
                min_pos.y <= pos.y <= max_pos.y)

    @property
    def center(self) -> Position:
        """Get the center position of this zone."""
        min_pos, max_pos = self.bounds
        return Position(
            x=(min_pos.x + max_pos.x) / 2,
            y=(min_pos.y + max_pos.y) / 2,
            zone=self.id
        )


# =============================================================================
# Fixture Entities
# =============================================================================

@dataclass
class ShelfSlot:
    """A single slot on a shelf that can hold products."""
    index: int
    product_sku: Optional[str] = None
    quantity: int = 0
    max_quantity: int = 10
    height: str = "middle"  # "low" | "middle" | "high"


@dataclass
class Shelf:
    """A shelf unit containing multiple slots."""
    id: str
    zone_id: str
    position: Position
    slots: List[ShelfSlot] = field(default_factory=list)
    category: str = ""  # Product category this shelf holds

    def get_slot_by_sku(self, sku: str) -> Optional[ShelfSlot]:
        """Find a slot containing the given SKU."""
        for slot in self.slots:
            if slot.product_sku == sku:
                return slot
        return None

    def get_total_quantity(self, sku: str) -> int:
        """Get total quantity of a SKU on this shelf."""
        return sum(s.quantity for s in self.slots if s.product_sku == sku)

    def is_low_stock(self, threshold: int = 3) -> List[ShelfSlot]:
        """Get slots with low stock."""
        return [s for s in self.slots
                if s.product_sku and s.quantity <= threshold]


# =============================================================================
# Item Entities
# =============================================================================

@dataclass
class Product:
    """A product in the supermarket."""
    sku: str
    name: str
    category: str  # "dairy", "snacks", "beverages", "household", etc.
    price: float = 0.0
    shelf_id: str = ""
    slot_index: int = 0
    quantity: int = 0
    expiry_date: Optional[datetime] = None
    attributes: Dict[str, Any] = field(default_factory=dict)  # color, size, etc.

    @property
    def is_expired(self) -> bool:
        """Check if product is expired."""
        if self.expiry_date is None:
            return False
        return datetime.now() > self.expiry_date

    @property
    def location_description(self) -> str:
        """Human-readable location description."""
        return f"货架{self.shelf_id}"


# =============================================================================
# Actor Entities
# =============================================================================

@dataclass
class Customer:
    """A customer in the supermarket."""
    id: str
    position: Position
    state: CustomerState = CustomerState.ENTERING
    patience: float = 1.0  # 0-1, decreases while waiting
    intent: Optional[str] = None  # "find_product", "need_help_reach", "question"
    target_product: Optional[str] = None  # SKU they're looking for
    request_content: Optional[str] = None  # What they asked
    wait_start_time: Optional[float] = None  # When they started waiting

    def start_waiting(self, current_time: float):
        """Mark that customer started waiting for help."""
        self.state = CustomerState.WAITING_HELP
        self.wait_start_time = current_time

    def update_patience(self, current_time: float, decay_rate: float = 0.01):
        """Update patience based on wait time."""
        if self.wait_start_time is not None:
            wait_duration = current_time - self.wait_start_time
            self.patience = max(0.0, 1.0 - wait_duration * decay_rate)

    @property
    def is_impatient(self) -> bool:
        """Check if customer has run out of patience."""
        return self.patience <= 0.2


@dataclass
class RobotState:
    """State of the robot in the supermarket."""
    position: Position
    battery: float = 100.0  # 0-100
    status: RobotStatus = RobotStatus.IDLE
    payload: Optional[str] = None  # SKU of held item
    current_task_id: Optional[str] = None
    speed: float = 1.0  # meters per second

    # Arm state (simplified)
    gripper_open: bool = True
    arm_position: str = "home"  # "home", "extended", "raised"

    def consume_battery(self, amount: float):
        """Consume battery, clamped to 0."""
        self.battery = max(0.0, self.battery - amount)

    def charge(self, amount: float):
        """Charge battery, clamped to 100."""
        self.battery = min(100.0, self.battery + amount)

    @property
    def is_low_battery(self) -> bool:
        """Check if battery is critically low."""
        return self.battery < 20.0

    @property
    def needs_charging(self) -> bool:
        """Check if robot should seek charging."""
        return self.battery < 30.0


# =============================================================================
# Speech Record
# =============================================================================

@dataclass
class SpeechRecord:
    """Record of robot speech output."""
    text: str
    timestamp: float
    target_customer_id: Optional[str] = None
