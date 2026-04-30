from pocketflow import Node
from brain.schemas.instruction import Intent
from brain.schemas.state import BrainState, BrainStatus


class ConflictAnalyzerNode(Node):
    """L2 conflict/anomaly analyzer (stub implementation).

    Outputs a routing action:
    - 'clarify': intent is unknown or explicitly needs clarification
    - 'override': new intent should interrupt/replan current execution
    - 'default': proceed to safety validation
    """

    def prep(self, shared):
        intent = shared.get("current_intent")
        brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())
        return intent, brain_state

    def exec(self, inputs):
        intent, brain_state = inputs

        if not isinstance(intent, Intent):
            return "clarify"

        if intent.needs_clarification or intent.intent_type in {"unknown"}:
            return "clarify"

        if brain_state.status == BrainStatus.EXECUTING and intent.intent_type not in {"stop"}:
            return "override"

        return "default"

    def post(self, shared, prep_res, exec_res):
        action = exec_res
        if action == "override":
            if "Global_State" not in shared:
                shared["Global_State"] = {}
            shared["Global_State"]["interrupt_flag"] = True
            shared["Global_State"]["interrupt_signal"] = "OVERRIDE"
        return action

