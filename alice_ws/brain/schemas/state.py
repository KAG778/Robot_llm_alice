from pydantic import BaseModel, Field
from typing import Dict, Any, Optional
from enum import Enum


class BrainStatus(str, Enum):
    IDLE = "IDLE"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    PAUSED = "PAUSED"
    ERROR = "ERROR"


class BrainState(BaseModel):
    """Brain system state"""
    status: BrainStatus = BrainStatus.IDLE
    task_id: Optional[str] = None
    current_node: Optional[str] = None
    interrupt_flag: bool = False
    timestamp: float = 0.0


class EventType(str, Enum):
    INPUT = "INPUT"
    DECISION = "DECISION"
    RAG_HIT = "RAG_HIT"
    ACTION_SENT = "ACTION_SENT"
    FEEDBACK = "FEEDBACK"
    ERROR = "ERROR"
    WORKFLOW_SNAPSHOT = "WORKFLOW_SNAPSHOT"
    NODE_STATE = "NODE_STATE"
    WORKFLOW_ADJUSTMENT = "WORKFLOW_ADJUSTMENT"
    METRIC = "METRIC"


class AuditEvent(BaseModel):
    """Audit trail event"""
    event_type: EventType
    payload: Dict[str, Any]
    timestamp: float
    session_id: str
    task_id: Optional[str] = None


class Severity(str, Enum):
    WARNING = "WARNING"
    CRITICAL = "CRITICAL"


class SafetyEvent(BaseModel):
    """Safety violation event"""
    severity: Severity
    rule_id: str
    message: str
    timestamp: float
