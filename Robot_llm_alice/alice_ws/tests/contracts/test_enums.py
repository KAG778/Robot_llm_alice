"""测试契约枚举定义"""
import pytest


def test_topic_name_enum_exists():
    from brain.contracts.topics import TopicName
    assert hasattr(TopicName, 'BRAIN_INPUT_INSTRUCTION')
    assert hasattr(TopicName, 'CONTROLLER_FEEDBACK')
    assert hasattr(TopicName, 'SAFETY_COLLISION')


def test_topic_name_values():
    from brain.contracts.topics import TopicName
    assert TopicName.BRAIN_INPUT_INSTRUCTION.value == "/brain/input/instruction"
    assert TopicName.CONTROLLER_FEEDBACK.value == "/controller/feedback"


def test_action_name_enum_exists():
    from brain.contracts.actions import ActionName
    assert hasattr(ActionName, 'EXECUTE_ACTION_SEQUENCE')


def test_action_name_values():
    from brain.contracts.actions import ActionName
    assert ActionName.EXECUTE_ACTION_SEQUENCE.value == "/controller/execute_action_sequence"
