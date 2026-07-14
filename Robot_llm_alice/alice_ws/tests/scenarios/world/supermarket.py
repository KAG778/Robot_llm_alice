"""
SupermarketWorld - the main world model class.

Provides a unified interface for:
- Managing all entities (shelves, products, customers, robot)
- Spatial queries and navigation
- State serialization/deserialization
- World setup and manipulation for tests
"""

from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

import yaml

from .entities import (
    Customer,
    CustomerState,
    Position,
    Product,
    RobotState,
    RobotStatus,
    Shelf,
    ShelfSlot,
    SpeechRecord,
    Zone,
    ZoneType,
)
from .spatial import SpatialModel


@dataclass
class WorldConfig:
    """Configuration for world initialization."""
    num_zones: int = 3
    num_shelves: int = 5
    num_products: int = 20
    max_customers: int = 2
    robot_start_position: str = "entrance"
    robot_start_battery: float = 100.0


class SupermarketWorld:
    """
    The main world model representing a supermarket environment.

    Manages:
    - Zones and spatial layout
    - Shelves and products (inventory)
    - Customers
    - Robot state
    - Time (simulated)
    """

    def __init__(self, config: Optional[WorldConfig] = None):
        self.config = config or WorldConfig()

        # Spatial model
        self.spatial = SpatialModel()

        # Entities
        self.shelves: Dict[str, Shelf] = {}
        self.products: Dict[str, Product] = {}  # SKU -> Product
        self.customers: Dict[str, Customer] = {}

        # Robot
        self.robot = RobotState(
            position=Position(0, 0, "entrance"),
            battery=self.config.robot_start_battery
        )

        # Records
        self.speech_records: List[SpeechRecord] = []

        # Time
        self.current_time: float = 0.0  # Simulated time in seconds from midnight
        self.time_of_day: str = "00:00"

    # =========================================================================
    # Factory Methods
    # =========================================================================

    @classmethod
    def from_config(cls, config_path: str) -> "SupermarketWorld":
        """Load world from a YAML config file."""
        # Handle relative paths
        if not Path(config_path).is_absolute():
            base_dir = Path(__file__).parent / "configs"
            config_path = base_dir / config_path

        with open(config_path, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        world_config = WorldConfig(
            num_zones=data.get("zones", 3),
            num_shelves=data.get("shelves", 5),
            num_products=data.get("products", 20),
            max_customers=data.get("max_customers", 2),
            robot_start_position=data.get("robot_start_position", "entrance"),
            robot_start_battery=data.get("robot_start_battery", 100.0),
        )

        world = cls(world_config)

        # Load zones if defined
        if "zone_definitions" in data:
            for zone_data in data["zone_definitions"]:
                zone = Zone(
                    id=zone_data["id"],
                    name=zone_data["name"],
                    zone_type=ZoneType(zone_data["type"]),
                    bounds=(
                        Position(zone_data["bounds"]["min"]["x"],
                                zone_data["bounds"]["min"]["y"]),
                        Position(zone_data["bounds"]["max"]["x"],
                                zone_data["bounds"]["max"]["y"]),
                    ),
                    shelves=zone_data.get("shelves", []),
                )
                world.spatial.add_zone(zone)

        # Load named locations
        if "named_locations" in data:
            for name, loc in data["named_locations"].items():
                world.spatial.add_named_location(
                    name, Position(loc["x"], loc["y"], loc.get("zone", ""))
                )

        # Load shelves if defined
        if "shelf_definitions" in data:
            for shelf_data in data["shelf_definitions"]:
                shelf = Shelf(
                    id=shelf_data["id"],
                    zone_id=shelf_data["zone_id"],
                    position=Position(
                        shelf_data["position"]["x"],
                        shelf_data["position"]["y"],
                        shelf_data["zone_id"]
                    ),
                    category=shelf_data.get("category", ""),
                    slots=[
                        ShelfSlot(
                            index=i,
                            height=shelf_data.get("slot_heights", ["middle"] * 5)[i]
                            if i < len(shelf_data.get("slot_heights", []))
                            else "middle"
                        )
                        for i in range(shelf_data.get("num_slots", 5))
                    ],
                )
                world.add_shelf(shelf)

        # Load products if defined
        if "product_definitions" in data:
            for prod_data in data["product_definitions"]:
                product = Product(
                    sku=prod_data["sku"],
                    name=prod_data["name"],
                    category=prod_data.get("category", ""),
                    price=prod_data.get("price", 0.0),
                    shelf_id=prod_data.get("shelf_id", ""),
                    slot_index=prod_data.get("slot_index", 0),
                    quantity=prod_data.get("quantity", 10),
                )
                world.add_product(product)

        # Set robot start position
        start_pos = world.spatial.resolve_location(world_config.robot_start_position)
        if start_pos:
            world.robot.position = start_pos

        return world

    @classmethod
    def create_minimal(cls) -> "SupermarketWorld":
        """Create a minimal world for quick testing."""
        world = cls(WorldConfig(num_zones=3, num_shelves=5, num_products=20))

        # Create basic zones
        zones = [
            Zone("entrance", "入口", ZoneType.ENTRANCE,
                 (Position(0, 0), Position(5, 5)), []),
            Zone("aisle_A", "A货架区", ZoneType.AISLE,
                 (Position(5, 0), Position(15, 10)), ["A1", "A2", "A3"]),
            Zone("charging", "充电站", ZoneType.CHARGING,
                 (Position(0, 5), Position(5, 10)), []),
        ]
        for zone in zones:
            world.spatial.add_zone(zone)

        # Named locations
        world.spatial.add_named_location("entrance", Position(2.5, 2.5, "entrance"))
        world.spatial.add_named_location("charging_station", Position(2.5, 7.5, "charging"))

        # Create shelves in aisle_A
        for i, shelf_id in enumerate(["A1", "A2", "A3"]):
            shelf = Shelf(
                id=shelf_id,
                zone_id="aisle_A",
                position=Position(7 + i * 3, 5, "aisle_A"),
                category="dairy" if i == 0 else "snacks",
                slots=[ShelfSlot(index=j, height=["low", "middle", "high"][j % 3])
                       for j in range(5)],
            )
            world.add_shelf(shelf)

        # Add some products
        world.ensure_product("milk_001", name="牛奶", shelf="A1", slot=0, quantity=10)
        world.ensure_product("milk_002", name="酸奶", shelf="A1", slot=1, quantity=8)
        world.ensure_product("chips_001", name="薯片", shelf="A2", slot=0, quantity=15)
        world.ensure_product("cookies_001", name="饼干", shelf="A3", slot=2, quantity=12)

        # Set robot at entrance
        world.robot.position = Position(2.5, 2.5, "entrance")

        return world

    # =========================================================================
    # Entity Management
    # =========================================================================

    def add_shelf(self, shelf: Shelf):
        """Add a shelf to the world."""
        self.shelves[shelf.id] = shelf
        self.spatial.add_shelf_position(shelf.id, shelf.position)

    def add_product(self, product: Product):
        """Add a product to the world and place it on its shelf."""
        self.products[product.sku] = product

        # Place on shelf if specified
        if product.shelf_id and product.shelf_id in self.shelves:
            shelf = self.shelves[product.shelf_id]
            if product.slot_index < len(shelf.slots):
                slot = shelf.slots[product.slot_index]
                slot.product_sku = product.sku
                slot.quantity = product.quantity

    def ensure_product(
        self,
        sku: str,
        name: str = None,
        shelf: str = None,
        slot: int = 0,
        quantity: int = 10,
        category: str = "",
    ) -> Product:
        """Ensure a product exists with given parameters."""
        if sku in self.products:
            product = self.products[sku]
            if shelf:
                product.shelf_id = shelf
                product.slot_index = slot
            product.quantity = quantity
            # Update shelf slot
            if product.shelf_id in self.shelves:
                shelf_obj = self.shelves[product.shelf_id]
                if product.slot_index < len(shelf_obj.slots):
                    shelf_obj.slots[product.slot_index].product_sku = sku
                    shelf_obj.slots[product.slot_index].quantity = quantity
        else:
            product = Product(
                sku=sku,
                name=name or sku,
                category=category,
                shelf_id=shelf or "",
                slot_index=slot,
                quantity=quantity,
            )
            self.add_product(product)

        return product

    def spawn_customer(
        self,
        customer_id: str,
        position: str = "entrance",
        intent: str = None,
        patience: float = 1.0,
        target_product: str = None,
    ) -> Customer:
        """Spawn a new customer in the world."""
        pos = self.spatial.resolve_location(position) or Position(0, 0, "entrance")

        customer = Customer(
            id=customer_id,
            position=pos,
            state=CustomerState.ENTERING,
            patience=patience,
            intent=intent,
            target_product=target_product,
        )
        self.customers[customer_id] = customer
        return customer

    def remove_customer(self, customer_id: str):
        """Remove a customer from the world."""
        if customer_id in self.customers:
            del self.customers[customer_id]

    # =========================================================================
    # Queries
    # =========================================================================

    def find_product_by_name(self, name: str) -> Optional[Product]:
        """Find a product by name (fuzzy match)."""
        name_lower = name.lower()
        for product in self.products.values():
            if name_lower in product.name.lower():
                return product
        return None

    def find_product_by_sku(self, sku: str) -> Optional[Product]:
        """Find a product by SKU."""
        return self.products.get(sku)

    def get_product_location(self, sku: str) -> Optional[Position]:
        """Get the position of a product."""
        product = self.products.get(sku)
        if product and product.shelf_id:
            return self.spatial.resolve_location(product.shelf_id)
        return None

    def resolve_location(self, location: str) -> Optional[Position]:
        """Resolve a location name to a Position."""
        return self.spatial.resolve_location(location)

    def get_low_stock_shelves(self, threshold: int = 3) -> List[Shelf]:
        """Get shelves with low stock items."""
        return [s for s in self.shelves.values() if s.is_low_stock(threshold)]

    # =========================================================================
    # State Manipulation (for test setup)
    # =========================================================================

    def set_time(self, time_str: str):
        """Set the simulated time (HH:MM format)."""
        self.time_of_day = time_str
        parts = time_str.split(":")
        hours = int(parts[0])
        minutes = int(parts[1]) if len(parts) > 1 else 0
        self.current_time = hours * 3600 + minutes * 60

    def set_stock(self, sku: str, shelf: str, quantity: int):
        """Set stock level for a product."""
        if sku in self.products:
            product = self.products[sku]
            product.shelf_id = shelf
            product.quantity = quantity

            if shelf in self.shelves:
                shelf_obj = self.shelves[shelf]
                slot = shelf_obj.get_slot_by_sku(sku)
                if slot:
                    slot.quantity = quantity

    def robot_at(self, location: str, battery: float = None):
        """Set robot position and optionally battery."""
        pos = self.spatial.resolve_location(location)
        if pos:
            self.robot.position = pos
        if battery is not None:
            self.robot.battery = battery

    def scatter_low_stock(self, count: int):
        """Randomly set some products to low stock (for test setup)."""
        import random
        products = list(self.products.values())
        for product in random.sample(products, min(count, len(products))):
            product.quantity = random.randint(1, 3)
            if product.shelf_id in self.shelves:
                shelf = self.shelves[product.shelf_id]
                slot = shelf.get_slot_by_sku(product.sku)
                if slot:
                    slot.quantity = product.quantity

    def scatter_overnight_mess(self, count: int):
        """Create some anomalies for testing (placeholder)."""
        # Will be implemented when anomaly system is added
        pass

    def storage_has(self, sku: str, quantity: int):
        """Mark that storage has inventory for restocking."""
        # For now, just a marker - will be used by restock logic
        pass

    def load_full_inventory(self):
        """Reset all inventory to full levels."""
        for product in self.products.values():
            product.quantity = 10
            if product.shelf_id in self.shelves:
                shelf = self.shelves[product.shelf_id]
                slot = shelf.get_slot_by_sku(product.sku)
                if slot:
                    slot.quantity = slot.max_quantity

    # =========================================================================
    # Robot Actions (called by SimulatedControllerPort)
    # =========================================================================

    def move_robot_to(self, position: Position):
        """Move robot to a new position."""
        distance = self.robot.position.distance_to(position)
        self.robot.position = position
        self.robot.consume_battery(distance * 0.01)  # 1% per meter

    def record_robot_speech(self, text: str, timestamp: float,
                           target_customer: str = None):
        """Record something the robot said."""
        self.speech_records.append(SpeechRecord(
            text=text,
            timestamp=timestamp,
            target_customer_id=target_customer,
        ))

    def robot_pick(self, sku: str) -> bool:
        """Robot picks up an item."""
        if self.robot.payload is not None:
            return False  # Already holding something

        product = self.products.get(sku)
        if product and product.quantity > 0:
            product.quantity -= 1
            self.robot.payload = sku
            self.robot.gripper_open = False

            # Update shelf
            if product.shelf_id in self.shelves:
                shelf = self.shelves[product.shelf_id]
                slot = shelf.get_slot_by_sku(sku)
                if slot:
                    slot.quantity -= 1

            return True
        return False

    def robot_place(self, target: str = None) -> bool:
        """Robot places the held item."""
        if self.robot.payload is None:
            return False

        # If target is a customer, give to them
        # If target is a shelf, restock
        # For now, just release

        self.robot.payload = None
        self.robot.gripper_open = True
        return True

    # =========================================================================
    # Serialization
    # =========================================================================

    def serialize(self) -> Dict[str, Any]:
        """Serialize world state to a dictionary."""
        return {
            "current_time": self.current_time,
            "time_of_day": self.time_of_day,
            "spatial": self.spatial.serialize(),
            "shelves": {
                sid: {
                    "id": s.id,
                    "zone_id": s.zone_id,
                    "position": {"x": s.position.x, "y": s.position.y},
                    "category": s.category,
                    "slots": [
                        {
                            "index": slot.index,
                            "product_sku": slot.product_sku,
                            "quantity": slot.quantity,
                            "height": slot.height,
                        }
                        for slot in s.slots
                    ],
                }
                for sid, s in self.shelves.items()
            },
            "products": {
                sku: {
                    "sku": p.sku,
                    "name": p.name,
                    "category": p.category,
                    "shelf_id": p.shelf_id,
                    "slot_index": p.slot_index,
                    "quantity": p.quantity,
                }
                for sku, p in self.products.items()
            },
            "customers": {
                cid: {
                    "id": c.id,
                    "position": {"x": c.position.x, "y": c.position.y},
                    "state": c.state.value,
                    "patience": c.patience,
                    "intent": c.intent,
                    "target_product": c.target_product,
                }
                for cid, c in self.customers.items()
            },
            "robot": {
                "position": {"x": self.robot.position.x, "y": self.robot.position.y},
                "battery": self.robot.battery,
                "status": self.robot.status.value,
                "payload": self.robot.payload,
            },
            "speech_records": [
                {"text": r.text, "timestamp": r.timestamp,
                 "target_customer_id": r.target_customer_id}
                for r in self.speech_records
            ],
        }

    def deserialize(self, data: Dict[str, Any]):
        """Restore world state from a dictionary."""
        self.current_time = data.get("current_time", 0.0)
        self.time_of_day = data.get("time_of_day", "00:00")

        if "spatial" in data:
            self.spatial = SpatialModel.deserialize(data["spatial"])

        # Restore shelves
        self.shelves.clear()
        for sid, s_data in data.get("shelves", {}).items():
            shelf = Shelf(
                id=s_data["id"],
                zone_id=s_data["zone_id"],
                position=Position(s_data["position"]["x"], s_data["position"]["y"]),
                category=s_data.get("category", ""),
                slots=[
                    ShelfSlot(
                        index=slot["index"],
                        product_sku=slot.get("product_sku"),
                        quantity=slot.get("quantity", 0),
                        height=slot.get("height", "middle"),
                    )
                    for slot in s_data.get("slots", [])
                ],
            )
            self.shelves[sid] = shelf

        # Restore products
        self.products.clear()
        for sku, p_data in data.get("products", {}).items():
            self.products[sku] = Product(
                sku=p_data["sku"],
                name=p_data["name"],
                category=p_data.get("category", ""),
                shelf_id=p_data.get("shelf_id", ""),
                slot_index=p_data.get("slot_index", 0),
                quantity=p_data.get("quantity", 0),
            )

        # Restore customers
        self.customers.clear()
        for cid, c_data in data.get("customers", {}).items():
            self.customers[cid] = Customer(
                id=c_data["id"],
                position=Position(c_data["position"]["x"], c_data["position"]["y"]),
                state=CustomerState(c_data["state"]),
                patience=c_data.get("patience", 1.0),
                intent=c_data.get("intent"),
                target_product=c_data.get("target_product"),
            )

        # Restore robot
        if "robot" in data:
            r_data = data["robot"]
            self.robot = RobotState(
                position=Position(r_data["position"]["x"], r_data["position"]["y"]),
                battery=r_data.get("battery", 100.0),
                status=RobotStatus(r_data.get("status", "idle")),
                payload=r_data.get("payload"),
            )

        # Restore speech records
        self.speech_records = [
            SpeechRecord(
                text=r["text"],
                timestamp=r["timestamp"],
                target_customer_id=r.get("target_customer_id"),
            )
            for r in data.get("speech_records", [])
        ]
