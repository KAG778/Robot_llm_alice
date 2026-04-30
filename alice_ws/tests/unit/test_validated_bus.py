"""测试带验证的 Bus"""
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
def contract_validator():
    from brain.contracts.registry import ContractValidator
    return ContractValidator(strict=False)


def test_validated_topic_bus_accepts_valid_msg(sim_scheduler, contract_validator):
    from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus
    from brain.contracts.topics import TopicName
    from brain.schemas.actions import ControllerFeedback, FeedbackStatus

    bus = ValidatedTopicBus(sim_scheduler, contract_validator)

    received = []
    bus.subscribe(TopicName.CONTROLLER_FEEDBACK.value, lambda m: received.append(m))

    msg = ControllerFeedback(
        task_id="task_001",
        status=FeedbackStatus.RUNNING,
        progress=0.5
    )
    bus.publish(TopicName.CONTROLLER_FEEDBACK.value, msg.model_dump())

    # Advance scheduler to deliver messages
    sim_scheduler.run_until_idle()

    assert len(received) == 1
    assert len(contract_validator.violations) == 0


def test_validated_topic_bus_records_invalid_msg(sim_scheduler, contract_validator):
    from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus
    from brain.contracts.topics import TopicName

    bus = ValidatedTopicBus(sim_scheduler, contract_validator)
    bus.publish(TopicName.CONTROLLER_FEEDBACK.value, {"invalid": "msg"})

    assert len(contract_validator.violations) > 0


def test_validated_action_bus_validates_goal(sim_scheduler, contract_validator):
    from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus, ValidatedActionBus
    from brain.contracts.actions import ActionName
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType

    topic_bus = ValidatedTopicBus(sim_scheduler, contract_validator)
    action_bus = ValidatedActionBus(sim_scheduler, topic_bus=topic_bus, validator=contract_validator)

    # Register a dummy server
    def dummy_handler(goal_id, goal, send_feedback, set_result):
        set_result({"task_id": goal["task_id"], "status": "SUCCEEDED", "progress": 1.0})

    action_bus.register_server(ActionName.EXECUTE_ACTION_SEQUENCE.value, dummy_handler)

    valid_goal = ActionSequence(
        task_id="task_001",
        primitives=[ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0})]
    )

    goal_id = action_bus.send_goal(ActionName.EXECUTE_ACTION_SEQUENCE.value, valid_goal.model_dump())
    assert goal_id is not None
    assert len(contract_validator.violations) == 0
