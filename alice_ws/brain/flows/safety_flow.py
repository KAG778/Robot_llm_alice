import time
from pocketflow import Flow, Node
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType
from brain.observability.emit import emit_audit_event


class SafetyHaltNode(Node):
    """Handle invalid safety case (stub): enter ERROR and record error."""

    def prep(self, shared):
        err = shared.get("Global_State", {}).get("last_error", "SAFETY_INVALID")
        return err

    def exec(self, err):
        return err

    def post(self, shared, prep_res, exec_res):
        if "Global_State" not in shared:
            shared["Global_State"] = {}

        shared["Global_State"]["brain_state"] = BrainState(
            status=BrainStatus.ERROR,
            task_id=shared.get("Global_State", {}).get("brain_state", BrainState()).task_id,
            timestamp=time.time(),
        )
        shared["Global_State"]["last_error"] = exec_res

        audit_event = AuditEvent(
            event_type=EventType.ERROR,
            payload={"error": exec_res},
            timestamp=time.time(),
            session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown",
        )
        emit_audit_event(shared, audit_event)
        return "default"


def create_safety_flow() -> Flow:
    return Flow(start=SafetyHaltNode())
