import time
from pocketflow import Node
from brain.schemas.actions import ControllerFeedback, FeedbackStatus
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType
from brain.observability.emit import emit_audit_event


class ControllerFeedbackHandlerNode(Node):
    """Update BrainState based on latest ControllerFeedback if present."""

    def prep(self, shared):
        brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())
        feedback = shared.get("latest_controller_feedback")
        return brain_state, feedback

    def exec(self, inputs):
        brain_state, feedback = inputs
        if not isinstance(feedback, ControllerFeedback):
            return brain_state
        if brain_state.task_id and feedback.task_id != brain_state.task_id:
            return brain_state

        if feedback.status == FeedbackStatus.SUCCEEDED:
            return BrainState(status=BrainStatus.IDLE, timestamp=time.time())
        if feedback.status in {FeedbackStatus.FAILED}:
            return BrainState(status=BrainStatus.ERROR, task_id=feedback.task_id, timestamp=time.time())
        if feedback.status == FeedbackStatus.CANCELED:
            return BrainState(status=BrainStatus.PAUSED, task_id=feedback.task_id, interrupt_flag=True, timestamp=time.time())
        return brain_state

    def post(self, shared, prep_res, exec_res):
        if "Global_State" not in shared:
            shared["Global_State"] = {}
        shared["Global_State"]["brain_state"] = exec_res

        feedback = shared.get("latest_controller_feedback")
        if isinstance(feedback, ControllerFeedback):
            audit_event = AuditEvent(
                event_type=EventType.FEEDBACK,
                payload={"feedback": feedback.model_dump()},
                timestamp=time.time(),
                session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown",
                task_id=feedback.task_id,
            )
            emit_audit_event(shared, audit_event)
            shared["latest_controller_feedback"] = None

        return "default"
