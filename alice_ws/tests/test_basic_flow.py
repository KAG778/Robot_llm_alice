import pytest
from brain.flows.main_flow import create_main_flow
from brain.store.shared_store import SharedStore
from brain.schemas.instruction import Instruction
from brain.schemas.state import BrainState, BrainStatus
import time


def test_minimal_end_to_end():
    """Test L1 → L3 flow end-to-end"""

    store = SharedStore()
    shared = store.get_dict()

    shared["Global_State"] = {
        "brain_state": BrainState(status=BrainStatus.IDLE)
    }
    shared["current_instruction"] = Instruction(
        type="text",
        content="拿蓝色盒子",
        timestamp=time.time(),
        session_id="test_001"
    )

    flow = create_main_flow()
    flow.run(shared)

    # Verify L1 processed instruction
    assert "current_entities" in shared.get("Session_Context", {})
    assert shared["current_intent"] is not None
    assert shared["current_intent"].intent_type == "fetch_object"

    # Verify L3 generated action sequence
    assert shared["Global_State"]["brain_state"].status == BrainStatus.EXECUTING
    assert shared["current_action_sequence"] is not None
    assert len(shared["current_action_sequence"].primitives) > 0

    # Verify audit trail
    assert len(shared.get("audit_log", [])) >= 2  # At least DECISION + ACTION_SENT
