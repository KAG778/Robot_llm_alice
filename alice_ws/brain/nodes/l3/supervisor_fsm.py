import uuid
import time
from pocketflow import Node
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType
from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType, Priority
from brain.schemas.actions import ControllerFeedback, FeedbackStatus
from brain.observability.emit import emit_audit_event


class SupervisorFSMNode(Node):
    """L3 Task Lifecycle Supervisor (HFSM state machine)"""

    def prep(self, shared):
        brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())
        intent = shared.get("current_intent")
        interrupt_flag = shared.get("Global_State", {}).get("interrupt_flag", False)
        latest_feedback = shared.get("latest_controller_feedback")
        return brain_state, intent, interrupt_flag, latest_feedback

    def exec(self, inputs):
        brain_state, intent, interrupt_flag, latest_feedback = inputs

        # Handle controller feedback (if flow is re-run after async events)
        if isinstance(latest_feedback, ControllerFeedback) and brain_state.status == BrainStatus.EXECUTING:
            if (brain_state.task_id is None) or (latest_feedback.task_id == brain_state.task_id):
                if latest_feedback.status == FeedbackStatus.SUCCEEDED:
                    return BrainState(status=BrainStatus.IDLE, timestamp=time.time()), None
                if latest_feedback.status == FeedbackStatus.FAILED:
                    return BrainState(status=BrainStatus.ERROR, task_id=latest_feedback.task_id, timestamp=time.time()), None

        # Handle interrupt
        if interrupt_flag:
            return BrainState(
                status=BrainStatus.PAUSED,
                task_id=brain_state.task_id,
                interrupt_flag=True,
                timestamp=time.time()
            ), None

        # State machine transitions
        if brain_state.status == BrainStatus.IDLE and intent:
            # Generate action sequence from intent (stub: hardcoded template)
            action_seq = self._generate_action_sequence(intent)
            return BrainState(
                status=BrainStatus.EXECUTING,
                task_id=action_seq.task_id,
                current_node="L3_Supervisor",
                timestamp=time.time()
            ), action_seq

        elif brain_state.status == BrainStatus.PLANNING and intent:
            action_seq = self._generate_action_sequence(intent)
            return BrainState(
                status=BrainStatus.EXECUTING,
                task_id=action_seq.task_id,
                timestamp=time.time()
            ), action_seq

        # No transition
        return brain_state, None

    def _generate_action_sequence(self, intent) -> ActionSequence:
        """Stub: Generate action sequence from intent"""
        task_id = f"task_{uuid.uuid4().hex[:8]}"

        # Simple template-based generation
        primitives = []
        if intent.intent_type == "fetch_object":
            primitives = [
                ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0, "z": 0.5}),
                ActionPrimitive(primitive=PrimitiveType.OPEN_GRIPPER, params={"width": 0.08}),
                ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={"force": 5.0})
            ]
        elif intent.intent_type == "stop":
            primitives = [
                ActionPrimitive(primitive=PrimitiveType.STOP_MOVE, params={})
            ]

        return ActionSequence(
            task_id=task_id,
            priority=Priority.CRITICAL if intent.intent_type == "stop" else Priority.NORMAL,
            primitives=primitives
        )

    def post(self, shared, prep_res, exec_res):
        brain_state, action_seq = exec_res

        if "Global_State" not in shared:
            shared["Global_State"] = {}
        shared["Global_State"]["brain_state"] = brain_state

        if action_seq:
            shared["current_action_sequence"] = action_seq

            # Emit audit event (plan/action sequence prepared)
            audit_event = AuditEvent(
                event_type=EventType.DECISION,
                payload={"action_sequence": action_seq.model_dump()},
                timestamp=time.time(),
                session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown",
                task_id=action_seq.task_id
            )
            emit_audit_event(shared, audit_event)

            return "execute"

        return "default"
