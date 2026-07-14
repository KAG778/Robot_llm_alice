from pydantic import BaseModel, Field
from typing import Literal, Optional, Dict, Any
from enum import Enum


class InstructionType(str, Enum):
    VOICE = "voice"
    TEXT = "text"


class Instruction(BaseModel):
    """Input instruction from user"""
    type: InstructionType
    content: str
    timestamp: float
    session_id: str
    source: Optional[str] = None
    confidence: Optional[float] = None


class Intent(BaseModel):
    """Refined intent after L1 processing"""
    intent_type: str  # e.g., "fetch_object", "open_door", "stop"
    slots: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0
    needs_clarification: bool = False
