"""测试 SharedState 类型定义"""
import pytest


def test_shared_state_creation():
    from brain.schemas.shared_state import SharedState
    state = SharedState()
    assert state.Global_State is not None
    assert state.Session_Context is not None
    assert state.Physical_Snapshot is not None


def test_shared_state_global_state_defaults():
    from brain.schemas.shared_state import SharedState, GlobalState
    from brain.schemas.state import BrainStatus

    state = SharedState()
    assert state.Global_State.brain_state.status == BrainStatus.IDLE
    assert state.Global_State.interrupt_flag is False


def test_shared_state_physical_snapshot():
    from brain.schemas.shared_state import SharedState, PhysicalSnapshot

    state = SharedState(
        Physical_Snapshot=PhysicalSnapshot(
            grasped_object="blue_box",
            gripper_width=0.05
        )
    )
    assert state.Physical_Snapshot.grasped_object == "blue_box"
    assert state.Physical_Snapshot.gripper_width == 0.05


def test_shared_state_to_dict():
    from brain.schemas.shared_state import SharedState

    state = SharedState()
    d = state.model_dump()

    assert "Global_State" in d
    assert "Session_Context" in d
    assert "Physical_Snapshot" in d
    assert "ports" in d


def test_session_context_stores_entities():
    from brain.schemas.shared_state import SharedState, SessionContext

    state = SharedState(
        Session_Context=SessionContext(
            current_entities={"color": "blue", "object": "box"}
        )
    )
    assert state.Session_Context.current_entities["color"] == "blue"
