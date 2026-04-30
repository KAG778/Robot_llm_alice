# ROS 层重构与系统测试架构实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 重构 ROS 接口层，添加契约验证、配置外部化、LLM 结构化输出，并建立四层测试金字塔架构。

**Architecture:** 采用 Pydantic 运行时验证 + YAML 配置外部化 + Ask-Verify-Retry LLM 调用模式。测试架构分为单元→组件→集成→E2E 四层，使用语义验证控制器替代简单 fake_controller。

**Tech Stack:** Python 3.10+, Pydantic v2, PyYAML, pytest, PocketFlow

---

## Phase 1: 契约层建设 (P0)

### Task 1.1: 创建契约目录结构和枚举定义

**Files:**
- Create: `brain/contracts/__init__.py`
- Create: `brain/contracts/topics.py`
- Create: `brain/contracts/actions.py`
- Test: `tests/contracts/__init__.py`
- Test: `tests/contracts/test_enums.py`

**Step 1: Write the failing test**

```python
# tests/contracts/__init__.py
# (empty)
```

```python
# tests/contracts/test_enums.py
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
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/contracts/test_enums.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.contracts'"

**Step 3: Write minimal implementation**

```python
# brain/contracts/__init__.py
"""契约层：定义话题、Action 的类型契约"""
from .topics import TopicName
from .actions import ActionName

__all__ = ["TopicName", "ActionName"]
```

```python
# brain/contracts/topics.py
"""话题名枚举定义"""
from enum import Enum


class TopicName(str, Enum):
    """所有话题名集中定义"""
    # 输入
    BRAIN_INPUT_INSTRUCTION = "/brain/input/instruction"

    # 控制器
    CONTROLLER_STATUS = "/controller/status"
    CONTROLLER_FEEDBACK = "/controller/feedback"
    CONTROLLER_RESULT = "/controller/result"

    # 安全
    SAFETY_COLLISION = "/safety/collision"
    SAFETY_FORCE_LIMIT = "/safety/force_limit"

    # 抓取
    GRIPPER_CONTACT = "/gripper/contact"
    GRIPPER_SLIP_DETECT = "/gripper/slip_detect"

    # 感知
    PERCEPTION_OBJECT_LOST = "/perception/object_lost"
    PERCEPTION_CONFIDENCE = "/perception/confidence"
```

```python
# brain/contracts/actions.py
"""Action 名枚举定义"""
from enum import Enum


class ActionName(str, Enum):
    """所有 Action 名集中定义"""
    EXECUTE_ACTION_SEQUENCE = "/controller/execute_action_sequence"
    NAVIGATE_TO = "/navigation/navigate_to"
    GRASP_OBJECT = "/manipulation/grasp"
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/contracts/test_enums.py -v`
Expected: PASS (4 tests)

**Step 5: Commit**

```bash
git add brain/contracts/ tests/contracts/
git commit -m "$(cat <<'EOF'
feat(contracts): add TopicName and ActionName enums

Centralize all topic and action names as enums to avoid magic strings
and enable compile-time checking.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 1.2: 创建消息类型定义

**Files:**
- Create: `brain/contracts/messages.py`
- Test: `tests/contracts/test_messages.py`

**Step 1: Write the failing test**

```python
# tests/contracts/test_messages.py
"""测试消息类型定义"""
import pytest
from pydantic import ValidationError


def test_ros_header_creation():
    from brain.contracts.messages import RosHeader
    header = RosHeader(stamp=1.0, frame_id="base_link")
    assert header.stamp == 1.0
    assert header.frame_id == "base_link"


def test_ros_header_default_frame_id():
    from brain.contracts.messages import RosHeader
    header = RosHeader(stamp=1.0)
    assert header.frame_id == ""


def test_collision_msg_creation():
    from brain.contracts.messages import RosHeader, CollisionMsg
    header = RosHeader(stamp=1.0)
    msg = CollisionMsg(header=header, detected=True, distance=0.05)
    assert msg.detected is True
    assert msg.distance == 0.05
    assert msg.object_id is None


def test_slip_detect_msg_validation():
    from brain.contracts.messages import RosHeader, SlipDetectMsg
    header = RosHeader(stamp=1.0)
    msg = SlipDetectMsg(header=header, slip_detected=True, slip_value=0.5)
    assert 0.0 <= msg.slip_value <= 1.0


def test_gripper_contact_msg():
    from brain.contracts.messages import RosHeader, GripperContactMsg
    header = RosHeader(stamp=1.0)
    msg = GripperContactMsg(header=header, in_contact=True, contact_force=10.5)
    assert msg.in_contact is True
    assert msg.contact_force == 10.5
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/contracts/test_messages.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.contracts.messages'"

**Step 3: Write minimal implementation**

```python
# brain/contracts/messages.py
"""ROS 消息类型定义"""
from typing import Optional
from pydantic import BaseModel, Field


class RosHeader(BaseModel):
    """标准 ROS 消息头"""
    stamp: float
    frame_id: str = ""


class CollisionMsg(BaseModel):
    """碰撞检测消息"""
    header: RosHeader
    detected: bool
    distance: float
    object_id: Optional[str] = None


class SlipDetectMsg(BaseModel):
    """滑动检测消息"""
    header: RosHeader
    slip_detected: bool
    slip_value: float = Field(ge=0.0, le=1.0)


class ConfidenceMsg(BaseModel):
    """置信度消息"""
    header: RosHeader
    object_id: str
    confidence: float = Field(ge=0.0, le=1.0)


class GripperContactMsg(BaseModel):
    """夹爪接触消息"""
    header: RosHeader
    in_contact: bool
    contact_force: float


class ForceLimitMsg(BaseModel):
    """力限制消息"""
    header: RosHeader
    exceeded: bool
    current_force: float
    limit: float
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/contracts/test_messages.py -v`
Expected: PASS (5 tests)

**Step 5: Commit**

```bash
git add brain/contracts/messages.py tests/contracts/test_messages.py
git commit -m "$(cat <<'EOF'
feat(contracts): add ROS message type definitions

Add Pydantic models for ROS messages: RosHeader, CollisionMsg,
SlipDetectMsg, ConfidenceMsg, GripperContactMsg, ForceLimitMsg.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 1.3: 创建契约注册表和验证器

**Files:**
- Create: `brain/contracts/registry.py`
- Test: `tests/contracts/test_registry.py`

**Step 1: Write the failing test**

```python
# tests/contracts/test_registry.py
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
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/contracts/test_registry.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.contracts.registry'"

**Step 3: Write minimal implementation**

```python
# brain/contracts/registry.py
"""契约注册表和验证器"""
from typing import Dict, Type, Tuple, Any, List
from pydantic import BaseModel, ValidationError

from .topics import TopicName
from .actions import ActionName
from .messages import (
    CollisionMsg, SlipDetectMsg, ConfidenceMsg,
    GripperContactMsg, ForceLimitMsg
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
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/contracts/test_registry.py -v`
Expected: PASS (6 tests)

**Step 5: Commit**

```bash
git add brain/contracts/registry.py tests/contracts/test_registry.py
git commit -m "$(cat <<'EOF'
feat(contracts): add contract registry and validator

Implement ContractValidator with strict/non-strict modes for runtime
validation of topic messages and action goals against registered contracts.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 1.4: 创建带验证的 Bus 包装器

**Files:**
- Create: `brain/interfaces/ros2_sim/validated_bus.py`
- Test: `tests/unit/test_validated_bus.py`

**Step 1: Write the failing test**

```python
# tests/unit/test_validated_bus.py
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
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_validated_bus.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.interfaces.ros2_sim.validated_bus'"

**Step 3: Write minimal implementation**

```python
# brain/interfaces/ros2_sim/validated_bus.py
"""带契约验证的 Bus 包装器"""
from typing import Callable, Any, Optional

from .topics import TopicBus
from .actions import ActionBus
from .scheduler import SimScheduler
from .qos import QoSProfile
from brain.contracts.registry import ContractValidator


class ValidatedTopicBus(TopicBus):
    """带契约验证的 TopicBus"""

    def __init__(self, scheduler: SimScheduler, validator: Optional[ContractValidator] = None):
        super().__init__(scheduler)
        self._validator = validator or ContractValidator(strict=False)

    def publish(self, topic: str, msg: Any, qos: QoSProfile = None) -> None:
        """发布消息（带契约验证）"""
        self._validator.validate_topic_msg(topic, msg)
        super().publish(topic, msg, qos)

    def get_violations(self):
        return self._validator.violations


class ValidatedActionBus(ActionBus):
    """带契约验证的 ActionBus"""

    def __init__(
        self,
        scheduler: SimScheduler,
        latency_s: float = 0.001,
        topic_bus=None,
        validator: Optional[ContractValidator] = None
    ):
        super().__init__(scheduler, latency_s, topic_bus)
        self._validator = validator or ContractValidator(strict=False)

    def send_goal(self, action: str, goal: Any) -> str:
        """发送 Goal（带契约验证）"""
        self._validator.validate_action_goal(action, goal)
        return super().send_goal(action, goal)

    def get_violations(self):
        return self._validator.violations
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_validated_bus.py -v`
Expected: PASS (3 tests)

**Step 5: Commit**

```bash
git add brain/interfaces/ros2_sim/validated_bus.py tests/unit/test_validated_bus.py
git commit -m "$(cat <<'EOF'
feat(interfaces): add ValidatedTopicBus and ValidatedActionBus

Wrap TopicBus and ActionBus with contract validation. Non-strict mode
records violations without raising; strict mode raises ContractViolation.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## Phase 2: 配置外部化 (P0)

### Task 2.1: 创建配置加载器

**Files:**
- Create: `brain/config/loader.py`
- Test: `tests/unit/test_config_loader.py`

**Step 1: Write the failing test**

```python
# tests/unit/test_config_loader.py
"""测试配置加载器"""
import pytest
import tempfile
import os
from pathlib import Path


@pytest.fixture
def temp_config_dir():
    """创建临时配置目录"""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir)

        # 创建 prompts 目录和文件
        prompts_dir = config_dir / "prompts"
        prompts_dir.mkdir()
        (prompts_dir / "intent_refiner.yaml").write_text(
            "prompt: 'You are an intent parser'\n"
            "version: '1.0'\n"
        )

        # 创建 entities 目录和文件
        entities_dir = config_dir / "entities"
        entities_dir.mkdir()
        (entities_dir / "objects.yaml").write_text(
            "objects:\n"
            "  - pattern: '盒子'\n"
            "    canonical: box\n"
        )

        # 创建 intents 目录和文件
        intents_dir = config_dir / "intents"
        intents_dir.mkdir()
        (intents_dir / "intent_mapping.yaml").write_text(
            "predicate_intent_map:\n"
            "  拿: fetch_object\n"
            "  放: release_object\n"
        )

        yield config_dir


def test_config_loader_load_yaml(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    data = loader.load_yaml("prompts/intent_refiner.yaml")

    assert data["prompt"] == "You are an intent parser"
    assert data["version"] == "1.0"


def test_config_loader_caches_yaml(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    data1 = loader.load_yaml("prompts/intent_refiner.yaml")
    data2 = loader.load_yaml("prompts/intent_refiner.yaml")

    assert data1 is data2  # Same object from cache


def test_config_loader_load_prompt(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    prompt = loader.load_prompt("intent_refiner")

    assert prompt == "You are an intent parser"


def test_config_loader_load_entities(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    entities = loader.load_entities("objects")

    assert "objects" in entities
    assert entities["objects"][0]["canonical"] == "box"


def test_config_loader_load_intent_mapping(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    mapping = loader.load_intent_mapping()

    assert mapping["拿"] == "fetch_object"
    assert mapping["放"] == "release_object"


def test_config_loader_raises_on_missing_file(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    with pytest.raises(FileNotFoundError):
        loader.load_yaml("nonexistent.yaml")
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_config_loader.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.config.loader'"

**Step 3: Write minimal implementation**

```python
# brain/config/loader.py
"""统一配置加载器"""
from pathlib import Path
from typing import Dict, Any, Optional, Type, TypeVar
import yaml
from pydantic import BaseModel


T = TypeVar('T', bound=BaseModel)


class ConfigLoader:
    """统一配置加载器"""

    def __init__(self, config_dir: Optional[Path] = None):
        if config_dir is None:
            config_dir = Path(__file__).parent
        self.config_dir = config_dir
        self._cache: Dict[str, Any] = {}

    def load_yaml(self, relative_path: str) -> Dict[str, Any]:
        """加载 YAML 配置文件"""
        if relative_path in self._cache:
            return self._cache[relative_path]

        full_path = self.config_dir / relative_path
        if not full_path.exists():
            raise FileNotFoundError(f"Config file not found: {full_path}")

        with open(full_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)

        self._cache[relative_path] = data
        return data

    def load_typed(self, relative_path: str, model: Type[T]) -> T:
        """加载 YAML 并验证为 Pydantic 模型"""
        data = self.load_yaml(relative_path)
        return model.model_validate(data)

    def load_prompt(self, name: str) -> str:
        """加载 Prompt 模板"""
        data = self.load_yaml(f"prompts/{name}.yaml")
        return data.get("prompt", "")

    def load_entities(self, category: str) -> Dict[str, Any]:
        """加载实体词表"""
        return self.load_yaml(f"entities/{category}.yaml")

    def load_intent_mapping(self) -> Dict[str, str]:
        """加载意图映射表"""
        data = self.load_yaml("intents/intent_mapping.yaml")
        return data.get("predicate_intent_map", {})

    def load_monitor_modes(self) -> Dict[int, Dict[str, Any]]:
        """加载监听模式配置"""
        data = self.load_yaml("monitor/monitor_modes.yaml")
        return {int(k): v for k, v in data.get("modes", {}).items()}


# 全局实例
_config_loader: Optional[ConfigLoader] = None


def get_config_loader() -> ConfigLoader:
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader()
    return _config_loader
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_config_loader.py -v`
Expected: PASS (6 tests)

**Step 5: Commit**

```bash
git add brain/config/loader.py tests/unit/test_config_loader.py
git commit -m "$(cat <<'EOF'
feat(config): add unified ConfigLoader for YAML configs

Implement ConfigLoader with caching, typed loading, and convenience
methods for prompts, entities, and intent mappings.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 2.2: 创建配置 YAML 文件

**Files:**
- Create: `brain/config/prompts/intent_refiner.yaml`
- Create: `brain/config/entities/objects.yaml`
- Create: `brain/config/intents/intent_mapping.yaml`
- Create: `brain/config/monitor/monitor_modes.yaml`

**Step 1: Create directory structure**

Run: `mkdir -p brain/config/prompts brain/config/entities brain/config/intents brain/config/monitor`

**Step 2: Create prompts/intent_refiner.yaml**

```yaml
# brain/config/prompts/intent_refiner.yaml
# Intent Refiner Prompt 配置

system: |
  你是一个机器人上层任务规划系统的意图解析器。
  请把用户指令解析为严格的 YAML 格式。

  ## 支持的意图类型
  - fetch_object: 取物/拿东西
  - release_object: 放下/丢弃
  - open_door: 开门
  - stop: 停止/急停
  - navigate: 移动/走到
  - unknown: 无法识别

format_instruction: |
  请输出以下 YAML 格式：

  ```yaml
  # 推理过程
  # 1. 用户说了什么...
  # 2. 关键动词是...
  # 3. 目标实体是...

  intent_type: string      # 意图类型
  slots:                   # 槽位
    target: string         # 目标对象
    location: string       # 位置
  confidence: float        # 置信度 0.0-1.0
  needs_clarification: bool # 是否需要澄清
  ```

examples: |
  输入：拿那个蓝色盒子给我
  输出：
  ```yaml
  # 推理过程
  # 1. 用户使用了"拿"和"给我"，表示取物意图
  # 2. 目标是"蓝色盒子"
  # 3. 表达清晰，无歧义

  intent_type: fetch_object
  slots:
    target: 蓝色盒子
  confidence: 0.95
  needs_clarification: false
  ```

version: "1.0"
```

**Step 3: Create entities/objects.yaml**

```yaml
# brain/config/entities/objects.yaml
# 物体实体词表

objects:
  - pattern: "盒子"
    canonical: "box"
    variations: ["箱子", "盒"]

  - pattern: "瓶子"
    canonical: "bottle"
    variations: ["瓶", "水瓶"]

  - pattern: "杯子"
    canonical: "cup"
    variations: ["杯", "茶杯", "水杯"]

  - pattern: "书"
    canonical: "book"
    variations: ["书本", "书籍"]

colors:
  - pattern: "红色"
    canonical: "red"
    variations: ["红", "红的"]

  - pattern: "蓝色"
    canonical: "blue"
    variations: ["蓝", "蓝的"]

  - pattern: "绿色"
    canonical: "green"
    variations: ["绿", "绿的"]
```

**Step 4: Create intents/intent_mapping.yaml**

```yaml
# brain/config/intents/intent_mapping.yaml
# 谓语动词 → 意图类型映射

predicate_intent_map:
  # fetch_object
  拿: fetch_object
  取: fetch_object
  递: fetch_object
  拿来: fetch_object
  拿过来: fetch_object
  给我: fetch_object

  # release_object
  放: release_object
  放下: release_object
  扔: release_object
  丢: release_object

  # navigate
  去: navigate
  走: navigate
  到: navigate
  过来: navigate

  # open_door / close_door
  开: open_door
  打开: open_door
  关: close_door
  关闭: close_door

  # stop
  停: stop
  别动: stop
  急停: stop
  停止: stop

# 意图优先级（数值越小优先级越高）
intent_priority:
  emergency: 0
  stop: 0
  release_object: 1
  fetch_object: 2
  open_door: 2
  close_door: 2
  navigate: 2
  query: 3
  unknown: 3

# 意图 → RAG 路由映射
intent_rag_routing:
  fetch_object: ["sop", "safety", "ontology"]
  release_object: ["sop", "safety"]
  move_object: ["sop", "safety", "ontology"]
  navigate: ["sop", "semantic"]
  follow: ["sop", "safety"]
  open_door: ["sop", "safety"]
  close_door: ["sop", "safety"]
  stop: ["safety"]
  emergency: ["safety"]
  query: ["semantic", "ontology"]
  unknown: ["semantic"]
```

**Step 5: Create monitor/monitor_modes.yaml**

```yaml
# brain/config/monitor/monitor_modes.yaml
# 监听模式配置

modes:
  0:  # MODE_BASIC
    name: basic
    watch_topics:
      - /controller/status
    thresholds: {}
    escalation: log_only

  1:  # MODE_CTRL_SAFETY
    name: ctrl_safety
    watch_topics:
      - /controller/feedback
      - /safety/collision
      - /safety/force_limit
    thresholds:
      force_limit: 50.0
      collision_dist: 0.05
    escalation: pause_and_report

  2:  # MODE_GRASP
    name: grasp
    watch_topics:
      - /controller/feedback
      - /safety/collision
      - /gripper/contact
      - /gripper/slip_detect
    thresholds:
      slip_threshold: 0.1
      grip_force_min: 5.0
    escalation: retry_or_report

  3:  # MODE_VLM_SEARCH
    name: vlm_search
    watch_topics:
      - /controller/feedback
      - /perception/object_lost
      - /perception/confidence
    thresholds:
      confidence_min: 0.7
    escalation: vlm_summary_to_llm
```

**Step 6: Commit**

```bash
git add brain/config/prompts/ brain/config/entities/ brain/config/intents/ brain/config/monitor/
git commit -m "$(cat <<'EOF'
feat(config): add YAML configuration files

Add externalized configs for:
- LLM prompts (intent_refiner.yaml)
- Entity vocabularies (objects.yaml)
- Intent mappings and priorities (intent_mapping.yaml)
- Monitor modes (monitor_modes.yaml)

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## Phase 3: LLM 结构化输出 (P0)

### Task 3.1: 创建结构化输出解析器

**Files:**
- Create: `brain/llm/structured_output.py`
- Test: `tests/unit/test_structured_output.py`

**Step 1: Write the failing test**

```python
# tests/unit/test_structured_output.py
"""测试 LLM 结构化输出解析器"""
import pytest
from pydantic import BaseModel
from typing import Optional


class MockIntent(BaseModel):
    """测试用意图模型"""
    intent_type: str
    confidence: float
    needs_clarification: bool = False
    slots: dict = {}


class MockLlmClient:
    """Mock LLM 客户端"""
    def __init__(self, responses: list):
        self.responses = responses
        self.call_count = 0

    def chat(self, messages, temperature=0.2):
        from brain.llm.ports import ChatResult
        response = self.responses[min(self.call_count, len(self.responses) - 1)]
        self.call_count += 1
        return ChatResult(content=response, usage={"total_tokens": 100})


def test_structured_output_parser_parses_valid_yaml():
    from brain.llm.structured_output import StructuredOutputParser

    valid_yaml = """```yaml
# 推理过程
# 用户想拿盒子

intent_type: fetch_object
confidence: 0.95
needs_clarification: false
slots:
  target: 蓝色盒子
```"""

    mock_llm = MockLlmClient([valid_yaml])
    parser = StructuredOutputParser(mock_llm)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿那个蓝色盒子"
    )

    assert result.intent_type == "fetch_object"
    assert result.confidence == 0.95
    assert result.slots["target"] == "蓝色盒子"


def test_structured_output_parser_retries_on_invalid_yaml():
    from brain.llm.structured_output import StructuredOutputParser

    invalid_yaml = "not valid yaml {{"
    valid_yaml = """```yaml
intent_type: fetch_object
confidence: 0.9
```"""

    mock_llm = MockLlmClient([invalid_yaml, valid_yaml])
    parser = StructuredOutputParser(mock_llm, max_retries=3)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿盒子"
    )

    assert result.intent_type == "fetch_object"
    assert mock_llm.call_count == 2  # First failed, second succeeded


def test_structured_output_parser_raises_after_max_retries():
    from brain.llm.structured_output import StructuredOutputParser, StructuredOutputError

    invalid_yaml = "not valid yaml {{"

    mock_llm = MockLlmClient([invalid_yaml, invalid_yaml, invalid_yaml])
    parser = StructuredOutputParser(mock_llm, max_retries=3)

    with pytest.raises(StructuredOutputError) as exc_info:
        parser.parse(
            output_type=MockIntent,
            system_prompt="Parse intent",
            user_prompt="拿盒子"
        )

    assert exc_info.value.attempts == 3


def test_structured_output_parser_extracts_yaml_without_fence():
    from brain.llm.structured_output import StructuredOutputParser

    bare_yaml = """intent_type: fetch_object
confidence: 0.85
"""

    mock_llm = MockLlmClient([bare_yaml])
    parser = StructuredOutputParser(mock_llm)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿盒子"
    )

    assert result.intent_type == "fetch_object"
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_structured_output.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.llm.structured_output'"

**Step 3: Write minimal implementation**

```python
# brain/llm/structured_output.py
"""LLM 结构化输出解析器"""
import yaml
from typing import TypeVar, Type, Optional, List
from pydantic import BaseModel, ValidationError

from .ports import LlmPort, ChatMessage


T = TypeVar('T', bound=BaseModel)


class StructuredOutputError(Exception):
    """结构化输出解析错误"""
    def __init__(self, raw_output: str, validation_error: str, attempts: int):
        self.raw_output = raw_output
        self.validation_error = validation_error
        self.attempts = attempts
        super().__init__(f"Failed to parse structured output after {attempts} attempts: {validation_error}")


class StructuredOutputParser:
    """
    结构化输出解析器

    遵循 PocketFlow 原则：
    1. YAML 格式（减少转义错误）
    2. Ask-Verify-Retry 循环
    3. 注释嵌入推理过程
    """

    def __init__(
        self,
        llm: LlmPort,
        max_retries: int = 3,
        temperature: float = 0.2,
    ):
        self.llm = llm
        self.max_retries = max_retries
        self.temperature = temperature

    def parse(
        self,
        output_type: Type[T],
        system_prompt: str,
        user_prompt: str,
        examples: Optional[str] = None,
    ) -> T:
        """
        解析 LLM 输出为指定类型

        Args:
            output_type: 目标 Pydantic 类型
            system_prompt: 系统提示词
            user_prompt: 用户输入
            examples: 可选的示例

        Returns:
            解析后的对象

        Raises:
            StructuredOutputError: 多次重试后仍失败
        """

        format_instruction = self._build_format_instruction(output_type)
        full_system = f"{system_prompt}\n\n{format_instruction}"
        if examples:
            full_system += f"\n\n## 示例\n{examples}"

        last_error = ""
        last_output = ""

        for attempt in range(self.max_retries):
            messages = [
                ChatMessage(role="system", content=full_system),
                ChatMessage(role="user", content=user_prompt),
            ]

            if attempt > 0 and last_error:
                messages.append(ChatMessage(
                    role="user",
                    content=f"上次输出格式错误：{last_error}\n请重新输出正确的 YAML 格式。"
                ))

            result = self.llm.chat(messages, temperature=self.temperature)
            last_output = result.content

            try:
                parsed = self._parse_yaml_output(result.content, output_type)
                return parsed
            except (yaml.YAMLError, ValidationError) as e:
                last_error = str(e)
                continue

        raise StructuredOutputError(last_output, last_error, self.max_retries)

    def _build_format_instruction(self, output_type: Type[BaseModel]) -> str:
        """构建格式说明"""
        schema = output_type.model_json_schema()
        properties = schema.get("properties", {})
        required = schema.get("required", [])

        fields_desc = []
        for name, prop in properties.items():
            field_type = prop.get("type", "any")
            desc = prop.get("description", "")
            req_mark = "!" if name in required else ""
            fields_desc.append(f"  {name}{req_mark}: {field_type}  # {desc}")

        fields_str = "\n".join(fields_desc)

        return f"""## 输出格式要求

请严格按照以下 YAML 格式输出，不要输出其他内容：

```yaml
# 推理过程（必填，写在注释中）
# 1. 分析用户意图...
# 2. 识别关键实体...
# 3. 判断置信度...

{fields_str}
```

注意：
- 使用 YAML 格式，不是 JSON
- 在注释中写明推理过程
- 字段名后的 ! 表示必填字段
"""

    def _parse_yaml_output(self, content: str, output_type: Type[T]) -> T:
        """解析 YAML 输出"""
        # 提取 YAML 代码块
        if "```yaml" in content:
            start = content.index("```yaml") + 7
            end = content.index("```", start)
            yaml_content = content[start:end].strip()
        elif "```" in content:
            start = content.index("```") + 3
            end = content.index("```", start)
            yaml_content = content[start:end].strip()
        else:
            yaml_content = content.strip()

        data = yaml.safe_load(yaml_content)
        return output_type.model_validate(data)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_structured_output.py -v`
Expected: PASS (4 tests)

**Step 5: Commit**

```bash
git add brain/llm/structured_output.py tests/unit/test_structured_output.py
git commit -m "$(cat <<'EOF'
feat(llm): add StructuredOutputParser with Ask-Verify-Retry

Implement YAML-based structured output parsing with automatic retry
on parse failures. Supports CoT reasoning in YAML comments.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## Phase 4: SharedState 类型定义 (P1)

### Task 4.1: 创建 SharedState Pydantic 模型

**Files:**
- Create: `brain/schemas/shared_state.py`
- Test: `tests/unit/test_shared_state.py`

**Step 1: Write the failing test**

```python
# tests/unit/test_shared_state.py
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
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/unit/test_shared_state.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'brain.schemas.shared_state'"

**Step 3: Write minimal implementation**

```python
# brain/schemas/shared_state.py
"""SharedState 完整类型定义"""
from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from .state import BrainState, AuditEvent
from .instruction import Instruction, Intent
from .actions import ActionSequence, ControllerFeedback


class SessionContext(BaseModel):
    """会话上下文"""
    current_entities: Dict[str, Any] = Field(default_factory=dict)
    history_stack: List[Dict[str, Any]] = Field(default_factory=list)


class PhysicalSnapshot(BaseModel):
    """物理状态快照"""
    robot_state: Dict[str, Any] = Field(default_factory=dict)
    arm_pose: Optional[Dict[str, float]] = None
    grasped_object: Optional[str] = None
    gripper_width: float = 0.08
    safety_zone: Optional[str] = None


class GlobalState(BaseModel):
    """全局状态"""
    brain_state: BrainState = Field(default_factory=BrainState)
    interrupt_flag: bool = False
    interrupt_signal: Optional[str] = None
    last_error: Optional[str] = None
    active_goal_id: Optional[str] = None
    last_sent_task_id: Optional[str] = None


class Ports(BaseModel):
    """端口注册表（类型提示用，实际存储对象引用）"""
    class Config:
        arbitrary_types_allowed = True

    controller: Any = None
    topic_bus: Any = None
    safety_rag: Any = None
    sop_rag: Any = None
    llm: Any = None
    event_log: Any = None


class SharedState(BaseModel):
    """完整的 Shared 状态定义"""
    class Config:
        arbitrary_types_allowed = True

    # 命名空间
    Global_State: GlobalState = Field(default_factory=GlobalState)
    Session_Context: SessionContext = Field(default_factory=SessionContext)
    Physical_Snapshot: PhysicalSnapshot = Field(default_factory=PhysicalSnapshot)

    # 当前处理对象
    current_instruction: Optional[Instruction] = None
    current_intent: Optional[Intent] = None
    current_action_sequence: Optional[ActionSequence] = None

    # 反馈
    latest_controller_feedback: Optional[ControllerFeedback] = None
    clarification_prompt: Optional[str] = None

    # 审计
    audit_log: List[AuditEvent] = Field(default_factory=list)

    # 端口（运行时注入）
    ports: Dict[str, Any] = Field(default_factory=dict)
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/unit/test_shared_state.py -v`
Expected: PASS (5 tests)

**Step 5: Commit**

```bash
git add brain/schemas/shared_state.py tests/unit/test_shared_state.py
git commit -m "$(cat <<'EOF'
feat(schemas): add SharedState Pydantic model

Define typed SharedState with GlobalState, SessionContext, PhysicalSnapshot
namespaces. Provides type safety for shared dict access in nodes.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## Phase 5: 测试架构建设 (P1)

### Task 5.1: 创建测试目录结构和 conftest

**Files:**
- Create: `tests/conftest.py`
- Create: `tests/fixtures/__init__.py`
- Create: `tests/fixtures/scenarios/__init__.py`
- Create: `tests/mocks/__init__.py`

**Step 1: Create directory structure**

Run: `mkdir -p tests/fixtures/scenarios tests/mocks tests/unit tests/component tests/integration tests/e2e`

**Step 2: Create tests/conftest.py**

```python
# tests/conftest.py
"""共享测试 fixtures"""
import pytest
from pathlib import Path
from typing import Dict, Any

from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.contracts.registry import ContractValidator
from brain.schemas.shared_state import SharedState, GlobalState, PhysicalSnapshot
from brain.schemas.state import BrainState, BrainStatus
from brain.schemas.instruction import Instruction


# ============ 基础设施 Fixtures ============

@pytest.fixture
def sim_clock():
    """模拟时钟"""
    return SimClock()


@pytest.fixture
def sim_scheduler(sim_clock):
    """模拟调度器"""
    return SimScheduler(sim_clock)


@pytest.fixture
def contract_validator():
    """契约验证器（非严格模式）"""
    return ContractValidator(strict=False)


@pytest.fixture
def strict_contract_validator():
    """严格契约验证器"""
    return ContractValidator(strict=True)


# ============ 状态 Fixtures ============

@pytest.fixture
def empty_shared() -> Dict[str, Any]:
    """空的 shared 字典"""
    return SharedState().model_dump()


@pytest.fixture
def idle_shared() -> Dict[str, Any]:
    """IDLE 状态的 shared"""
    state = SharedState(
        Global_State=GlobalState(
            brain_state=BrainState(status=BrainStatus.IDLE)
        )
    )
    return state.model_dump()


@pytest.fixture
def fetch_instruction_shared(idle_shared) -> Dict[str, Any]:
    """包含取物指令的 shared"""
    idle_shared["current_instruction"] = Instruction(
        type="text",
        content="拿那个蓝色盒子给我",
        timestamp=0.0,
        session_id="test_001",
    ).model_dump()
    return idle_shared


# ============ 工具函数 ============

def load_scenario_yaml(name: str) -> Dict[str, Any]:
    """加载 YAML 场景文件"""
    import yaml
    scenario_dir = Path(__file__).parent / "fixtures" / "scenarios"
    with open(scenario_dir / f"{name}.yaml", 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)
```

**Step 3: Create empty __init__.py files**

```python
# tests/fixtures/__init__.py
# tests/fixtures/scenarios/__init__.py
# tests/mocks/__init__.py
# (all empty)
```

**Step 4: Commit**

```bash
git add tests/conftest.py tests/fixtures/ tests/mocks/
git commit -m "$(cat <<'EOF'
test: add shared fixtures and test directory structure

Create test infrastructure with SimClock, SimScheduler, ContractValidator
fixtures and shared state helpers.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 5.2: 创建语义验证控制器

**Files:**
- Create: `tests/mocks/semantic_controller.py`
- Test: `tests/mocks/test_semantic_controller.py`

**Step 1: Write the failing test**

```python
# tests/mocks/test_semantic_controller.py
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
```

**Step 2: Run test to verify it fails**

Run: `pytest tests/mocks/test_semantic_controller.py -v`
Expected: FAIL with "ModuleNotFoundError: No module named 'tests.mocks.semantic_controller'"

**Step 3: Write minimal implementation**

```python
# tests/mocks/semantic_controller.py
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
            self._send_failure(set_result, goal_id, "SEMANTIC_VALIDATION_FAILED", str(errors))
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
```

**Step 4: Run test to verify it passes**

Run: `pytest tests/mocks/test_semantic_controller.py -v`
Expected: PASS (3 tests)

**Step 5: Commit**

```bash
git add tests/mocks/semantic_controller.py tests/mocks/test_semantic_controller.py
git commit -m "$(cat <<'EOF'
test: add SemanticController for integration testing

Implement mock controller that validates ActionSequence semantics,
simulates primitive execution, and updates physical state.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

### Task 5.3: 创建 YAML 场景文件

**Files:**
- Create: `tests/fixtures/scenarios/fetch_object_success.yaml`
- Create: `tests/fixtures/scenarios/fetch_object_slip_replan.yaml`

**Step 1: Create fetch_object_success.yaml**

```yaml
# tests/fixtures/scenarios/fetch_object_success.yaml

name: fetch_object_success
description: 成功取物场景

instruction:
  type: text
  content: "拿那个蓝色盒子给我"
  session_id: "test_fetch_001"

initial_physical_state:
  robot_x: 0.0
  robot_y: 0.0
  robot_z: 0.0
  gripper_width: 0.08
  gripper_holding: false
  grasped_object: null

execution:
  monitor_mode_id: 1
  default_step_delay_s: 0.01
  step_scenarios: {}

expected:
  final_status: SUCCEEDED
  final_physical_state:
    gripper_holding: true
    grasped_object: "object_grabbed"
  primitives_executed: 3
  contract_violations: 0
```

**Step 2: Create fetch_object_slip_replan.yaml**

```yaml
# tests/fixtures/scenarios/fetch_object_slip_replan.yaml

name: fetch_object_slip_replan
description: 取物时滑动失败，触发 replan

instruction:
  type: text
  content: "拿那个蓝色盒子给我"
  session_id: "test_slip_001"

initial_physical_state:
  robot_x: 0.0
  robot_y: 0.0
  robot_z: 0.0
  gripper_width: 0.08
  gripper_holding: false

execution:
  monitor_mode_id: 1
  step_monitor_overrides:
    2: 2  # 抓取步骤用 MODE_GRASP
  step_scenarios:
    2:
      scenario: slip_detected
      slip_value: 0.15

expected:
  final_status: FAILED
  failure_step: 2
  failure_type: slip_detected
  escalation_generated: true
  escalation_suggested_action: REPLAN
```

**Step 3: Commit**

```bash
git add tests/fixtures/scenarios/
git commit -m "$(cat <<'EOF'
test: add YAML scenario files for E2E testing

Add fetch_object_success and fetch_object_slip_replan scenarios
for declarative test configuration.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## Phase 6: 集成验证 (P2)

### Task 6.1: 添加契约验证集成测试

**Files:**
- Create: `tests/integration/test_contract_validation.py`

**Step 1: Write the integration test**

```python
# tests/integration/test_contract_validation.py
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
```

**Step 2: Run test to verify it passes**

Run: `pytest tests/integration/test_contract_validation.py -v`
Expected: PASS (3 tests)

**Step 3: Commit**

```bash
git add tests/integration/test_contract_validation.py
git commit -m "$(cat <<'EOF'
test: add contract validation integration tests

Verify end-to-end contract validation for action sequences and
topic messages through the full simulation stack.

Co-Authored-By: Claude Opus 4.5 <noreply@anthropic.com>
EOF
)"
```

---

## 验收检查清单

完成所有任务后，运行以下命令验证：

```bash
# 1. 运行所有新增测试
pytest tests/contracts/ tests/unit/ tests/mocks/ tests/integration/ -v

# 2. 检查导入是否正常
python -c "from brain.contracts import TopicName, ActionName; print('Contracts OK')"
python -c "from brain.config.loader import ConfigLoader; print('Config OK')"
python -c "from brain.llm.structured_output import StructuredOutputParser; print('LLM OK')"
python -c "from brain.schemas.shared_state import SharedState; print('Schemas OK')"

# 3. 检查配置文件存在
ls brain/config/prompts/intent_refiner.yaml
ls brain/config/entities/objects.yaml
ls brain/config/intents/intent_mapping.yaml
ls brain/config/monitor/monitor_modes.yaml

# 4. 运行类型检查（如果有 mypy）
# mypy brain/contracts/ brain/config/loader.py brain/llm/structured_output.py
```

---

## 后续任务（未在本计划中详细展开）

以下任务需要在完成 Phase 1-6 后继续规划：

1. **重构 IntentRefinerNode** — 使用 StructuredOutputParser 和 YAML prompts
2. **重构 EntityLinkerNode** — 使用外部 YAML 词表
3. **实现 ScenarioRunner** — E2E 测试运行器
4. **集成 ExecutionMemory** — 滑动窗口机制
5. **完善 monitor_mode 响应** — 按模式生成事件

---

**Plan complete and saved to `docs/plans/2026-01-23-ros-layer-refactor-impl-plan.md`.**

Two execution options:

**1. Subagent-Driven (this session)** - I dispatch fresh subagent per task, review between tasks, fast iteration

**2. Parallel Session (separate)** - Open new session with executing-plans, batch execution with checkpoints

Which approach?
