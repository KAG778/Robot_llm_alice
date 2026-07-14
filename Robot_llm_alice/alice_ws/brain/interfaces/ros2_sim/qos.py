from dataclasses import dataclass
from typing import Optional, Literal


@dataclass
class QoSProfile:
    """Simplified QoS profile for topics/actions"""
    depth: int = 10
    reliability: Literal["reliable", "best_effort"] = "reliable"
    deadline_ms: Optional[int] = None
