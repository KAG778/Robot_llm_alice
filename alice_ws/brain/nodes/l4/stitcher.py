import uuid
from pocketflow import Node
from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType, Priority
from brain.schemas.instruction import Intent


class ActionStitcherNode(Node):
    """L4 action stitcher: undo + transition + new task (stub)."""

    def prep(self, shared):
        residual = shared.get("residual_plan", {})
        intent = shared.get("current_intent")
        return residual, intent

    def exec(self, inputs):
        residual, intent = inputs
        task_id = f"task_{uuid.uuid4().hex[:8]}"

        primitives = []
        for p in residual.get("undo_primitives", []):
            primitives.append(
                ActionPrimitive(
                    primitive=PrimitiveType(p["primitive"]),
                    params=p.get("params", {}),
                )
            )

        if isinstance(intent, Intent) and intent.intent_type == "open_door":
            primitives.append(ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 5.0, "y": 1.0, "z": 0.0}))
        elif isinstance(intent, Intent) and intent.intent_type == "fetch_object":
            primitives.append(ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0, "z": 0.5}))

        return ActionSequence(
            task_id=task_id,
            priority=Priority.HIGH,
            primitives=primitives,
            metadata={"source": "replan_stitcher"},
        )

    def post(self, shared, prep_res, exec_res):
        shared["current_action_sequence"] = exec_res
        if "Global_State" not in shared:
            shared["Global_State"] = {}
        shared["Global_State"]["interrupt_flag"] = False
        shared["Global_State"]["interrupt_signal"] = None
        return "execute"

