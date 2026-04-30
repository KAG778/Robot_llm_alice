# ROS 层重构与系统测试架构设计

## 设计决策汇总

| 决策项 | 选择 |
|--------|------|
| 接口契约方式 | Pydantic 模型 + 运行时验证 |
| 配置格式 | YAML（符合 PocketFlow 规范） |
| LLM 输出格式 | YAML（减少转义错误） |
| 验证策略 | Ask-Verify-Retry 循环 |
| 下层模拟 | 语义验证控制器（可配置场景） |
| 测试架构 | 四层金字塔（单元→组件→集成→E2E） |

---

## 第一部分：问题诊断全景

### 1.1 系统数据流

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                                    上层 (Brain)                                      │
│                                                                                     │
│  ┌──────────┐    ┌──────────────┐    ┌──────────────┐    ┌──────────────────┐      │
│  │Instruction│───▶│ EntityLinker │───▶│IntentRefiner │───▶│ ConflictAnalyzer │      │
│  │  (输入)   │    │   (L1)       │    │  (L1+LLM)    │    │     (L2)         │      │
│  └──────────┘    └──────────────┘    └──────────────┘    └────────┬─────────┘      │
│                                                                    │                │
│                         ┌─────────────────────────────────────────┼────────────┐   │
│                         │                                         ▼            │   │
│                         │    ┌──────────────┐    ┌──────────────────────────┐  │   │
│                         │    │SafetyValidator│───▶│    SupervisorFSM (L3)    │  │   │
│                         │    │    (L2+RAG)   │    │  _generate_action_seq()  │  │   │
│                         │    └──────────────┘    └───────────┬──────────────┘  │   │
│                         │                                     │                 │   │
│  ┌────────────────────┐ │                                     ▼                 │   │
│  │   shared 字典       │ │              ┌──────────────────────────────────────┐│   │
│  │ ├─Global_State     │◀┼──────────────│        ActionSequence               ││   │
│  │ ├─Session_Context  │ │              │  (Pydantic, 但参数硬编码)            ││   │
│  │ ├─Physical_Snapshot│ │              └──────────────────────────────────────┘│   │
│  │ ├─ports{}          │ │                                                       │   │
│  │ └─current_*        │ │                                                       │   │
│  └────────────────────┘ │                                                       │   │
│                         └───────────────────────────────────────────────────────┘   │
└───────────────────────────────────────────────┬─────────────────────────────────────┘
                                                │
                                                ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              接口层 (interfaces)                                     │
│                                                                                     │
│  ┌──────────────────────┐         ┌─────────────────────────────────────────────┐  │
│  │  ControllerPort      │         │              ros2_sim                        │  │
│  │  (抽象接口)           │         │  ┌─────────┐  ┌──────────┐  ┌───────────┐   │  │
│  │                      │────────▶│  │TopicBus │  │ActionBus │  │SimScheduler│   │  │
│  │  send_action_sequence│         │  │ (Any)   │  │  (Any)   │  │            │   │  │
│  │  cancel              │         │  └────┬────┘  └────┬─────┘  └───────────┘   │  │
│  └──────────────────────┘         │       │            │                         │  │
│                                   │       │ 无类型验证  │ 无类型验证               │  │
│                                   └───────┼────────────┼─────────────────────────┘  │
└───────────────────────────────────────────┼────────────┼────────────────────────────┘
                                            │            │
                                            ▼            ▼
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              下层 (fake_controller)                                  │
│                                                                                     │
│  ┌────────────────────────────────────────────────────────────────────────────────┐ │
│  │  def fake_controller(goal_id, goal, send_feedback, set_result):                │ │
│  │      # 仅打印 + 返回固定 feedback                                               │ │
│  │      # 无语义验证、无时序模拟、无异常场景                                         │ │
│  └────────────────────────────────────────────────────────────────────────────────┘ │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

### 1.2 问题分类统计

| 类别 | 问题数 | 优先级 |
|------|--------|--------|
| A. 上层 LLM/Node 设计 | 7 | P0 |
| B. 接口层契约验证 | 8 | P0 |
| C. 下层模拟完整性 | 6 | P1 |
| D. 数据流一致性 | 5 | P1 |
| E. 架构/配置规范 | 4 | P2 |
| **总计** | **30** | - |

---

## 第二部分：详细问题诊断

### A. 上层问题（7 项）

| # | 问题 | 位置 | 现状 | 影响 | 改进方案 |
|---|------|------|------|------|----------|
| A1 | LLM 输出格式 | `intent_refiner.py:63-67` | JSON 格式 | 转义错误、tokenization 困难 | 改用 YAML 格式 |
| A2 | 无 Verify-Retry | `intent_refiner.py:68-78` | `try/except` 返回 `None` | LLM 输出错误时静默失败 | Ask-Verify-Retry 循环 |
| A3 | Prompt 硬编码 | `intent_refiner.py:60-66` | 内联字符串 | 难以维护、无版本控制 | YAML 配置文件 |
| A4 | 无推理注释 | 同上 | 直接输出结构 | 无法追溯 LLM 决策逻辑 | YAML 注释嵌入 CoT |
| A5 | Intent 分类硬编码 | `intent_refiner.py:28-36` | `if "拿" in content` | 无法扩展、无索引 | 索引选择 + 配置表 |
| A6 | Entity 正则硬编码 | `entity_linker.py:25-36` | 内联正则 | 新实体需改代码 | 外部 YAML 词表 |
| A7 | ActionSequence 参数硬编码 | `supervisor_fsm.py:69-73` | `{"x": 1.0, "y": 2.0}` | 无法从 slots 动态绑定 | 模板语法 + slot 填充 |

### B. 接口层问题（8 项）

| # | 问题 | 位置 | 现状 | 影响 | 改进方案 |
|---|------|------|------|------|----------|
| B1 | TopicBus 无类型验证 | `topics.py:15` | `msg: Any` | 发布任意数据不报错 | 按话题名验证 Pydantic |
| B2 | ActionBus 无类型验证 | `actions.py:20` | `goal: Any` | 发送错误格式不报错 | 按 action 名验证 goal |
| B3 | 话题名散落 | 多处 | 魔法字符串 | 重构困难、易拼写错误 | `TopicName` 枚举 |
| B4 | Action 名散落 | 多处 | 魔法字符串 | 同上 | `ActionName` 枚举 |
| B5 | 无契约注册表 | 无 | 不存在 | 后期对接需人工对照 | `ContractRegistry` |
| B6 | QoS 未使用 | `qos.py` | 定义了但 publish 未强制 | QoS 约束形同虚设 | 验证 deadline 等 |
| B7 | 无消息时间戳 | 所有消息 | 无 header.stamp | 无法做时序验证 | 添加 ROS Header |
| B8 | feedback 路径不一致 | `actions.py:64,70` | 同时发 callback + topic | 语义不明确 | 明确单一路径 |

### C. 下层模拟问题（6 项）

| # | 问题 | 位置 | 现状 | 影响 | 改进方案 |
|---|------|------|------|------|----------|
| C1 | fake_controller 过于简单 | `run_sim.py:36-43` | 固定返回 SUCCESS | 无法验证异常路径 | 可配置响应场景 |
| C2 | 无 primitive 执行验证 | 同上 | 忽略 primitives 内容 | 无法验证动作序列正确性 | 逐 primitive 验证 |
| C3 | 无时序模拟 | 同上 | 瞬时完成 | 无法验证超时、中断 | 模拟执行耗时 |
| C4 | 无物理状态更新 | 同上 | `Physical_Snapshot` 不变 | 闭环验证断裂 | 更新 grasped_object 等 |
| C5 | 无 monitor_mode 响应 | `monitor_config.py` vs `fake_controller` | 定义了但未连接 | 监听机制无法验证 | 按 mode 生成事件 |
| C6 | 无 StepProgress 上报 | `monitor.py` 定义了但未使用 | 无逐步反馈 | ��法验证步进监听 | 按 step 上报 |

### D. 数据流问题（5 项）

| # | 问题 | 位置 | 现状 | 影响 | 改进方案 |
|---|------|------|------|------|----------|
| D1 | shared 无 Schema | 所有 Node | `shared.get("xxx")` | 拼写错误无提示、重构困难 | `SharedState` Pydantic |
| D2 | SharedStore 与 shared 分离 | `run_sim.py:48-49` | 用 `get_dict()` 绕过 | 版本/时间戳机制失效 | 统一访问接口 |
| D3 | ports 注册松散 | `run_sim.py:58-64` | 手动 dict | 缺少类型检查 | `PortRegistry` 类 |
| D4 | Physical_Snapshot 不更新 | 运行期间 | 始终为 `{}` | 安全验证无依据 | 控制器更新状态 |
| D5 | ExecutionMemory 未使用 | `monitor.py:70-93` | 定义完善但无人调用 | 滑动窗口机制未激活 | 集成到 FeedbackHandler |

### E. 架构/配置问题（4 项）

| # | 问题 | 位置 | 现状 | 影响 | 改进方案 |
|---|------|------|------|------|----------|
| E1 | monitor_config 是 dict | `monitor_config.py` | 纯 Python dict | 无验证、无 YAML 外部化 | Pydantic + YAML |
| E2 | 无统一配置入口 | 分散 | env/硬编码/config 混合 | 难以管理 | 统一 ConfigLoader |
| E3 | RAG stub 与契约分离不清 | `rag_stub.py` | 内联测试数据 | 应分离为 fixture + 契约 | 分离契约和 stub |
| E4 | L4 节点未集成 | `replan_flow.py` | stitcher 硬编码参数 | 无法验证 replan 语义 | 模板化参数绑定 |

---

## 第三部分：重构目标架构

### 3.1 目录结构

```
brain/
├── config/
│   ├── __init__.py
│   ├── loader.py              # 统一配置加载器
│   ├── prompts/               # LLM Prompt YAML
│   │   ├── intent_refiner.yaml
│   │   └── safety_validator.yaml
│   ├── entities/              # 实体词表 YAML
│   │   ├── objects.yaml
│   │   ├── colors.yaml
│   │   └── locations.yaml
│   ├── intents/               # 意图配置 YAML
│   │   └── intent_mapping.yaml
│   └── monitor/               # 监听配置 YAML
│       └── monitor_modes.yaml
├── contracts/                 # 契约定义（新增）
│   ├── __init__.py
│   ├── topics.py              # 话题契约
│   ├── actions.py             # Action 契约
│   ├── messages.py            # 消息类型定义
│   └── registry.py            # 契约注册表
├── interfaces/
│   ├── __init__.py
│   ├── controller_ports.py    # 重构：添加验证
│   └── ros2_sim/
│       ├── __init__.py
│       ├── clock.py
│       ├── scheduler.py
│       ├── qos.py
│       ├── topics.py          # 重构：添加契约验证
│       ├── actions.py         # 重构：添加契约验证
│       └── validated_bus.py   # 新增：验证装饰器
├── llm/
│   ├── __init__.py
│   ├── ports.py
│   ├── qwen_client.py
│   └── structured_output.py   # 新增：YAML 解析 + Verify-Retry
├── schemas/
│   ├── __init__.py
│   ├── shared_state.py        # 新增：SharedState 类型定义
│   ├── instruction.py
│   ├── actions.py
│   ├── state.py
│   ├── world.py
│   └── monitor.py
└── nodes/
    └── ...                    # 各层节点（按需重构）
```

### 3.2 契约层设计

```python
# brain/contracts/topics.py

from enum import Enum
from typing import Dict, Type, Optional
from pydantic import BaseModel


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


class ActionName(str, Enum):
    """所有 Action 名集中定义"""
    EXECUTE_ACTION_SEQUENCE = "/controller/execute_action_sequence"
    NAVIGATE_TO = "/navigation/navigate_to"
    GRASP_OBJECT = "/manipulation/grasp"
```

```python
# brain/contracts/messages.py

from typing import Optional
from pydantic import BaseModel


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
    slip_value: float  # 0.0 ~ 1.0


class ConfidenceMsg(BaseModel):
    """置信度消息"""
    header: RosHeader
    object_id: str
    confidence: float  # 0.0 ~ 1.0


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

```python
# brain/contracts/registry.py

from typing import Dict, Type, Tuple, Optional, Any
from pydantic import BaseModel, ValidationError

from .topics import TopicName, ActionName
from .messages import (
    RosHeader, CollisionMsg, SlipDetectMsg,
    ConfidenceMsg, GripperContactMsg, ForceLimitMsg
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
        self.violations: list[ContractViolation] = []

    def validate_topic_msg(self, topic: str, msg: Any) -> bool:
        """验证话题消息符合契约"""
        try:
            topic_enum = TopicName(topic)
        except ValueError:
            # 未注册的话题，非严格模式下放行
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
                pass  # 已经是正确类型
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

### 3.3 验证增强的 Bus

```python
# brain/interfaces/ros2_sim/validated_bus.py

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

    def __init__(self, scheduler: SimScheduler, latency_s: float = 0.001,
                 topic_bus=None, validator: Optional[ContractValidator] = None):
        super().__init__(scheduler, latency_s, topic_bus)
        self._validator = validator or ContractValidator(strict=False)

    def send_goal(self, action: str, goal: Any) -> str:
        """发送 Goal（带契约验证）"""
        self._validator.validate_action_goal(action, goal)
        return super().send_goal(action, goal)

    def get_violations(self):
        return self._validator.violations
```

### 3.4 SharedState 类型定义

```python
# brain/schemas/shared_state.py

from typing import Dict, Any, Optional, List
from pydantic import BaseModel, Field

from .state import BrainState, AuditEvent
from .instruction import Instruction, Intent
from .actions import ActionSequence, ControllerFeedback
from .monitor import ExecutionMemory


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

    # 记忆
    execution_memory: Optional[ExecutionMemory] = None

    # 端口（运行时注入）
    ports: Dict[str, Any] = Field(default_factory=dict)
```

### 3.5 LLM 结构化输出

```python
# brain/llm/structured_output.py

import yaml
import time
from typing import TypeVar, Type, Optional, Callable
from pydantic import BaseModel, ValidationError

from .ports import LlmPort, ChatMessage, ChatResult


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

        # 构建带 YAML 格式要求的 prompt
        format_instruction = self._build_format_instruction(output_type)
        full_system = f"{system_prompt}\n\n{format_instruction}"
        if examples:
            full_system += f"\n\n## 示例\n{examples}"

        last_error = ""
        last_output = ""

        for attempt in range(self.max_retries):
            # Ask
            messages = [
                ChatMessage(role="system", content=full_system),
                ChatMessage(role="user", content=user_prompt),
            ]

            # 重试时添加错误反馈
            if attempt > 0 and last_error:
                messages.append(ChatMessage(
                    role="user",
                    content=f"上次输出格式错误：{last_error}\n请重新输出正确的 YAML 格式。"
                ))

            result = self.llm.chat(messages, temperature=self.temperature)
            last_output = result.content

            # Verify
            try:
                parsed = self._parse_yaml_output(result.content, output_type)
                return parsed
            except (yaml.YAMLError, ValidationError) as e:
                last_error = str(e)
                continue

        # Retry exhausted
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

        # 解析 YAML（保留注释用于审计）
        data = yaml.safe_load(yaml_content)

        # 验证并构造对象
        return output_type.model_validate(data)
```

### 3.6 配置加载器

```python
# brain/config/loader.py

import os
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

---

## 第四部分：系统测试架构

### 4.1 测试分层架构

```
┌─────────────────────────────────────────────────────────────────────────────────────┐
│                              测试金字塔                                              │
│                                                                                     │
│                           ┌─────────────────┐                                       │
│                           │  E2E 场景测试    │  ← YAML 驱动，完整闭环                │
│                           │  (Scenario)      │     验证真实用户场景                  │
│                           └────────┬────────┘                                       │
│                                    │                                                │
│                      ┌─────────────┴─────────────┐                                  │
│                      │      集成测试 (Integration) │  ← 跨层交互验证                  │
│                      │  上层↔接口层↔模拟下层      │     契约验证、时序验证             │
│                      └─────────────┬─────────────┘                                  │
│                                    │                                                │
│           ┌────────────────────────┴────────────────────────┐                       │
│           │              组件测试 (Component)                │  ← 单 Node/单 Flow    │
│           │  L1 Nodes, L2 Gates, L3 FSM, L4 Replan          │     Mock 依赖         │
│           └────────────────────────┬────────────────────────┘                       │
│                                    │                                                │
│  ┌─────────────────────────────────┴─────────────────────────────────────┐          │
│  │                       单元测试 (Unit)                                  │          │
│  │  Schemas, Clock, Scheduler, TopicBus, ActionBus, SharedStore          │          │
│  └───────────────────────────────────────────────────────────────────────┘          │
└─────────────────────────────────────────────────────────────────────────────────────┘
```

### 4.2 测试目录结构

```
tests/
├── conftest.py                    # 共享 fixtures
├── contracts/                     # 契约定义 & 验证
│   ├── __init__.py
│   ├── test_topic_contracts.py
│   └── test_action_contracts.py
├── fixtures/                      # 测试数据
│   ├── scenarios/                 # YAML 场景文件
│   │   ├── fetch_object_success.yaml
│   │   ├── fetch_object_slip_replan.yaml
│   │   ├── emergency_stop.yaml
│   │   └── multi_intent_sequence.yaml
│   ├── prompts/                   # LLM prompt fixtures
│   │   └── mock_responses.yaml
│   └── rag_data/                  # RAG 测试数据
│       └── safety_rules.yaml
├── mocks/                         # Mock 组件
│   ├── __init__.py
│   ├── semantic_controller.py     # 语义验证控制器
│   ├── llm_mock.py                # LLM Mock
│   └── rag_mock.py                # RAG Mock
├── unit/                          # 单元测试
│   ├── test_schemas.py
│   ├── test_shared_store.py
│   ├── test_ros2sim_core.py
│   └── test_config_loader.py
├── component/                     # 组件测试
│   ├── test_l1_nodes.py
│   ├── test_l2_gates.py
│   ├── test_l3_supervisor.py
│   └── test_l4_replan.py
├── integration/                   # 集成测试
│   ├── test_contract_validation.py
│   ├── test_timing_sequence.py
│   ├── test_feedback_loop.py
│   └── test_monitor_integration.py
└── e2e/                           # 端到端场景测试
    ├── test_scenario_runner.py
    └── test_semantic_verification.py
```

### 4.3 共享 Fixtures

```python
# tests/conftest.py

import pytest
from pathlib import Path
from typing import Dict, Any

from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus, ValidatedActionBus
from brain.contracts.registry import ContractValidator
from brain.schemas.shared_state import SharedState, GlobalState, PhysicalSnapshot
from brain.schemas.state import BrainState, BrainStatus
from brain.schemas.instruction import Instruction

from tests.mocks.semantic_controller import SemanticController, ExecutionScenario
from tests.mocks.llm_mock import MockLlmClient
from tests.mocks.rag_mock import MockRagFactory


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
    """契约验证器（非严格模式，记录违反但不抛异常）"""
    return ContractValidator(strict=False)


@pytest.fixture
def strict_contract_validator():
    """严格契约验证器（违反时抛异常）"""
    return ContractValidator(strict=True)


@pytest.fixture
def topic_bus(sim_scheduler, contract_validator):
    """带验证的 TopicBus"""
    return ValidatedTopicBus(sim_scheduler, contract_validator)


@pytest.fixture
def action_bus(sim_scheduler, topic_bus, contract_validator):
    """带验证的 ActionBus"""
    return ValidatedActionBus(sim_scheduler, topic_bus=topic_bus, validator=contract_validator)


# ============ 控制器 Fixtures ============

@pytest.fixture
def semantic_controller(sim_scheduler, topic_bus, contract_validator):
    """语义验证控制器"""
    return SemanticController(
        scheduler=sim_scheduler,
        topic_bus=topic_bus,
        contract_validator=contract_validator,
    )


@pytest.fixture
def registered_controller(action_bus, semantic_controller):
    """注册到 ActionBus 的语义控制器"""
    from brain.contracts.topics import ActionName
    action_bus.register_server(
        ActionName.EXECUTE_ACTION_SEQUENCE.value,
        semantic_controller.handle_action_sequence,
    )
    return semantic_controller


# ============ Mock Fixtures ============

@pytest.fixture
def mock_llm():
    """Mock LLM 客户端"""
    return MockLlmClient()


@pytest.fixture
def mock_rags():
    """Mock RAG 集合"""
    return MockRagFactory.create_all()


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


# ============ 场景 Fixtures ============

@pytest.fixture
def success_scenario():
    """成功执行场景"""
    return ExecutionScenario(
        name="success",
        default_step_delay_s=0.01,
        monitor_mode_id=1,
    )


@pytest.fixture
def slip_failure_scenario():
    """抓取滑动失败场景"""
    from tests.mocks.semantic_controller import StepScenario, ScenarioType
    return ExecutionScenario(
        name="slip_failure",
        default_step_delay_s=0.01,
        monitor_mode_id=1,
        step_monitor_overrides={2: 2},  # 抓取步骤用 MODE_GRASP
        step_scenarios={
            2: StepScenario(
                step_idx=2,
                scenario=ScenarioType.SLIP_DETECTED,
                slip_value=0.15,
            )
        },
    )


# ============ 工具函数 ============

def load_scenario_yaml(name: str) -> Dict[str, Any]:
    """加载 YAML 场景文件"""
    import yaml
    scenario_dir = Path(__file__).parent / "fixtures" / "scenarios"
    with open(scenario_dir / f"{name}.yaml", 'r', encoding='utf-8') as f:
        return yaml.safe_load(f)
```

### 4.4 语义验证控制器

```python
# tests/mocks/semantic_controller.py

"""
语义验证控制器

核心职责：
1. 验证接收到的 ActionSequence 语义正确性
2. 按 primitive 逐步执行并生成对应事件
3. 模拟各种执行场景（成功/失败/超时/中断）
4. 更新 Physical_Snapshot 状态
5. 按 monitor_mode 生成对应的监听事件
"""

import time
from enum import Enum
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

from pydantic import BaseModel

from brain.schemas.actions import (
    ActionSequence, ActionPrimitive, PrimitiveType,
    ControllerFeedback, FeedbackStatus
)
from brain.schemas.monitor import StepProgress, StepStatus, EscalationReport
from brain.config.monitor_config import MONITOR_MODE_TABLE
from brain.contracts.messages import RosHeader, CollisionMsg, SlipDetectMsg, ConfidenceMsg
from brain.contracts.topics import TopicName
from brain.contracts.registry import ContractValidator


# ============ 执行场景配置 ============

class ScenarioType(str, Enum):
    """执行场景类型"""
    SUCCESS = "success"
    FAIL_AT_STEP = "fail_at_step"
    TIMEOUT_AT_STEP = "timeout_at_step"
    SLIP_DETECTED = "slip_detected"
    COLLISION_DETECTED = "collision_detected"
    OBJECT_LOST = "object_lost"
    CANCEL_REQUESTED = "cancel_requested"


@dataclass
class StepScenario:
    """单步执行场景配置"""
    step_idx: int
    scenario: ScenarioType
    delay_s: float = 0.1
    error_details: Optional[str] = None
    slip_value: float = 0.0
    collision_distance: float = 1.0
    confidence_value: float = 1.0


@dataclass
class ExecutionScenario:
    """完整执行场景配置"""
    name: str
    default_step_delay_s: float = 0.1
    step_scenarios: Dict[int, StepScenario] = field(default_factory=dict)
    monitor_mode_id: int = 1
    step_monitor_overrides: Optional[Dict[int, int]] = None


# ============ 物理状态模拟 ============

@dataclass
class SimulatedPhysicalState:
    """模拟的物理状态"""
    robot_x: float = 0.0
    robot_y: float = 0.0
    robot_z: float = 0.0
    gripper_width: float = 0.08
    gripper_holding: bool = False
    grasped_object: Optional[str] = None
    arm_pose: Dict[str, float] = field(default_factory=dict)

    def to_snapshot(self) -> Dict[str, Any]:
        """转换为 Physical_Snapshot 格式"""
        return {
            "robot_state": {"x": self.robot_x, "y": self.robot_y, "z": self.robot_z},
            "arm_pose": self.arm_pose,
            "grasped_object": self.grasped_object,
            "gripper_width": self.gripper_width,
        }


# ============ 执行记录 ============

@dataclass
class PrimitiveExecutionRecord:
    """Primitive 执行记录"""
    step_idx: int
    primitive: PrimitiveType
    params: Dict[str, Any]
    start_time: float
    end_time: float
    status: StepStatus
    events_emitted: List[str] = field(default_factory=list)
    state_before: Optional[Dict] = None
    state_after: Optional[Dict] = None


@dataclass
class ExecutionTrace:
    """完整执行轨迹"""
    task_id: str
    goal_id: str
    start_time: float
    end_time: Optional[float] = None
    final_status: Optional[FeedbackStatus] = None
    primitive_records: List[PrimitiveExecutionRecord] = field(default_factory=list)
    events_timeline: List[Dict[str, Any]] = field(default_factory=list)

    def add_event(self, event_type: str, topic: str, data: Any):
        self.events_timeline.append({
            "time": time.time(),
            "type": event_type,
            "topic": topic,
            "data": data,
        })


# ============ 语义验证控制器 ============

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
        self._current_trace: Optional[ExecutionTrace] = None
        self._active_monitor_mode: int = 0

        self._execution_history: List[ExecutionTrace] = []

        self._on_step_complete: Optional[Callable[[StepProgress], None]] = None
        self._on_escalation: Optional[Callable[[EscalationReport], None]] = None

    def set_scenario(self, scenario: ExecutionScenario):
        """设置执行场景"""
        self._current_scenario = scenario
        self._active_monitor_mode = scenario.monitor_mode_id

    def set_physical_state(self, state: SimulatedPhysicalState):
        """设置初始物理状态"""
        self._physical_state = state

    def on_step_complete(self, callback: Callable[[StepProgress], None]):
        """注册步骤完成回调"""
        self._on_step_complete = callback

    def on_escalation(self, callback: Callable[[EscalationReport], None]):
        """注册 escalation 回调"""
        self._on_escalation = callback

    def handle_action_sequence(
        self,
        goal_id: str,
        goal: Any,
        send_feedback: Callable[[Any], None],
        set_result: Callable[[Any], None],
    ):
        """处理 ActionSequence"""

        # 1. 契约验证
        if isinstance(goal, dict):
            try:
                action_seq = ActionSequence.model_validate(goal)
            except Exception as e:
                self._send_failure(send_feedback, set_result, goal_id, "INVALID_GOAL", str(e))
                return
        elif isinstance(goal, ActionSequence):
            action_seq = goal
        else:
            self._send_failure(send_feedback, set_result, goal_id, "INVALID_GOAL_TYPE", type(goal).__name__)
            return

        # 2. 语义验证
        validation_errors = self._validate_action_sequence(action_seq)
        if validation_errors:
            self._send_failure(send_feedback, set_result, goal_id, "SEMANTIC_VALIDATION_FAILED", str(validation_errors))
            return

        # 3. 初始化执行轨迹
        self._current_trace = ExecutionTrace(
            task_id=action_seq.task_id,
            goal_id=goal_id,
            start_time=time.time(),
        )

        # 4. 逐步执行
        self._execute_primitives(action_seq, send_feedback, set_result)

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

            elif prim.primitive == PrimitiveType.OPEN_GRIPPER:
                if "width" not in prim.params:
                    errors.append(f"Step {i}: OPEN_GRIPPER requires 'width' param")

        return errors

    def _execute_primitives(
        self,
        seq: ActionSequence,
        send_feedback: Callable,
        set_result: Callable,
    ):
        """逐步执行 primitives"""

        total_steps = len(seq.primitives)

        for step_idx, primitive in enumerate(seq.primitives):
            # 检查 step override
            if self._current_scenario and self._current_scenario.step_monitor_overrides:
                override = self._current_scenario.step_monitor_overrides.get(step_idx)
                if override is not None:
                    self._active_monitor_mode = override

            step_scenario = self._get_step_scenario(step_idx)
            state_before = self._physical_state.to_snapshot()
            start_time = time.time()

            # 发送进度
            progress = (step_idx + 0.5) / total_steps
            send_feedback(ControllerFeedback(
                task_id=seq.task_id,
                status=FeedbackStatus.RUNNING,
                progress=progress,
            ).model_dump())

            # 执行
            step_status, events = self._execute_single_primitive(primitive, step_scenario)

            state_after = self._physical_state.to_snapshot()
            end_time = time.time()

            # 记录
            record = PrimitiveExecutionRecord(
                step_idx=step_idx,
                primitive=primitive.primitive,
                params=primitive.params,
                start_time=start_time,
                end_time=end_time,
                status=step_status,
                events_emitted=events,
                state_before=state_before,
                state_after=state_after,
            )
            self._current_trace.primitive_records.append(record)

            # 上报 StepProgress
            step_progress = StepProgress(
                task_id=hash(seq.task_id) % 10000,
                step_idx=step_idx,
                status=step_status,
                result_summary=f"{primitive.primitive.value}: {step_status.value}",
            )
            if self._on_step_complete:
                self._on_step_complete(step_progress)

            # 失败处理
            if step_status != StepStatus.SUCCESS:
                self._handle_step_failure(seq, step_idx, step_scenario, send_feedback, set_result)
                return

        # 全部成功
        self._current_trace.end_time = time.time()
        self._current_trace.final_status = FeedbackStatus.SUCCEEDED
        self._execution_history.append(self._current_trace)

        send_feedback(ControllerFeedback(
            task_id=seq.task_id,
            status=FeedbackStatus.SUCCEEDED,
            progress=1.0,
        ).model_dump())
        set_result(ControllerFeedback(
            task_id=seq.task_id,
            status=FeedbackStatus.SUCCEEDED,
            progress=1.0,
        ).model_dump())

    def _execute_single_primitive(
        self,
        primitive: ActionPrimitive,
        scenario: Optional[StepScenario],
    ) -> tuple[StepStatus, List[str]]:
        """执行单个 primitive"""

        events = []

        if scenario and scenario.scenario != ScenarioType.SUCCESS:
            return self._handle_scenario_failure(primitive, scenario, events)

        # 更新物理状态
        if primitive.primitive == PrimitiveType.MOVE_TO:
            self._physical_state.robot_x = primitive.params.get("x", 0)
            self._physical_state.robot_y = primitive.params.get("y", 0)
            self._physical_state.robot_z = primitive.params.get("z", 0)

        elif primitive.primitive == PrimitiveType.OPEN_GRIPPER:
            self._physical_state.gripper_width = primitive.params.get("width", 0.08)
            self._physical_state.gripper_holding = False
            self._physical_state.grasped_object = None

        elif primitive.primitive == PrimitiveType.CLOSE_GRIPPER:
            self._physical_state.gripper_width = 0.0
            self._physical_state.gripper_holding = True
            self._physical_state.grasped_object = "object_grabbed"

        return StepStatus.SUCCESS, events

    def _handle_scenario_failure(
        self,
        primitive: ActionPrimitive,
        scenario: StepScenario,
        events: List[str],
    ) -> tuple[StepStatus, List[str]]:
        """处理场景失败"""

        now = time.time()
        header = RosHeader(stamp=now)

        if scenario.scenario == ScenarioType.SLIP_DETECTED:
            msg = SlipDetectMsg(header=header, slip_detected=True, slip_value=scenario.slip_value)
            self._topic_bus.publish(TopicName.GRIPPER_SLIP_DETECT.value, msg.model_dump())
            self._current_trace.add_event("slip", TopicName.GRIPPER_SLIP_DETECT.value, msg.model_dump())
            events.append(TopicName.GRIPPER_SLIP_DETECT.value)
            return StepStatus.FAILED, events

        elif scenario.scenario == ScenarioType.COLLISION_DETECTED:
            msg = CollisionMsg(header=header, detected=True, distance=scenario.collision_distance)
            self._topic_bus.publish(TopicName.SAFETY_COLLISION.value, msg.model_dump())
            events.append(TopicName.SAFETY_COLLISION.value)
            return StepStatus.FAILED, events

        elif scenario.scenario == ScenarioType.OBJECT_LOST:
            msg = ConfidenceMsg(header=header, object_id="target", confidence=scenario.confidence_value)
            self._topic_bus.publish(TopicName.PERCEPTION_CONFIDENCE.value, msg.model_dump())
            events.append(TopicName.PERCEPTION_CONFIDENCE.value)
            return StepStatus.FAILED, events

        return StepStatus.FAILED, events

    def _handle_step_failure(
        self,
        seq: ActionSequence,
        step_idx: int,
        scenario: Optional[StepScenario],
        send_feedback: Callable,
        set_result: Callable,
    ):
        """处理步骤失败"""

        escalation = EscalationReport(
            task_id=hash(seq.task_id) % 10000,
            step_idx=step_idx,
            monitor_mode_id=self._active_monitor_mode,
            summary=f"Step {step_idx} ({seq.primitives[step_idx].primitive.value}) failed",
            failure_type=scenario.scenario.value if scenario else "UNKNOWN",
            event_sequence=self._current_trace.events_timeline[-5:] if self._current_trace else [],
            suggested_action="REPLAN",
        )

        if self._on_escalation:
            self._on_escalation(escalation)

        self._current_trace.end_time = time.time()
        self._current_trace.final_status = FeedbackStatus.FAILED
        self._execution_history.append(self._current_trace)

        send_feedback(ControllerFeedback(
            task_id=seq.task_id,
            status=FeedbackStatus.FAILED,
            progress=step_idx / len(seq.primitives),
            error_code=scenario.scenario.value if scenario else "EXECUTION_FAILED",
        ).model_dump())
        set_result(ControllerFeedback(
            task_id=seq.task_id,
            status=FeedbackStatus.FAILED,
            error_code=scenario.scenario.value if scenario else "EXECUTION_FAILED",
        ).model_dump())

    def _get_step_scenario(self, step_idx: int) -> Optional[StepScenario]:
        if not self._current_scenario:
            return None
        return self._current_scenario.step_scenarios.get(step_idx)

    def _send_failure(self, send_feedback, set_result, goal_id, error_code, message):
        feedback = ControllerFeedback(
            task_id=goal_id,
            status=FeedbackStatus.FAILED,
            error_code=error_code,
            message=message,
        )
        send_feedback(feedback.model_dump())
        set_result(feedback.model_dump())

    def get_physical_state(self) -> SimulatedPhysicalState:
        return self._physical_state

    def get_execution_history(self) -> List[ExecutionTrace]:
        return self._execution_history

    def get_last_trace(self) -> Optional[ExecutionTrace]:
        return self._execution_history[-1] if self._execution_history else None

    def get_contract_violations(self) -> List:
        return self._validator.violations
```

### 4.5 YAML 场景配置

```yaml
# tests/fixtures/scenarios/fetch_object_success.yaml

name: fetch_object_success
description: 成功取物场景

# 输入
instruction:
  type: text
  content: "拿那个蓝色盒子给我"
  session_id: "test_fetch_001"

# 初始物理状态
initial_physical_state:
  robot_x: 0.0
  robot_y: 0.0
  robot_z: 0.0
  gripper_width: 0.08
  gripper_holding: false
  grasped_object: null

# 执行场景
execution:
  monitor_mode_id: 1
  default_step_delay_s: 0.01
  step_scenarios: {}  # 全部成功

# 期望结果
expected:
  final_status: SUCCEEDED
  final_physical_state:
    gripper_holding: true
    grasped_object: "object_grabbed"
  primitives_executed: 3
  contract_violations: 0
```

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

```yaml
# tests/fixtures/scenarios/emergency_stop.yaml

name: emergency_stop
description: 执行过程中紧急停止

instruction:
  type: text
  content: "拿那个蓝色盒子给我"
  session_id: "test_stop_001"

# 执行到一半时注入中断
interrupt:
  at_step: 1
  instruction:
    type: text
    content: "停"

expected:
  final_status: PAUSED
  interrupt_flag: true
  interrupt_signal: HARD_STOP
```

### 4.6 场景运行器

```python
# tests/e2e/test_scenario_runner.py

import pytest
import yaml
from pathlib import Path
from typing import Dict, Any

from brain.flows.main_flow import create_main_flow
from brain.schemas.instruction import Instruction
from brain.schemas.state import BrainState, BrainStatus
from brain.schemas.actions import FeedbackStatus
from brain.interfaces.ros2_sim.clock import SimClock
from brain.interfaces.ros2_sim.scheduler import SimScheduler
from brain.interfaces.ros2_sim.validated_bus import ValidatedTopicBus, ValidatedActionBus
from brain.contracts.registry import ContractValidator
from brain.contracts.topics import ActionName

from tests.mocks.semantic_controller import (
    SemanticController, ExecutionScenario, StepScenario,
    ScenarioType, SimulatedPhysicalState
)


class ScenarioRunner:
    """YAML 场景运行器"""

    def __init__(self, scenario_path: Path):
        with open(scenario_path, 'r', encoding='utf-8') as f:
            self.config = yaml.safe_load(f)

        self.clock = SimClock()
        self.scheduler = SimScheduler(self.clock)
        self.validator = ContractValidator(strict=False)
        self.topic_bus = ValidatedTopicBus(self.scheduler, self.validator)
        self.action_bus = ValidatedActionBus(self.scheduler, topic_bus=self.topic_bus, validator=self.validator)

        self.controller = SemanticController(
            scheduler=self.scheduler,
            topic_bus=self.topic_bus,
            contract_validator=self.validator,
        )

        self.action_bus.register_server(
            ActionName.EXECUTE_ACTION_SEQUENCE.value,
            self.controller.handle_action_sequence,
        )

        self._setup_scenario()

    def _setup_scenario(self):
        """配置执行场景"""
        exec_config = self.config.get("execution", {})

        step_scenarios = {}
        for step_idx, step_cfg in exec_config.get("step_scenarios", {}).items():
            step_scenarios[int(step_idx)] = StepScenario(
                step_idx=int(step_idx),
                scenario=ScenarioType(step_cfg["scenario"]),
                slip_value=step_cfg.get("slip_value", 0.0),
                collision_distance=step_cfg.get("collision_distance", 1.0),
                confidence_value=step_cfg.get("confidence_value", 1.0),
            )

        scenario = ExecutionScenario(
            name=self.config["name"],
            default_step_delay_s=exec_config.get("default_step_delay_s", 0.01),
            monitor_mode_id=exec_config.get("monitor_mode_id", 1),
            step_monitor_overrides=exec_config.get("step_monitor_overrides"),
            step_scenarios=step_scenarios,
        )
        self.controller.set_scenario(scenario)

        # 设置初始物理状态
        phys_cfg = self.config.get("initial_physical_state", {})
        self.controller.set_physical_state(SimulatedPhysicalState(
            robot_x=phys_cfg.get("robot_x", 0.0),
            robot_y=phys_cfg.get("robot_y", 0.0),
            robot_z=phys_cfg.get("robot_z", 0.0),
            gripper_width=phys_cfg.get("gripper_width", 0.08),
            gripper_holding=phys_cfg.get("gripper_holding", False),
            grasped_object=phys_cfg.get("grasped_object"),
        ))

    def build_shared(self) -> Dict[str, Any]:
        """构建 shared 字典"""
        inst_cfg = self.config["instruction"]

        from brain.interfaces.controller_ports import Ros2SimControllerPort
        controller_port = Ros2SimControllerPort(self.action_bus)

        shared = {
            "Global_State": {
                "brain_state": BrainState(status=BrainStatus.IDLE)
            },
            "Session_Context": {},
            "Physical_Snapshot": self.controller.get_physical_state().to_snapshot(),
            "current_instruction": Instruction(
                type=inst_cfg["type"],
                content=inst_cfg["content"],
                timestamp=self.clock.now(),
                session_id=inst_cfg["session_id"],
            ),
            "ports": {
                "controller": controller_port,
                "topic_bus": self.topic_bus,
            },
            "audit_log": [],
        }
        return shared

    def run(self) -> Dict[str, Any]:
        """运行场景"""
        shared = self.build_shared()

        flow = create_main_flow()
        flow.run(shared)

        self.scheduler.run_until_idle()

        return {
            "shared": shared,
            "trace": self.controller.get_last_trace(),
            "physical_state": self.controller.get_physical_state(),
            "contract_violations": self.validator.violations,
        }

    def verify(self, result: Dict[str, Any]) -> Dict[str, bool]:
        """验证结果是否符合期望"""
        expected = self.config.get("expected", {})
        checks = {}

        trace = result["trace"]
        if trace and "final_status" in expected:
            checks["final_status"] = trace.final_status.value == expected["final_status"]

        if "primitives_executed" in expected and trace:
            checks["primitives_executed"] = len(trace.primitive_records) == expected["primitives_executed"]

        if "contract_violations" in expected:
            checks["contract_violations"] = len(result["contract_violations"]) == expected["contract_violations"]

        if "failure_step" in expected and trace:
            failed_steps = [r for r in trace.primitive_records if r.status.value != "success"]
            if failed_steps:
                checks["failure_step"] = failed_steps[0].step_idx == expected["failure_step"]

        phys = result["physical_state"]
        if "final_physical_state" in expected:
            exp_phys = expected["final_physical_state"]
            if "gripper_holding" in exp_phys:
                checks["gripper_holding"] = phys.gripper_holding == exp_phys["gripper_holding"]
            if "grasped_object" in exp_phys:
                checks["grasped_object"] = phys.grasped_object == exp_phys["grasped_object"]

        return checks


# ============ 测试用例 ============

SCENARIO_DIR = Path(__file__).parent.parent / "fixtures" / "scenarios"


@pytest.mark.parametrize("scenario_name", [
    "fetch_object_success",
    "fetch_object_slip_replan",
])
def test_scenario(scenario_name):
    """参数化场景测试"""
    scenario_path = SCENARIO_DIR / f"{scenario_name}.yaml"
    if not scenario_path.exists():
        pytest.skip(f"Scenario file not found: {scenario_path}")

    runner = ScenarioRunner(scenario_path)
    result = runner.run()
    checks = runner.verify(result)

    for check_name, passed in checks.items():
        assert passed, f"Check failed: {check_name}"


def test_contract_violations_detected():
    """测试契约违反能被检测"""
    clock = SimClock()
    scheduler = SimScheduler(clock)
    validator = ContractValidator(strict=False)
    topic_bus = ValidatedTopicBus(scheduler, validator)

    # 发布不符合契约的消息
    topic_bus.publish("/controller/feedback", {"invalid": "message"})

    assert len(validator.violations) > 0


def test_semantic_validation_rejects_invalid_sequence():
    """测试语义验证拒绝无效序列"""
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

    # 发送无效序列（CLOSE_GRIPPER 在第一位）
    from brain.schemas.actions import ActionSequence, ActionPrimitive, PrimitiveType
    invalid_seq = ActionSequence(
        task_id="invalid_001",
        primitives=[
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={}),
        ]
    )

    results = []
    action_bus.subscribe_result(
        ActionName.EXECUTE_ACTION_SEQUENCE.value,
        lambda r: results.append(r)
    )

    action_bus.send_goal(ActionName.EXECUTE_ACTION_SEQUENCE.value, invalid_seq.model_dump())
    scheduler.run_until_idle()

    assert len(results) == 1
    assert results[0]["status"] == "FAILED"
    assert "SEMANTIC_VALIDATION_FAILED" in results[0].get("error_code", "")
```

---

## 第五部分：实施路线图

### Phase 1: 契约层建设（P0）

1. 创建 `brain/contracts/` 目录结构
2. 实现 `TopicName`, `ActionName` 枚举
3. 实现消息类型定义
4. 实现 `ContractValidator`
5. 实现 `ValidatedTopicBus`, `ValidatedActionBus`

### Phase 2: 配置外部化（P0）

1. 创建 `brain/config/loader.py`
2. 将 prompt 迁移到 YAML
3. 将实体词表迁移到 YAML
4. 将意图映射迁移到 YAML
5. 将 monitor_config 迁移到 YAML

### Phase 3: LLM 调用优化（P0）

1. 实现 `StructuredOutputParser`
2. 重构 `IntentRefinerNode` 使用 YAML 输出
3. 实现 Ask-Verify-Retry 循环
4. 添加推理注释解析

### Phase 4: 测试架构建设（P1）

1. 创建测试目录结构
2. 实现 `SemanticController`
3. 实现 `conftest.py` fixtures
4. 编写 YAML 场景文件
5. 实现 `ScenarioRunner`

### Phase 5: 数据流规范化（P1）

1. 定义 `SharedState` Pydantic 模型
2. 实现 `PortRegistry`
3. 重构 Node 使用类型安全的 shared 访问
4. 集成 `ExecutionMemory`

### Phase 6: 下层模拟完善（P2）

1. 完善 `SemanticController` primitive 验证
2. 添加时序模拟
3. 添加物理状态更新
4. 集成 monitor_mode 响应

---

## 附录：配置文件示例

### prompts/intent_refiner.yaml

```yaml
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
```

### entities/objects.yaml

```yaml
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

### monitor/monitor_modes.yaml

```yaml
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
