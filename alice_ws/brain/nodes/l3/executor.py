import time
from pocketflow import Node
from brain.schemas.actions import ActionSequence
from brain.schemas.state import AuditEvent, EventType
from brain.observability.emit import emit_audit_event


class ExecuteActionSequenceNode(Node):
    """Send ActionSequence to controller via ControllerPort (ROS2Sim in MVP)."""

    def prep(self, shared):
        action_seq = shared.get("current_action_sequence")
        ports = shared.get("ports", {})
        controller = ports.get("controller")
        last_sent_task_id = shared.get("Global_State", {}).get("last_sent_task_id")
        return action_seq, controller, last_sent_task_id

    def exec(self, inputs):
        action_seq, controller, last_sent_task_id = inputs
        if not isinstance(action_seq, ActionSequence):
            return None
        if controller is None:
            return None
        if last_sent_task_id == action_seq.task_id:
            return None

        goal_id = controller.send_action_sequence(action_seq)
        return {"goal_id": goal_id, "task_id": action_seq.task_id}

    def post(self, shared, prep_res, exec_res):
        if not exec_res:
            return "default"

        if "Global_State" not in shared:
            shared["Global_State"] = {}
        shared["Global_State"]["active_goal_id"] = exec_res["goal_id"]
        shared["Global_State"]["last_sent_task_id"] = exec_res["task_id"]

        audit_event = AuditEvent(
            event_type=EventType.ACTION_SENT,
            payload={"goal_id": exec_res["goal_id"], "task_id": exec_res["task_id"]},
            timestamp=time.time(),
            session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown",
            task_id=exec_res["task_id"],
        )
        emit_audit_event(shared, audit_event)
        return "default"
