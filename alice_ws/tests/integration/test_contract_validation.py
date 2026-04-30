"""契约验证集成测试"""
import pytest


@pytest.fixture
def validated_infrastructure():
    """创建带验证的完整基础设施"""
    from brain.interfaces.ros2_sim.clock import SimClock
    from brain.interfaces.ros2_sim.scheduler import SimScheduler
    from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus, ValidatedActionBus
    from brain.contracts.registry import ContractValidator
    from brain.contracts.actions import ActionName
    from tests.mocks.semantic_controller import SemanticController

    clock = SimClock()
    scheduler = SimScheduler(clock)
    validator = ContractValidator(strict=False)
    topic_bus = ValidatedTopicBus(scheduler, validator)
    action_bus = ValidatedActionBus(scheduler, topic_bus=topic_bus, validator=validator)

    controller = SemanticController(scheduler, topic_bus, validator)
    action_bus.register_server(
        ActionName.EXECUTE_ACTION_SEQUENCE.value,
        controller.handle_action_sequence,
    )

    return {
        "clock": clock,
        "scheduler": scheduler,
        "validator": validator,
        "topic_bus": topic_bus,
        "action_bus": action_bus,
        "controller": controller,
    }


def test_valid_action_sequence_passes_validation(validated_infrastructure):
    """有效的 ActionSequence 通过验证"""
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType
    from brain.contracts.actions import ActionName

    infra = validated_infrastructure
    action_bus = infra["action_bus"]
    scheduler = infra["scheduler"]
    validator = infra["validator"]

    results = []
    action_bus.subscribe_result(
        ActionName.EXECUTE_ACTION_SEQUENCE.value,
        lambda r: results.append(r)
    )

    valid_seq = ActionSequence(
        task_id="valid_001",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0}),
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={}),
        ]
    )

    action_bus.send_goal(ActionName.EXECUTE_ACTION_SEQUENCE.value, valid_seq.model_dump())
    scheduler.run_until_idle()

    assert len(results) == 1
    assert results[0]["status"] == "SUCCEEDED"
    assert len(validator.violations) == 0


def test_invalid_topic_message_records_violation(validated_infrastructure):
    """无效的话题消息记录违规"""
    from brain.contracts.topics import TopicName

    infra = validated_infrastructure
    topic_bus = infra["topic_bus"]
    validator = infra["validator"]

    # 发布不符合契约的消息
    topic_bus.publish(TopicName.CONTROLLER_FEEDBACK.value, {"invalid": "data"})

    assert len(validator.violations) > 0
    assert "ControllerFeedback" in str(validator.violations[0])


def test_semantic_validation_rejects_bad_sequence(validated_infrastructure):
    """语义验证拒绝错误序列"""
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType
    from brain.contracts.actions import ActionName

    infra = validated_infrastructure
    action_bus = infra["action_bus"]
    scheduler = infra["scheduler"]

    results = []
    action_bus.subscribe_result(
        ActionName.EXECUTE_ACTION_SEQUENCE.value,
        lambda r: results.append(r)
    )

    # CLOSE_GRIPPER 作为第一个动作是无效的
    invalid_seq = ActionSequence(
        task_id="invalid_001",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={}),
        ]
    )

    action_bus.send_goal(ActionName.EXECUTE_ACTION_SEQUENCE.value, invalid_seq.model_dump())
    scheduler.run_until_idle()

    assert len(results) == 1
    assert results[0]["status"] == "FAILED"
    assert "SEMANTIC_VALIDATION_FAILED" in results[0].get("error_code", "")
