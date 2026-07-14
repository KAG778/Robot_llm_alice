"""契约注册表和验证器"""
from typing import Dict, Type, Tuple, Any, List
from pydantic import BaseModel, ValidationError

from .topics import TopicName
from .actions import ActionName
from .messages import (
    CollisionMsg, SlipDetectMsg, ConfidenceMsg,
    GripperContactMsg, ForceLimitMsg, SkillDAGCompleteMsg
)
from brain.schemas.actions import ActionSequence, ControllerFeedback
from brain.schemas.instruction import Instruction


class ContractViolation(Exception):
    """契约违反异常"""
    def __init__(self, entity: str, expected: str, actual: Any, details: str = ""):
        self.entity = entity
        self.expected = expected
        self.actual = actual
        self.details = details
        super().__init__(
            f"Contract violation on {entity}: expected {expected}, "
            f"got {type(actual).__name__}. {details}"
        )


# ============ 话题契约注册表 ============

TOPIC_CONTRACT_REGISTRY: Dict[TopicName, Type[BaseModel]] = {
    TopicName.BRAIN_INPUT_INSTRUCTION: Instruction,
    TopicName.CONTROLLER_FEEDBACK: ControllerFeedback,
    TopicName.CONTROLLER_RESULT: ControllerFeedback,
    TopicName.SAFETY_COLLISION: CollisionMsg,
    TopicName.SAFETY_FORCE_LIMIT: ForceLimitMsg,
    TopicName.GRIPPER_CONTACT: GripperContactMsg,
    TopicName.GRIPPER_SLIP_DETECT: SlipDetectMsg,
    TopicName.PERCEPTION_CONFIDENCE: ConfidenceMsg,
    TopicName.SKILL_DAG_COMPLETE: SkillDAGCompleteMsg,
}


# ============ Action 契约注册表 ============
# (GoalType, ResultType)

ACTION_CONTRACT_REGISTRY: Dict[ActionName, Tuple[Type[BaseModel], Type[BaseModel]]] = {
    ActionName.EXECUTE_ACTION_SEQUENCE: (ActionSequence, ControllerFeedback),
}


# ============ 契约验证器 ============

class ContractValidator:
    """契约验证器"""

    def __init__(self, strict: bool = True):
        self.strict = strict
        self.violations: List[ContractViolation] = []

    def validate_topic_msg(self, topic: str, msg: Any) -> bool:
        """验证话题消息符合契约"""
        try:
            topic_enum = TopicName(topic)
        except ValueError:
            if self.strict:
                raise ContractViolation(topic, "registered topic", msg, "Topic not in registry")
            return False

        if topic_enum not in TOPIC_CONTRACT_REGISTRY:
            if self.strict:
                raise ContractViolation(topic, "registered contract", msg)
            return False

        expected_type = TOPIC_CONTRACT_REGISTRY[topic_enum]
        return self._validate_type(topic, msg, expected_type)

    def validate_action_goal(self, action: str, goal: Any) -> bool:
        """验证 Action Goal 符合契约"""
        try:
            action_enum = ActionName(action)
        except ValueError:
            if self.strict:
                raise ContractViolation(action, "registered action", goal)
            return False

        if action_enum not in ACTION_CONTRACT_REGISTRY:
            if self.strict:
                raise ContractViolation(action, "registered contract", goal)
            return False

        goal_type, _ = ACTION_CONTRACT_REGISTRY[action_enum]
        return self._validate_type(action, goal, goal_type)

    def validate_action_result(self, action: str, result: Any) -> bool:
        """验证 Action Result 符合契约"""
        try:
            action_enum = ActionName(action)
        except ValueError:
            if self.strict:
                raise ContractViolation(action, "registered action", result)
            return False

        if action_enum not in ACTION_CONTRACT_REGISTRY:
            return False

        _, result_type = ACTION_CONTRACT_REGISTRY[action_enum]
        return self._validate_type(action, result, result_type)

    def _validate_type(self, entity: str, value: Any, expected_type: Type[BaseModel]) -> bool:
        """验证值符合预期类型"""
        try:
            if isinstance(value, dict):
                expected_type.model_validate(value)
            elif isinstance(value, expected_type):
                pass
            else:
                raise ContractViolation(entity, expected_type.__name__, value)
            return True
        except ValidationError as e:
            violation = ContractViolation(entity, expected_type.__name__, value, str(e))
            self.violations.append(violation)
            if self.strict:
                raise violation
            return False
