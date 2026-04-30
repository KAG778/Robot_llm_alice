from pocketflow import Node


class ResidualCleanupNode(Node):
    """L4 residual/undo planning (stub)."""

    def prep(self, shared):
        snapshot = shared.get("latest_snapshot", {})
        return snapshot

    def exec(self, snapshot):
        grasped_object = snapshot.get("grasped_object")
        undo_primitives = []
        if grasped_object:
            undo_primitives.append({"primitive": "OPEN_GRIPPER", "params": {"width": 0.08}})
        return {"undo_primitives": undo_primitives}

    def post(self, shared, prep_res, exec_res):
        shared["residual_plan"] = exec_res
        return "default"

