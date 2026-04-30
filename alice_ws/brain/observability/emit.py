from __future__ import annotations

import time
from typing import Any, Dict, Optional

from brain.schemas.state import AuditEvent
from .event_log import InMemoryEventLog


def get_event_log(shared) -> Optional[InMemoryEventLog]:
    ports = shared.get("ports", {}) if isinstance(shared, dict) else {}
    log = ports.get("event_log")
    return log if isinstance(log, InMemoryEventLog) else None


def emit_audit_event(shared, audit_event: AuditEvent) -> None:
    shared.setdefault("audit_log", []).append(audit_event)

    log = get_event_log(shared)
    if log is None:
        return

    log.append(
        type="audit",
        session_id=audit_event.session_id,
        task_id=audit_event.task_id,
        timestamp=audit_event.timestamp,
        data={
            "event_type": audit_event.event_type,
            "payload": audit_event.payload,
        },
    )


def emit_workflow_snapshot(
    shared,
    *,
    nodes: list[Dict[str, Any]],
    edges: list[Dict[str, Any]],
    session_id: str = "unknown",
    task_id: Optional[str] = None,
    timestamp: Optional[float] = None,
    workflow_id: str = "main_flow",
) -> None:
    log = get_event_log(shared)
    if log is None:
        return
    log.append(
        type="workflow_snapshot",
        session_id=session_id,
        task_id=task_id,
        timestamp=time.time() if timestamp is None else float(timestamp),
        data={"workflow_id": workflow_id, "nodes": nodes, "edges": edges},
    )

