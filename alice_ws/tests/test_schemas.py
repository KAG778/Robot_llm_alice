import pytest
from brain.schemas.instruction import Instruction, Intent
from brain.schemas.actions import ActionPrimitive, ActionSequence, PrimitiveType, Priority
from brain.schemas.state import BrainState, BrainStatus, AuditEvent, EventType


def test_instruction_schema():
    inst = Instruction(
        type="text",
        content="拿那个蓝色盒子",
        timestamp=1234.5,
        session_id="test_001"
    )
    assert inst.type == "text"
    assert inst.session_id == "test_001"


def test_intent_schema():
    intent = Intent(
        intent_type="fetch_object",
        slots={"object": "blue_box"},
        confidence=0.9
    )
    assert intent.intent_type == "fetch_object"


def test_action_sequence():
    seq = ActionSequence(
        task_id="task_123",
        priority=Priority.NORMAL,
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0}),
            ActionPrimitive(primitive=PrimitiveType.OPEN_GRIPPER, params={"width": 0.05})
        ]
    )
    assert len(seq.primitives) == 2
    assert seq.task_id == "task_123"


def test_brain_state():
    state = BrainState(status=BrainStatus.IDLE)
    assert state.status == BrainStatus.IDLE
    assert state.interrupt_flag == False
