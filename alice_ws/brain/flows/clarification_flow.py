import time
from pocketflow import Flow, Node
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType
from brain.observability.emit import emit_audit_event


class ClarificationNode(Node):
    """Enter PAUSED state and emit a clarification prompt (stub)."""

    def prep(self, shared):
        intent = shared.get("current_intent")
        return intent

    def exec(self, intent):
        if not intent:
            return "请补充您的指令（目标/位置/约束）？"
        if getattr(intent, "intent_type", None) == "release_object":
            return "当前可能存在风险，您确认要放下/丢弃手中物品吗？"
        return "我需要确认一下：您具体希望我做什么？"

    def post(self, shared, prep_res, exec_res):
        prompt = exec_res
        if "Global_State" not in shared:
            shared["Global_State"] = {}

        shared["Global_State"]["brain_state"] = BrainState(
            status=BrainStatus.PAUSED,
            task_id=shared.get("Global_State", {}).get("brain_state", BrainState()).task_id,
            timestamp=time.time(),
        )
        shared["clarification_prompt"] = prompt

        audit_event = AuditEvent(
            event_type=EventType.DECISION,
            payload={"clarification_prompt": prompt},
            timestamp=time.time(),
            session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown",
        )
        emit_audit_event(shared, audit_event)
        return "default"


def create_clarification_flow() -> Flow:
    return Flow(start=ClarificationNode())
