import time
import json
from pocketflow import Node
from brain.schemas.instruction import Intent
from brain.schemas.state import AuditEvent, EventType
from brain.schemas.context_selection import AlignedIntentSequence
from brain.schemas.abstract_intent import IntentType as AbstractIntentType
from brain.llm.ports import ChatMessage, LlmPort
from brain.observability.emit import emit_audit_event


# Mapping from AbstractIntentType to legacy intent_type strings
INTENT_TYPE_MAPPING = {
    "定位类": "fetch_object",
    "移动类": "fetch_object",
    "抓取类": "fetch_object",
    "放置类": "release_object",
    "交付类": "fetch_object",
    "打开类": "open_door",
    "关闭类": "open_door",
    "等待类": "unknown",
    "停止类": "stop",
}


class IntentRefinerNode(Node):
    """Refine instruction into structured intent.

    Now reads from aligned_intent_sequence (L0.5 output) if available,
    converting AbstractIntent to legacy Intent format for L2 compatibility.
    """

    def prep(self, shared):
        instruction = shared.get("current_instruction")
        entities = shared.get("Session_Context", {}).get("current_entities", {})
        aligned_seq = shared.get("aligned_intent_sequence")
        ports = shared.get("ports", {})
        llm = ports.get("llm")
        return instruction, entities, aligned_seq, llm

    def exec(self, inputs):
        instruction, entities, aligned_seq, llm = inputs

        if not instruction:
            return None

        # If we have aligned intent sequence from L0.5, convert to legacy format
        if isinstance(aligned_seq, AlignedIntentSequence) and aligned_seq.intents:
            return self._convert_from_aligned(aligned_seq, entities)

        # Fallback: original logic
        content = instruction.content.lower()

        # Intent type mapping (stub)
        intent_type = "unknown"
        if "拿" in content or "递" in content or "给我" in content:
            intent_type = "fetch_object"
        elif "停" in content or "急停" in content:
            intent_type = "stop"
        elif "开门" in content:
            intent_type = "open_door"
        elif "放下" in content or "扔" in content:
            intent_type = "release_object"

        # Check if clarification needed
        needs_clarification = False
        if intent_type == "fetch_object" and not entities.get("target"):
            needs_clarification = True

        # Optional LLM refinement when ambiguous/unknown
        if isinstance(llm, LlmPort) and (intent_type == "unknown" or needs_clarification):
            llm_intent = self._llm_refine_intent(llm, instruction.content, entities)
            if llm_intent is not None:
                return llm_intent

        intent = Intent(
            intent_type=intent_type,
            slots=entities,
            confidence=0.9 if not needs_clarification else 0.5,
            needs_clarification=needs_clarification
        )

        return intent

    def _convert_from_aligned(self, aligned_seq: AlignedIntentSequence, entities: dict) -> Intent:
        """Convert AlignedIntentSequence to legacy Intent format."""
        # Use the first intent for primary intent type
        first_intent = aligned_seq.intents[0]
        intent_type = INTENT_TYPE_MAPPING.get(first_intent.type.value, "unknown")

        # Merge slots from all intents
        slots = dict(entities)
        for intent in aligned_seq.intents:
            slots.update(intent.args)

        # Add aligned entity info to slots
        for name, aligned in aligned_seq.aligned_entities.items():
            if aligned.world_id:
                slots[f"{name}_world_id"] = aligned.world_id
            if aligned.position:
                slots[f"{name}_position"] = aligned.position

        return Intent(
            intent_type=intent_type,
            slots=slots,
            confidence=0.9,
            needs_clarification=False
        )

    def _llm_refine_intent(self, llm: LlmPort, instruction_text: str, entities: dict):
        sys = (
            "你是一个机器人上层任务规划系统的意图解析器。"
            "请把用户指令解析为严格 JSON："
            '{"intent_type": string, "slots": object, "confidence": number, "needs_clarification": boolean}。'
            "intent_type 取值优先使用：fetch_object/open_door/stop/release_object/unknown。"
            "仅输出 JSON，不要输出其它文字。"
        )
        user = f"指令：{instruction_text}\n已有实体抽取：{json.dumps(entities, ensure_ascii=False)}"
        try:
            res = llm.chat([ChatMessage(role="system", content=sys), ChatMessage(role="user", content=user)], temperature=0.2)
            data = json.loads(res.content.strip())
            return Intent(
                intent_type=str(data.get("intent_type", "unknown")),
                slots=dict(data.get("slots") or entities),
                confidence=float(data.get("confidence", 0.5)),
                needs_clarification=bool(data.get("needs_clarification", False)),
            )
        except Exception:
            return None

    def post(self, shared, prep_res, exec_res):
        shared["current_intent"] = exec_res

        # Emit audit event
        if exec_res:
            audit_event = AuditEvent(
                event_type=EventType.DECISION,
                payload={"intent": exec_res.model_dump()},
                timestamp=time.time(),
                session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown"
            )
            emit_audit_event(shared, audit_event)

        return "default"
