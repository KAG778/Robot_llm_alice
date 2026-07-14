from pocketflow import AsyncFlow, AsyncNode
from brain.schemas.actions import ControllerFeedback


class MonitorInstructionNode(AsyncNode):
    """Async monitor: check TopicBus queues for interrupt instructions (stub)."""

    async def prep_async(self, shared):
        ports = shared.get("ports", {})
        topic_bus = ports.get("topic_bus")
        return topic_bus

    async def exec_async(self, topic_bus):
        if topic_bus is None:
            return None
        return topic_bus.take("/brain/input/instruction")

    async def post_async(self, shared, prep_res, exec_res):
        msg = exec_res
        if not msg:
            return "default"

        content = getattr(msg, "content", "")
        if "停" in content or "急停" in content:
            shared.setdefault("Global_State", {})["interrupt_flag"] = True
            shared.setdefault("Global_State", {})["interrupt_signal"] = "HARD_STOP"

        shared["current_instruction"] = msg
        return "default"


def create_monitor_flow() -> AsyncFlow:
    class MonitorControllerFeedbackNode(AsyncNode):
        async def prep_async(self, shared):
            ports = shared.get("ports", {})
            return ports.get("topic_bus")

        async def exec_async(self, topic_bus):
            if topic_bus is None:
                return None
            return topic_bus.take("/controller/feedback")

        async def post_async(self, shared, prep_res, exec_res):
            if exec_res is not None:
                try:
                    if isinstance(exec_res, ControllerFeedback):
                        shared["latest_controller_feedback"] = exec_res
                    else:
                        shared["latest_controller_feedback"] = ControllerFeedback.model_validate(exec_res)
                except Exception:
                    shared["latest_controller_feedback"] = None
            return "default"

    inst = MonitorInstructionNode()
    fb = MonitorControllerFeedbackNode()
    inst >> fb
    return AsyncFlow(start=inst)
