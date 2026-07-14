"""测试语义验证控制器"""
import pytest


@pytest.fixture
def sim_clock():
    from brain.interfaces.ros2_sim.clock import SimClock
    return SimClock()


@pytest.fixture
def sim_scheduler(sim_clock):
    from brain.interfaces.ros2_sim.scheduler import SimScheduler
    return SimScheduler(sim_clock)


@pytest.fixture
def topic_bus(sim_scheduler):
    from brain.interfaces.ros2_sim.topics import TopicBus
    return TopicBus(sim_scheduler)


@pytest.fixture
def semantic_controller(sim_scheduler, topic_bus):
    from tests.mocks.semantic_controller import SemanticController
    from brain.contracts.registry import ContractValidator
    return SemanticController(sim_scheduler, topic_bus, ContractValidator(strict=False))


def test_semantic_controller_validates_action_sequence(semantic_controller):
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType

    results = []

    def on_result(r):
        results.append(r)

    valid_seq = ActionSequence(
        task_id="test_001",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0}),
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={}),
        ]
    )

    semantic_controller.handle_action_sequence(
        goal_id="goal_001",
        goal=valid_seq.model_dump(),
        send_feedback=lambda f: None,
        set_result=on_result,
    )

    assert len(results) == 1
    assert results[0]["status"] == "SUCCEEDED"


def test_semantic_controller_rejects_invalid_sequence(semantic_controller):
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType

    results = []

    # CLOSE_GRIPPER as first primitive is invalid
    invalid_seq = ActionSequence(
        task_id="test_002",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={}),
        ]
    )

    semantic_controller.handle_action_sequence(
        goal_id="goal_002",
        goal=invalid_seq.model_dump(),
        send_feedback=lambda f: None,
        set_result=lambda r: results.append(r),
    )

    assert len(results) == 1
    assert results[0]["status"] == "FAILED"
    assert "SEMANTIC_VALIDATION_FAILED" in results[0].get("error_code", "")


def test_semantic_controller_updates_physical_state(semantic_controller):
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType

    seq = ActionSequence(
        task_id="test_003",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 5.0, "y": 3.0}),
        ]
    )

    semantic_controller.handle_action_sequence(
        goal_id="goal_003",
        goal=seq.model_dump(),
        send_feedback=lambda f: None,
        set_result=lambda r: None,
    )

    state = semantic_controller.get_physical_state()
    assert state.robot_x == 5.0
    assert state.robot_y == 3.0
