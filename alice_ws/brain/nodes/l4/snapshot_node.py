from pocketflow import Node


class SnapshotNode(Node):
    """L4 physical snapshot aggregator (stub)."""

    def prep(self, shared):
        return shared.get("Physical_Snapshot", {})

    def exec(self, physical_snapshot):
        return {
            "snapshot": physical_snapshot,
            "grasped_object": physical_snapshot.get("grasped_object"),
            "arm_pose": physical_snapshot.get("arm_pose"),
        }

    def post(self, shared, prep_res, exec_res):
        shared["latest_snapshot"] = exec_res
        return "default"

