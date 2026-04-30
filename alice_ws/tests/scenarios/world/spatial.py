"""
Spatial model - pathfinding and location resolution.

Provides:
- Location name resolution (e.g., "货架A3" -> Position)
- Path calculation between positions
- Zone management
"""

from dataclasses import dataclass, field
from typing import Dict, List, Optional, Tuple

from .entities import Position, Zone, ZoneType


@dataclass
class PathSegment:
    """A segment of a path between two positions."""
    start: Position
    end: Position
    distance: float
    zone_id: str

    @property
    def duration(self) -> float:
        """Estimated travel time at 1 m/s."""
        return self.distance


@dataclass
class Path:
    """A complete path from start to destination."""
    segments: List[PathSegment] = field(default_factory=list)

    @property
    def total_distance(self) -> float:
        """Total path distance."""
        return sum(s.distance for s in self.segments)

    @property
    def total_duration(self) -> float:
        """Total estimated travel time at 1 m/s."""
        return sum(s.duration for s in self.segments)

    @property
    def zones_traversed(self) -> List[str]:
        """List of zone IDs traversed."""
        return [s.zone_id for s in self.segments]


class SpatialModel:
    """
    Manages spatial layout and navigation in the supermarket.

    Responsibilities:
    - Store zone definitions
    - Resolve location names to positions
    - Calculate paths between positions
    """

    def __init__(self):
        self.zones: Dict[str, Zone] = {}
        self.named_locations: Dict[str, Position] = {}  # e.g., "entrance" -> Position
        self.shelf_positions: Dict[str, Position] = {}  # shelf_id -> Position

    def add_zone(self, zone: Zone):
        """Add a zone to the spatial model."""
        self.zones[zone.id] = zone

    def add_named_location(self, name: str, position: Position):
        """Add a named location (e.g., 'entrance', 'charging_station')."""
        self.named_locations[name] = position

    def add_shelf_position(self, shelf_id: str, position: Position):
        """Register a shelf's position."""
        self.shelf_positions[shelf_id] = position

    def resolve_location(self, location: str) -> Optional[Position]:
        """
        Resolve a location name to a Position.

        Supports:
        - Zone names: "entrance", "aisle_A"
        - Shelf IDs: "A3", "B2"
        - Named locations: "charging_station"
        - Zone references: "zone:aisle_A"
        """
        # Direct named location
        if location in self.named_locations:
            return self.named_locations[location]

        # Shelf ID
        if location in self.shelf_positions:
            return self.shelf_positions[location]

        # Zone center
        if location in self.zones:
            return self.zones[location].center

        # Zone reference prefix
        if location.startswith("zone:"):
            zone_id = location[5:]
            if zone_id in self.zones:
                return self.zones[zone_id].center

        # Try to match shelf pattern (e.g., "货架A3" -> "A3")
        for shelf_id, pos in self.shelf_positions.items():
            if shelf_id in location or location in shelf_id:
                return pos

        return None

    def get_zone_at(self, position: Position) -> Optional[Zone]:
        """Get the zone containing a position."""
        for zone in self.zones.values():
            if zone.contains(position):
                return zone
        return None

    def calculate_path(self, start: Position, end: Position) -> Path:
        """
        Calculate a path between two positions.

        For Phase 1, uses simple direct path calculation.
        Can be enhanced with A* or navmesh in later phases.
        """
        distance = start.distance_to(end)

        # Determine zones
        start_zone = self.get_zone_at(start)
        end_zone = self.get_zone_at(end)

        # Simple direct path for now
        segment = PathSegment(
            start=start,
            end=end,
            distance=distance,
            zone_id=end_zone.id if end_zone else "unknown"
        )

        return Path(segments=[segment])

    def get_zones_by_type(self, zone_type: ZoneType) -> List[Zone]:
        """Get all zones of a specific type."""
        return [z for z in self.zones.values() if z.zone_type == zone_type]

    def get_nearest_zone(self, position: Position, zone_type: ZoneType) -> Optional[Zone]:
        """Find the nearest zone of a given type."""
        zones = self.get_zones_by_type(zone_type)
        if not zones:
            return None

        return min(zones, key=lambda z: position.distance_to(z.center))

    def serialize(self) -> Dict:
        """Serialize spatial model to dict."""
        return {
            "zones": {
                zone_id: {
                    "id": z.id,
                    "name": z.name,
                    "zone_type": z.zone_type.value,
                    "bounds": [
                        {"x": z.bounds[0].x, "y": z.bounds[0].y},
                        {"x": z.bounds[1].x, "y": z.bounds[1].y},
                    ],
                    "shelves": z.shelves,
                }
                for zone_id, z in self.zones.items()
            },
            "named_locations": {
                name: {"x": pos.x, "y": pos.y, "zone": pos.zone}
                for name, pos in self.named_locations.items()
            },
            "shelf_positions": {
                shelf_id: {"x": pos.x, "y": pos.y, "zone": pos.zone}
                for shelf_id, pos in self.shelf_positions.items()
            },
        }

    @classmethod
    def deserialize(cls, data: Dict) -> "SpatialModel":
        """Deserialize spatial model from dict."""
        model = cls()

        for zone_id, z_data in data.get("zones", {}).items():
            zone = Zone(
                id=z_data["id"],
                name=z_data["name"],
                zone_type=ZoneType(z_data["zone_type"]),
                bounds=(
                    Position(z_data["bounds"][0]["x"], z_data["bounds"][0]["y"]),
                    Position(z_data["bounds"][1]["x"], z_data["bounds"][1]["y"]),
                ),
                shelves=z_data.get("shelves", []),
            )
            model.add_zone(zone)

        for name, pos_data in data.get("named_locations", {}).items():
            model.add_named_location(
                name,
                Position(pos_data["x"], pos_data["y"], pos_data.get("zone", ""))
            )

        for shelf_id, pos_data in data.get("shelf_positions", {}).items():
            model.add_shelf_position(
                shelf_id,
                Position(pos_data["x"], pos_data["y"], pos_data.get("zone", ""))
            )

        return model
