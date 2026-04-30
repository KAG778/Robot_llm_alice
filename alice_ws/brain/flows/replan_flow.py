from pocketflow import Flow
from brain.nodes.l4.snapshot_node import SnapshotNode
from brain.nodes.l4.residual_cleanup import ResidualCleanupNode
from brain.nodes.l4.stitcher import ActionStitcherNode


def create_replan_flow() -> Flow:
    """Create L4 replan flow (snapshot -> residual -> stitch)."""
    snapshot = SnapshotNode()
    residual = ResidualCleanupNode()
    stitcher = ActionStitcherNode()

    snapshot >> residual >> stitcher
    return Flow(start=snapshot)

