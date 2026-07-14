from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional


class WorldSnapshot(BaseModel):
    """Perception snapshot from sensors"""
    entities: List[Dict[str, Any]] = Field(default_factory=list)
    timestamp: float
    session_id: str


class PhysicalSnapshot(BaseModel):
    """Robot physical state"""
    robot_state: Dict[str, Any] = Field(default_factory=dict)
    safety_zone: Optional[str] = None
    arm_pose: Optional[Dict[str, float]] = None
    grasped_object: Optional[str] = None
