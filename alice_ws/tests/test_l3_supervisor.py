import pytest
from brain.nodes.l3.supervisor_fsm import SupervisorFSMNode
from brain.schemas.instruction import Intent
from brain.schemas.state import BrainState, BrainStatus


def test_supervisor_idle_to_executing():
    node = SupervisorFSMNode()
    shared = {
        "Global_State": {
            "brain_state": BrainState(status=BrainStatus.IDLE)
        },
        "current_intent": Intent(
            intent_type="fetch_object",
            slots={"target": "blue_box"},
            confidence=0.9
        )
    }

    prep_res = node.prep(shared)
    exec_res = node.exec(prep_res)
    action = node.post(shared, prep_res, exec_res)

    assert shared["Global_State"]["brain_state"].status == BrainStatus.EXECUTING
    assert shared["current_action_sequence"] is not None
    assert len(shared["current_action_sequence"].primitives) > 0
    assert action == "execute"


def test_supervisor_interrupt_handling():
    node = SupervisorFSMNode()
    shared = {
        "Global_State": {
            "brain_state": BrainState(status=BrainStatus.EXECUTING, task_id="task_123"),
            "interrupt_flag": True
        }
    }

    prep_res = node.prep(shared)
    exec_res = node.exec(prep_res)
    action = node.post(shared, prep_res, exec_res)

    assert shared["Global_State"]["brain_state"].status == BrainStatus.PAUSED
    assert shared["Global_State"]["brain_state"].interrupt_flag == True
