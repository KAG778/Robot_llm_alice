"""
语义验证控制器

核心职责：
1. 验证接收到的 ActionSequence 语义正确性
2. 按 primitive 逐步执行并生成对应事件
3. 模拟各种执行场景（成功/失败/超时/中断）
4. 更新 Physical_Snapshot 状态
"""
from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from brain.schemas.actions import (
    ActionSequence, ActionPrimitive, PrimitiveType,
    ControllerFeedback, FeedbackStatus
)
from brain.contracts.registry import ContractValidator


class ScenarioType(str, Enum):
    """执行场景类型"""
    SUCCESS = "success"
    FAIL_AT_STEP = "fail_at_step"
    SLIP_DETECTED = "slip_detected"
    COLLISION_DETECTED = "collision_detected"


@dataclass
class StepScenario:
    """单步执行场景配置"""
    step_idx: int
    scenario: ScenarioType
    slip_value: float = 0.0


@dataclass
class ExecutionScenario:
    """完整执行场景配置"""
    name: str
    default_step_delay_s: float = 0.1
    step_scenarios: Dict[int, StepScenario] = field(default_factory=dict)
    monitor_mode_id: int = 1


@dataclass
class SimulatedPhysicalState:
    """模拟的物理状态"""
    robot_x: float = 0.0
    robot_y: float = 0.0
    robot_z: float = 0.0
    gripper_width: float = 0.08
    gripper_holding: bool = False
    grasped_object: Optional[str] = None

    def to_snapshot(self) -> Dict[str, Any]:
        return {
            "robot_state": {"x": self.robot_x, "y": self.robot_y, "z": self.robot_z},
            "grasped_object": self.grasped_object,
            "gripper_width": self.gripper_width,
        }


class SemanticController:
    """语义验证控制器"""

    def __init__(
        self,
        scheduler,
        topic_bus,
        contract_validator: Optional[ContractValidator] = None,
    ):
        self._scheduler = scheduler
        self._topic_bus = topic_bus
        self._validator = contract_validator or ContractValidator(strict=False)
        self._physical_state = SimulatedPhysicalState()
        self._current_scenario: Optional[ExecutionScenario] = None

    def set_scenario(self, scenario: ExecutionScenario):
        """设置执行场景"""
        self._current_scenario = scenario

    def set_physical_state(self, state: SimulatedPhysicalState):
        """设置初始物理状态"""
        self._physical_state = state

    def get_physical_state(self) -> SimulatedPhysicalState:
        return self._physical_state

    def handle_action_sequence(
        self,
        goal_id: str,
        goal: Any,
        send_feedback: Callable[[Any], None],
        set_result: Callable[[Any], None],
    ):
        """处理 ActionSequence"""

        # 1. 解析 goal
        if isinstance(goal, dict):
            try:
                action_seq = ActionSequence.model_validate(goal)
            except Exception as e:
                self._send_failure(set_result, goal_id, "INVALID_GOAL", str(e))
                return
        elif isinstance(goal, ActionSequence):
            action_seq = goal
        else:
            self._send_failure(set_result, goal_id, "INVALID_GOAL_TYPE", type(goal).__name__)
            return

        # 2. 语义验证
        errors = self._validate_action_sequence(action_seq)
        if errors:
            self._send_failure(set_result, action_seq.task_id, "SEMANTIC_VALIDATION_FAILED", str(errors))
            return

        # 3. 执行 primitives
        for i, prim in enumerate(action_seq.primitives):
            # 检查是否有失败场景
            if self._current_scenario and i in self._current_scenario.step_scenarios:
                step_scenario = self._current_scenario.step_scenarios[i]
                if step_scenario.scenario != ScenarioType.SUCCESS:
                    self._send_failure(set_result, action_seq.task_id, step_scenario.scenario.value, f"Step {i} failed")
                    return

            # 更新物理状态
            self._execute_primitive(prim)

            # 发送进度
            send_feedback(ControllerFeedback(
                task_id=action_seq.task_id,
                status=FeedbackStatus.RUNNING,
                progress=(i + 1) / len(action_seq.primitives),
            ).model_dump())

        # 4. 成功
        set_result(ControllerFeedback(
            task_id=action_seq.task_id,
            status=FeedbackStatus.SUCCEEDED,
            progress=1.0,
        ).model_dump())

    def _validate_action_sequence(self, seq: ActionSequence) -> List[str]:
        """语义验证 ActionSequence"""
        errors = []

        for i, prim in enumerate(seq.primitives):
            if prim.primitive == PrimitiveType.MOVE_TO:
                if "x" not in prim.params or "y" not in prim.params:
                    errors.append(f"Step {i}: MOVE_TO requires 'x' and 'y' params")

            elif prim.primitive == PrimitiveType.CLOSE_GRIPPER:
                if i == 0:
                    errors.append(f"Step {i}: CLOSE_GRIPPER should not be first primitive")

        return errors

    def _execute_primitive(self, prim: ActionPrimitive):
        """执行单个 primitive 并更新状态"""
        if prim.primitive == PrimitiveType.MOVE_TO:
            self._physical_state.robot_x = prim.params.get("x", 0)
            self._physical_state.robot_y = prim.params.get("y", 0)
            self._physical_state.robot_z = prim.params.get("z", 0)

        elif prim.primitive == PrimitiveType.OPEN_GRIPPER:
            self._physical_state.gripper_width = prim.params.get("width", 0.08)
            self._physical_state.gripper_holding = False
            self._physical_state.grasped_object = None

        elif prim.primitive == PrimitiveType.CLOSE_GRIPPER:
            self._physical_state.gripper_width = 0.0
            self._physical_state.gripper_holding = True
            self._physical_state.grasped_object = "object_grabbed"

    def _send_failure(self, set_result, task_id, error_code, message):
        set_result(ControllerFeedback(
            task_id=task_id,
            status=FeedbackStatus.FAILED,
            error_code=error_code,
            message=message,
        ).model_dump())
