"""测试契约注册表和验证器"""
import pytest


def test_contract_violation_exception():
    from brain.contracts.registry import ContractViolation
    exc = ContractViolation(
        entity="/controller/feedback",
        expected="ControllerFeedback",
        actual={"invalid": "data"},
        details="missing required field"
    )
    assert "/controller/feedback" in str(exc)
    assert "ControllerFeedback" in str(exc)


def test_topic_contract_registry_has_entries():
    from brain.contracts.registry import TOPIC_CONTRACT_REGISTRY
    from brain.contracts.topics import TopicName
    assert TopicName.CONTROLLER_FEEDBACK in TOPIC_CONTRACT_REGISTRY


def test_action_contract_registry_has_entries():
    from brain.contracts.registry import ACTION_CONTRACT_REGISTRY
    from brain.contracts.actions import ActionName
    assert ActionName.EXECUTE_ACTION_SEQUENCE in ACTION_CONTRACT_REGISTRY


def test_validator_validates_valid_topic_msg():
    from brain.contracts.registry import ContractValidator
    from brain.contracts.topics import TopicName
    from brain.schemas.actions import ControllerFeedback, FeedbackStatus

    validator = ContractValidator(strict=False)
    msg = ControllerFeedback(
        task_id="task_001",
        status=FeedbackStatus.RUNNING,
        progress=0.5
    )
    result = validator.validate_topic_msg(
        TopicName.CONTROLLER_FEEDBACK.value,
        msg.model_dump()
    )
    assert result is True
    assert len(validator.violations) == 0


def test_validator_detects_invalid_topic_msg():
    from brain.contracts.registry import ContractValidator
    from brain.contracts.topics import TopicName

    validator = ContractValidator(strict=False)
    result = validator.validate_topic_msg(
        TopicName.CONTROLLER_FEEDBACK.value,
        {"invalid": "message"}
    )
    assert result is False
    assert len(validator.violations) > 0


def test_strict_validator_raises_on_violation():
    from brain.contracts.registry import ContractValidator, ContractViolation
    from brain.contracts.topics import TopicName

    validator = ContractValidator(strict=True)
    with pytest.raises(ContractViolation):
        validator.validate_topic_msg(
            TopicName.CONTROLLER_FEEDBACK.value,
            {"invalid": "message"}
        )
