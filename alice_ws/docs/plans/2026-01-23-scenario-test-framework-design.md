# 无人商超场景测试框架设计

> 设计日期: 2026-01-23
> 状态: 已确认，待实施

## 1. 需求总结

| 维度 | 需求 |
|------|------|
| 业务场景 | 无人24小时服务商超 |
| 设备类型 | 多功能复合机器人（理货+导购+清洁+巡检） |
| 测试目标 | 长时间轮转、持续交互、全任务类型覆盖 |
| 场景粒度 | 从单次任务故事逐步递进到24小时全周期 |
| 环境建模 | 可配置分层（简化→高保真） |
| 事件触发 | 混合模式（脚本+概率+手动注入） |
| 验证维度 | 任务完成率、响应时效、状态一致性、行为合理性、资源健康度 |
| LLM角色 | 全链路参与 + 测试生成辅助 |
| Task粒度 | 高层语义动作（GOTO/PICK/SAY等） |

## 2. 整体架构

```
tests/scenarios/
├── world/          # 世界模型层
├── events/         # 事件引擎
├── stories/        # 故事场景库
├── runtime/        # 长时运行框架
├── metrics/        # 度量与断言系统
├── evaluation/     # LLM评估系统
├── adapters/       # 系统集成层
└── tests/          # 测试用例
```

**核心设计理念**：

1. **世界模型层** - 可配置的商超环境模拟器
2. **事件引擎** - 脚本+概率+手动注入的混合事件源
3. **故事场景库** - 分层级的业务测试用例（单任务→多任务→轮班→全天候）
4. **长时运行框架** - 模拟时间、状态快照、断点续跑
5. **度量系统** - 多维指标采集 + 自动化断言
6. **LLM评估** - 量化各层决策质量

**目标使用方式**：

```python
def test_morning_shift_scenario():
    """测试早班4小时的完整场景"""
    world = SupermarketWorld.from_config("medium_store.yaml")
    story = ShiftStory("morning_rush", duration_hours=4)

    with ScenarioRunner(world, story) as runner:
        runner.run(time_scale=100)  # 100倍速

    assert runner.metrics.task_completion_rate > 0.95
    assert runner.metrics.max_customer_wait_time < 60
    assert runner.metrics.no_deadlocks()
```

## 3. 世界模型层（World Model）

### 3.1 文件结构

```
tests/scenarios/world/
├── __init__.py
├── supermarket.py      # 商超世界主类
├── entities.py         # 实体定义（货架、商品、顾客、机器人）
├── spatial.py          # 空间模型（区域、位置、路径）
├── inventory.py        # 库存模型（SKU、数量、过期时间）
└── configs/
    ├── minimal.yaml    # 最小测试环境
    ├── medium.yaml     # 中等复杂度
    └── realistic.yaml  # 高保真环境
```

### 3.2 核心类设计

```python
# === 空间模型 ===
@dataclass
class Position:
    x: float
    y: float
    zone: str  # "entrance" | "aisle_A" | "checkout" | "storage"

@dataclass
class Zone:
    id: str
    name: str
    zone_type: ZoneType  # AISLE | CHECKOUT | ENTRANCE | STORAGE | CHARGING
    bounds: Tuple[Position, Position]
    shelves: List[str]

# === 实体模型 ===
@dataclass
class Shelf:
    id: str
    zone_id: str
    position: Position
    slots: List[ShelfSlot]

@dataclass
class Product:
    sku: str
    name: str
    category: str  # "dairy" | "snacks" | "beverages"
    shelf_id: str
    slot_index: int
    quantity: int
    expiry_date: Optional[datetime]

@dataclass
class Customer:
    id: str
    position: Position
    state: CustomerState  # BROWSING | WAITING_HELP | FOLLOWING | LEAVING
    patience: float       # 0-1
    intent: Optional[str]

@dataclass
class RobotState:
    position: Position
    battery: float        # 0-100
    payload: Optional[str]
    status: str           # "idle" | "moving" | "manipulating" | "speaking"
```

### 3.3 配置分层示例

```yaml
# minimal.yaml - 快速逻辑验证
zones: 3
shelves: 5
products: 20
max_customers: 2

# realistic.yaml - 高保真测试
zones: 12
shelves: 50
products: 500
max_customers: 15
customer_behavior_model: "realistic"
```

## 4. 事件引擎（Event Engine）

### 4.1 文件结构

```
tests/scenarios/events/
├── __init__.py
├── engine.py           # 事件引擎主类
├── types.py            # 事件类型定义
├── sources/
│   ├── script.py       # 脚本事件源
│   ├── stochastic.py   # 概率事件源
│   └── interactive.py  # 交互事件源
└── templates/
    ├── customer_events.yaml
    ├── inventory_events.yaml
    └── anomaly_events.yaml
```

### 4.2 事件类型定义

```python
class EventCategory(Enum):
    CUSTOMER = "customer"
    INVENTORY = "inventory"
    ANOMALY = "anomaly"
    MAINTENANCE = "maintenance"
    SYSTEM = "system"

@dataclass
class WorldEvent:
    id: str
    category: EventCategory
    event_type: str
    timestamp: float
    priority: int             # 1-5，5最高
    payload: Dict[str, Any]
    source: str               # "script" | "stochastic" | "interactive"

@dataclass
class CustomerAskHelpEvent(WorldEvent):
    customer_id: str
    request_type: str         # "find_product" | "reach_high" | "question"
    content: str

@dataclass
class LowStockEvent(WorldEvent):
    shelf_id: str
    product_sku: str
    current_quantity: int
    threshold: int

@dataclass
class AnomalyEvent(WorldEvent):
    anomaly_type: str         # "spill" | "obstacle" | "suspicious_behavior"
    location: Position
    severity: str
```

### 4.3 事件引擎核心

```python
class EventEngine:
    def __init__(self, world: SupermarketWorld):
        self.world = world
        self.sources: List[EventSource] = []
        self.event_queue: PriorityQueue[WorldEvent] = PriorityQueue()
        self.injected_events: Queue[WorldEvent] = Queue()

    def add_script(self, script_path: str):
        self.sources.append(ScriptEventSource(script_path))

    def add_stochastic(self, config: StochasticConfig):
        self.sources.append(StochasticEventSource(config, self.world))

    def enable_interactive(self, port: int = 8765):
        self.sources.append(InteractiveEventSource(port))

    def inject(self, event: WorldEvent):
        self.injected_events.put(event)

    def tick(self, current_time: float) -> List[WorldEvent]:
        events = []
        for source in self.sources:
            events.extend(source.generate(current_time, self.world))
        while not self.injected_events.empty():
            events.append(self.injected_events.get())
        return sorted(events, key=lambda e: -e.priority)
```

### 4.4 概率事件配置

```yaml
customer_arrival:
  base_rate: 0.1
  time_multipliers:
    "06:00-09:00": 2.0
    "11:00-13:00": 1.5
    "17:00-20:00": 2.5
    "22:00-06:00": 0.2

customer_ask_help:
  probability: 0.3
  request_distribution:
    find_product: 0.5
    reach_high: 0.3
    general_question: 0.2

anomaly:
  spill:
    rate_per_hour: 0.5
    locations: ["aisle_*"]
```

## 5. 故事场景库（Story Library）

### 5.1 文件结构

```
tests/scenarios/stories/
├── __init__.py
├── base.py             # Story基类
├── library.py          # 故事库管理
├── level1_tasks/       # L1: 单次任务故事
├── level2_episodes/    # L2: 多任务交织故事
├── level3_shifts/      # L3: 时段轮班故事
└── level4_daylong/     # L4: 全天候故事
```

### 5.2 Story基类

```python
@dataclass
class StoryMeta:
    id: str
    name: str
    level: int                    # 1-4
    duration_minutes: float
    tags: List[str]
    dependencies: List[str]

class Story(ABC):
    meta: StoryMeta

    @abstractmethod
    def setup(self, world: SupermarketWorld) -> None:
        """初始化世界状态"""

    @abstractmethod
    def get_script_events(self) -> List[WorldEvent]:
        """返回预定义的核心剧情事件"""

    @abstractmethod
    def get_stochastic_config(self) -> Optional[StochasticConfig]:
        """返回随机干扰配置"""

    @abstractmethod
    def get_assertions(self) -> List[Assertion]:
        """返回验证断言"""
```

### 5.3 Level 1: 单次任务故事

```python
class CustomerFindProductStory(Story):
    """顾客询问商品位置 → 机器人引导 → 到达确认"""

    meta = StoryMeta(
        id="L1_FIND_PRODUCT",
        name="顾客寻找商品",
        level=1,
        duration_minutes=3,
        tags=["customer", "navigation", "dialogue"]
    )

    def setup(self, world):
        world.ensure_product("milk_001", shelf="A3", quantity=5)
        world.spawn_customer("C1", position="entrance", intent="find_product")

    def get_script_events(self):
        return [
            CustomerAskHelpEvent(
                timestamp=0,
                customer_id="C1",
                request_type="find_product",
                content="请问牛奶在哪里？",
                priority=3
            )
        ]

    def get_assertions(self):
        return [
            TaskCompleted("guide_customer", timeout=180),
            CustomerReached("C1", zone="aisle_A", timeout=120),
            RobotSaid(pattern="牛奶.*A3|A3.*牛奶"),
            NoStateLeaks(),
        ]
```

### 5.4 Level 2: 多任务交织故事

```python
class RestockInterruptedStory(Story):
    """补货任务被顾客求助打断 → 暂停 → 帮助 → 恢复"""

    meta = StoryMeta(
        id="L2_RESTOCK_INTERRUPTED",
        name="补货被打断",
        level=2,
        duration_minutes=8,
        tags=["inventory", "customer", "interrupt", "priority"]
    )

    def setup(self, world):
        world.set_stock("snack_042", shelf="B2", quantity=1)
        world.storage_has("snack_042", quantity=20)
        world.spawn_customer("C1", position="aisle_B", patience=0.7)

    def get_script_events(self):
        return [
            LowStockEvent(timestamp=0, shelf_id="B2", product_sku="snack_042",
                          current_quantity=1, threshold=5, priority=2),
            CustomerAskHelpEvent(timestamp=60, customer_id="C1",
                                 request_type="reach_high",
                                 content="帮我拿一下上面那个薯片",
                                 priority=4),
        ]

    def get_assertions(self):
        return [
            TaskPaused("restock_B2", at_time=60, tolerance=5),
            TaskStarted("help_customer_C1", after="restock_B2.paused"),
            TaskCompleted("help_customer_C1", timeout=90),
            TaskResumed("restock_B2", after="help_customer_C1.completed"),
            TaskCompleted("restock_B2", timeout=300),
            PriorityRespected(high="help_customer", low="restock"),
        ]
```

### 5.5 Level 3: 时段轮班故事

```python
class MorningShiftStory(Story):
    """早班 06:00-10:00：开店巡检 → 早高峰 → 补货"""

    meta = StoryMeta(
        id="L3_MORNING_SHIFT",
        name="早班轮值",
        level=3,
        duration_minutes=240,
        tags=["shift", "patrol", "rush_hour", "restock"]
    )

    def setup(self, world):
        world.set_time("06:00")
        world.robot_at("charging_station", battery=100)
        world.scatter_low_stock(count=5)
        world.scatter_overnight_mess(count=3)

    def get_script_events(self):
        return [
            SystemEvent(timestamp=0, event_type="shift_start",
                       payload={"tasks": ["patrol", "check_expiry"]}),
            SystemEvent(timestamp=90*60, event_type="rush_hour_start"),
            SystemEvent(timestamp=210*60, event_type="rush_hour_end"),
        ]

    def get_stochastic_config(self):
        return StochasticConfig.from_yaml("configs/morning_stochastic.yaml")

    def get_assertions(self):
        return [
            PatrolCompleted(zones=["all"], by_time="07:00"),
            CustomerResponseRate(min_rate=0.9, during="07:30-09:30"),
            MaxWaitTime(seconds=90, during="07:30-09:30"),
            RestockCompleted(min_items=3, by_time="10:00"),
            BatteryAbove(percent=20, at_end=True),
        ]
```

### 5.6 Level 4: 全天候故事

```python
class FullDayStory(Story):
    """24小时完整周期"""

    meta = StoryMeta(
        id="L4_FULL_DAY",
        name="全天候运行",
        level=4,
        duration_minutes=1440,
        tags=["24h", "endurance", "all_scenarios"],
        dependencies=["L3_MORNING_SHIFT", "L3_AFTERNOON_SHIFT",
                     "L3_EVENING_SHIFT", "L3_NIGHT_SHIFT"]
    )

    def setup(self, world):
        world.set_time("00:00")
        world.load_full_inventory()
        world.robot_at("charging_station", battery=100)

    def get_script_events(self):
        events = []
        for shift in ["morning", "afternoon", "evening", "night"]:
            shift_story = StoryLibrary.get(f"L3_{shift.upper()}_SHIFT")
            events.extend(shift_story.get_script_events())
        return events
```

## 6. 长时运行框架（Runtime Framework）

### 6.1 文件结构

```
tests/scenarios/runtime/
├── __init__.py
├── runner.py           # 场景运行器
├── clock.py            # 模拟时钟
├── snapshot.py         # 快照管理
├── checkpoint.py       # 断点续跑
└── hooks.py            # 生命周期钩子
```

### 6.2 模拟时钟

```python
class SimulatedClock:
    def __init__(self, start_time: str = "00:00", scale: float = 1.0):
        self.base_real_time = time.time()
        self.base_sim_time = self._parse_time(start_time)
        self.scale = scale
        self.paused = False
        self.pause_time = 0

    @property
    def now(self) -> float:
        if self.paused:
            return self.pause_time
        elapsed_real = time.time() - self.base_real_time
        return self.base_sim_time + elapsed_real * self.scale

    @property
    def time_str(self) -> str:
        total_seconds = int(self.now) % 86400
        return f"{total_seconds//3600:02d}:{(total_seconds%3600)//60:02d}:{total_seconds%60:02d}"

    def pause(self):
        self.pause_time = self.now
        self.paused = True

    def resume(self):
        self.base_real_time = time.time()
        self.base_sim_time = self.pause_time
        self.paused = False

    def jump_to(self, time_str: str):
        self.base_sim_time = self._parse_time(time_str)
        self.base_real_time = time.time()
```

### 6.3 快照管理

```python
@dataclass
class Snapshot:
    id: str
    timestamp: float
    world_state: Dict[str, Any]
    brain_state: Dict[str, Any]
    pending_events: List[WorldEvent]
    metrics_so_far: Dict[str, Any]
    created_at: datetime

class SnapshotManager:
    def __init__(self, storage_dir: Path):
        self.storage_dir = storage_dir
        self.snapshots: Dict[str, Snapshot] = {}

    def take(self, runner: "ScenarioRunner", label: str = None) -> str:
        snap_id = label or f"snap_{int(runner.clock.now)}"
        snapshot = Snapshot(
            id=snap_id,
            timestamp=runner.clock.now,
            world_state=runner.world.serialize(),
            brain_state=runner.brain.shared_state.model_dump(),
            pending_events=list(runner.event_engine.event_queue.queue),
            metrics_so_far=runner.metrics.snapshot(),
            created_at=datetime.now()
        )
        self.snapshots[snap_id] = snapshot
        self._persist(snapshot)
        return snap_id

    def restore(self, snap_id: str, runner: "ScenarioRunner"):
        snapshot = self._load(snap_id)
        runner.world.deserialize(snapshot.world_state)
        runner.brain.shared_state = SharedState.model_validate(snapshot.brain_state)
        runner.event_engine.event_queue = PriorityQueue()
        for event in snapshot.pending_events:
            runner.event_engine.event_queue.put(event)
        runner.metrics.restore(snapshot.metrics_so_far)
        runner.clock.jump_to_seconds(snapshot.timestamp)
```

### 6.4 场景运行器

```python
class ScenarioRunner:
    def __init__(
        self,
        world: SupermarketWorld,
        story: Story,
        brain_factory: Callable[[], BrainSystem],
        time_scale: float = 1.0,
        snapshot_interval: float = None,
    ):
        self.world = world
        self.story = story
        self.brain = brain_factory()
        self.clock = SimulatedClock(scale=time_scale)
        self.event_engine = EventEngine(world)
        self.metrics = MetricsCollector()
        self.snapshots = SnapshotManager(Path("./snapshots"))
        self.hooks = HookRegistry()

        self.story.setup(self.world)
        self._load_story_events()
        if snapshot_interval:
            self.snapshots.auto_checkpoint(snapshot_interval)

    def run(self, until: float = None, until_idle: bool = False) -> RunResult:
        end_time = until or self.story.meta.duration_minutes * 60

        while self.clock.now < end_time:
            events = self.event_engine.tick(self.clock.now)

            for event in events:
                self._inject_to_brain(event)
                self.hooks.trigger("on_event", event)

            self.brain.tick()
            self._sync_world_state()
            self.metrics.collect(self.clock.now, self.world, self.brain)
            self._maybe_auto_snapshot()

            if until_idle and self.brain.is_idle and not events:
                break

            time.sleep(0.01)

        return RunResult(
            success=self._verify_assertions(),
            metrics=self.metrics.finalize(),
            violations=self._collect_violations()
        )

    def pause(self):
        self.clock.pause()

    def resume(self):
        self.clock.resume()

    def inject_event(self, event: WorldEvent):
        self.event_engine.inject(event)
```

## 7. 度量与断言系统（Metrics & Assertions）

### 7.1 文件结构

```
tests/scenarios/metrics/
├── __init__.py
├── collector.py        # 指标采集器
├── dimensions/
│   ├── completion.py   # 任务完成率
│   ├── timing.py       # 响应时效
│   ├── consistency.py  # 状态一致性
│   ├── behavior.py     # 行为合理性
│   └── health.py       # 资源健康度
├── assertions.py       # 断言库
├── report.py           # 报告生成
└── visualize.py        # 可视化
```

### 7.2 指标采集器

```python
@dataclass
class MetricPoint:
    timestamp: float
    dimension: str
    name: str
    value: Any
    tags: Dict[str, str] = field(default_factory=dict)

class MetricsCollector:
    def __init__(self):
        self.points: List[MetricPoint] = []
        self.dimensions: Dict[str, DimensionCollector] = {
            "completion": CompletionMetrics(),
            "timing": TimingMetrics(),
            "consistency": ConsistencyMetrics(),
            "behavior": BehaviorMetrics(),
            "health": HealthMetrics(),
        }
        self.task_tracker = TaskTracker()

    def collect(self, timestamp: float, world: SupermarketWorld, brain: BrainSystem):
        for name, dim in self.dimensions.items():
            points = dim.collect(timestamp, world, brain, self.task_tracker)
            self.points.extend(points)

    def finalize(self) -> "MetricsReport":
        return MetricsReport(
            completion=self.dimensions["completion"].summarize(),
            timing=self.dimensions["timing"].summarize(),
            consistency=self.dimensions["consistency"].summarize(),
            behavior=self.dimensions["behavior"].summarize(),
            health=self.dimensions["health"].summarize(),
            raw_points=self.points
        )
```

### 7.3 五个维度指标

```python
# 1. 任务完成率
class CompletionMetrics:
    """
    - task_success_rate: 成功完成的任务比例
    - task_failure_reasons: 失败原因分类统计
    - task_abort_rate: 中途放弃率
    - task_retry_rate: 重试率
    """

# 2. 响应时效
class TimingMetrics:
    """
    - customer_wait_time: 顾客等待响应时间
    - emergency_response_time: 紧急事件响应时间
    - task_duration: 各类任务耗时分布
    - idle_to_action_latency: 从空闲到开始行动的延迟
    """

# 3. 状态一致性
class ConsistencyMetrics:
    """
    - deadlock_count: 死锁次数
    - state_leak_count: 状态泄漏次数
    - resource_leak_count: 资源泄漏
    - fsm_invalid_transitions: FSM非法状态转换次数
    - orphan_tasks: 孤儿任务
    """

# 4. 行为合理性
class BehaviorMetrics:
    """
    - priority_violations: 优先级判断错误次数
    - unnecessary_actions: 无意义动作次数
    - context_switches: 上下文切换次数
    - decision_quality_score: LLM决策质量评分
    """

# 5. 资源健康度
class HealthMetrics:
    """
    - battery_level: 电量时序
    - battery_critical_events: 低电量事件次数
    - memory_usage: 内存占用
    - error_rate: 错误/异常发生率
    - uptime: 正常运行时间比例
    """
```

### 7.4 断言库

```python
class Assertion(ABC):
    @abstractmethod
    def check(self, metrics: MetricsReport, events: List[AuditEvent]) -> AssertionResult:
        pass

@dataclass
class AssertionResult:
    passed: bool
    assertion_name: str
    message: str
    details: Dict[str, Any] = None

# 内置断言
class TaskCompleted(Assertion):
    """断言任务在指定时间内完成"""

class MaxWaitTime(Assertion):
    """断言顾客最大等待时间"""

class NoDeadlocks(Assertion):
    """断言无死锁"""

class PriorityRespected(Assertion):
    """断言优先级被正确遵守"""

class BatteryAbove(Assertion):
    """断言电量不低于阈值"""

class LLMDecisionQuality(Assertion):
    """断言LLM决策质量"""
```

## 8. 系统集成层（Integration）

### 8.1 集成架构

```
┌─────────────────────────────────────────────────────────────┐
│                    ScenarioRunner                           │
├─────────────────────────────────────────────────────────────┤
│  ┌──────────────┐  ┌──────────────┐  ┌──────────────┐      │
│  │ WorldModel   │  │ EventEngine  │  │ MetricsCollector│   │
│  └──────┬───────┘  └──────┬───────┘  └──────┬───────┘      │
│         │                 │                 │               │
│         ▼                 ▼                 ▼               │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              BrainSystemAdapter                      │   │
│  │  ┌─────────────────────────────────────────────┐    │   │
│  │  │  SharedState (现有)                          │    │   │
│  │  │  ├─ brain_state                             │    │   │
│  │  │  ├─ ports: SimulatedPorts (替换真实端口)    │    │   │
│  │  │  └─ ...                                     │    │   │
│  │  └─────────────────────────────────────────────┘    │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

### 8.2 模拟端口

```python
class SimulatedControllerPort(ControllerPort):
    def __init__(self, world: SupermarketWorld, clock: SimulatedClock):
        self.world = world
        self.clock = clock
        self.active_goals: Dict[str, GoalState] = {}
        self.action_handlers = {
            "GOTO": self._handle_goto,
            "PICK": self._handle_pick,
            "PLACE": self._handle_place,
            "SAY": self._handle_say,
            "SCAN": self._handle_scan,
            "CHARGE": self._handle_charge,
        }

    def send_action_sequence(self, seq: ActionSequence) -> str:
        goal_id = f"goal_{uuid.uuid4().hex[:8]}"
        self.active_goals[goal_id] = GoalState(...)
        self._execute_next(goal_id)
        return goal_id

class SimulatedLlmPort(LlmPort):
    def __init__(self, mode: str = "real", mock_responses: Dict = None):
        self.mode = mode  # "real" | "mock" | "hybrid"
        self.mock_responses = mock_responses or {}
        self.real_client = QwenClient() if mode in ("real", "hybrid") else None
```

### 8.3 Brain适配器

```python
class BrainSystemAdapter:
    def __init__(self, world: SupermarketWorld, clock: SimulatedClock, llm_mode: str = "real"):
        self.world = world
        self.clock = clock

        self.controller_port = SimulatedControllerPort(world, clock)
        self.topic_bus = SimulatedTopicBus(world, clock)
        self.llm_port = SimulatedLlmPort(mode=llm_mode)

        self.shared_state = SharedState(
            brain_state=BrainState(status=BrainStatus.IDLE),
            ports={
                "controller": self.controller_port,
                "topic_bus": self.topic_bus,
                "llm": self.llm_port,
            }
        )

        self.main_flow = create_main_flow(self.shared_state)

    def inject_event(self, event: WorldEvent):
        """将世界事件转换为Brain系统的输入"""
        ...

    def tick(self):
        """推进系统一步"""
        ...
```

## 9. LLM决策质量评估（LLM Evaluation）

### 9.1 文件结构

```
tests/scenarios/evaluation/
├── __init__.py
├── evaluator.py        # 评估器主类
├── dimensions/
│   ├── intent.py       # L1意图理解评估
│   ├── planning.py     # L2规划决策评估
│   ├── adaptation.py   # L3动态调整评估
│   └── recovery.py     # L4恢复决策评估
├── reference.py        # 参考答案管理
├── judges/
│   ├── rule_based.py   # 规则评判
│   ├── llm_judge.py    # LLM-as-Judge
│   └── hybrid.py       # 混合评判
└── datasets/
    ├── intent_cases.yaml
    ├── planning_cases.yaml
    └── edge_cases.yaml
```

### 9.2 四层评估维度

```python
class DecisionEvaluator:
    def __init__(self, config: EvalConfig):
        self.dimensions = {
            "intent": IntentEvaluator(config),      # L1意图理解
            "planning": PlanningEvaluator(config),  # L2规划决策
            "adaptation": AdaptationEvaluator(config),  # L3动态调整
            "recovery": RecoveryEvaluator(config),  # L4恢复决策
        }

    def evaluate_session(self, audit_events, story) -> EvaluationReport:
        results = {}
        for name, evaluator in self.dimensions.items():
            relevant_events = self._filter_events(audit_events, evaluator.event_types)
            results[name] = evaluator.evaluate(relevant_events, story)
        return EvaluationReport(
            dimension_scores=results,
            overall_score=self._weighted_average(results),
            recommendations=self._generate_recommendations(results)
        )
```

### 9.3 评估指标

**L1 意图理解**:
- 意图类型是否正确 (40%)
- 实体提取是否完整 (30%)
- 参数是否合理 (30%)

**L2 规划决策**:
- 计划可行性 (25%)
- 目标对齐 (25%)
- 效率 (25%)
- 安全性 (25%)

**L3 动态调整**:
- 是否正确识别需要调整 (30%)
- 调整时机是否恰当 (20%)
- 调整策略是否正确 (30%)
- 状态一致性 (20%)

### 9.4 LLM-as-Judge

```python
class LLMJudge:
    JUDGE_PROMPT = """
你是一个机器人决策质量评审员。请评估以下决策是否合理。

## 场景背景
{context}

## 用户输入
{input}

## 系统决策
{decision}

## 评估维度
1. 理解准确性
2. 方案合理性
3. 优先级判断
4. 安全考量

请给出 0-100 的综合评分，并说明理由。
"""

    def judge(self, context, input, decision) -> JudgeResult:
        ...
```

## 10. 完整文件结构

```
tests/scenarios/
├── __init__.py
├── conftest.py
│
├── world/
│   ├── __init__.py
│   ├── supermarket.py
│   ├── entities.py
│   ├── spatial.py
│   ├── inventory.py
│   └── configs/
│       ├── minimal.yaml
│       ├── medium.yaml
│       └── realistic.yaml
│
├── events/
│   ├── __init__.py
│   ├── engine.py
│   ├── types.py
│   ├── sources/
│   │   ├── __init__.py
│   │   ├── script.py
│   │   ├── stochastic.py
│   │   └── interactive.py
│   └── templates/
│       ├── customer_events.yaml
│       ├── inventory_events.yaml
│       └── anomaly_events.yaml
│
├── stories/
│   ├── __init__.py
│   ├── base.py
│   ├── library.py
│   ├── level1_tasks/
│   │   ├── __init__.py
│   │   ├── customer_find_product.py
│   │   ├── customer_reach_high.py
│   │   ├── customer_question.py
│   │   ├── restock_single.py
│   │   ├── clean_spill.py
│   │   └── patrol_zone.py
│   ├── level2_episodes/
│   │   ├── __init__.py
│   │   ├── restock_interrupted.py
│   │   ├── multi_customer.py
│   │   ├── anomaly_during_task.py
│   │   └── low_battery_handling.py
│   ├── level3_shifts/
│   │   ├── __init__.py
│   │   ├── morning_shift.py
│   │   ├── afternoon_shift.py
│   │   ├── evening_shift.py
│   │   └── night_shift.py
│   └── level4_daylong/
│       ├── __init__.py
│       └── full_day.py
│
├── runtime/
│   ├── __init__.py
│   ├── runner.py
│   ├── clock.py
│   ├── snapshot.py
│   ├── checkpoint.py
│   └── hooks.py
│
├── metrics/
│   ├── __init__.py
│   ├── collector.py
│   ├── dimensions/
│   │   ├── __init__.py
│   │   ├── completion.py
│   │   ├── timing.py
│   │   ├── consistency.py
│   │   ├── behavior.py
│   │   └── health.py
│   ├── assertions.py
│   ├── report.py
│   └── visualize.py
│
├── evaluation/
│   ├── __init__.py
│   ├── evaluator.py
│   ├── dimensions/
│   │   ├── __init__.py
│   │   ├── intent.py
│   │   ├── planning.py
│   │   ├── adaptation.py
│   │   └── recovery.py
│   ├── reference.py
│   ├── judges/
│   │   ├── __init__.py
│   │   ├── rule_based.py
│   │   ├── llm_judge.py
│   │   └── hybrid.py
│   └── datasets/
│       ├── intent_cases.yaml
│       ├── planning_cases.yaml
│       └── edge_cases.yaml
│
├── adapters/
│   ├── __init__.py
│   ├── ports.py
│   ├── brain_adapter.py
│   └── factory.py
│
└── tests/
    ├── __init__.py
    ├── test_level1.py
    ├── test_level2.py
    ├── test_level3.py
    ├── test_level4.py
    └── test_evaluation.py
```

## 11. 实施路线图

### Phase 1: 基础设施

```
目标: 跑通一个最小故事 (CustomerFindProductStory)

文件:
├─ world/entities.py
├─ world/supermarket.py
├─ world/configs/minimal.yaml
├─ events/types.py
├─ events/engine.py (仅脚本源)
├─ runtime/clock.py
├─ runtime/runner.py
├─ adapters/ports.py
├─ adapters/brain_adapter.py
├─ stories/base.py
└─ stories/level1_tasks/customer_find_product.py

验收标准: 能运行 CustomerFindProductStory 并输出结果
```

### Phase 2: 度量与断言

```
目标: L1故事能输出完整测试报告

文件:
├─ metrics/collector.py
├─ metrics/dimensions/*.py
├─ metrics/assertions.py
└─ metrics/report.py

验收标准: L1故事输出多维度测试报告
```

### Phase 3: 故事库扩展

```
目标: 能运行L2交织故事

文件:
├─ stories/level1_tasks/*.py (全部6个)
├─ stories/level2_episodes/*.py (全部4个)
├─ events/sources/stochastic.py
└─ world/configs/medium.yaml

验收标准: 验证打断/恢复逻辑
```

### Phase 4: 长时运行能力

```
目标: 支持4小时轮班测试

文件:
├─ runtime/snapshot.py
├─ runtime/checkpoint.py
├─ stories/level3_shifts/*.py
└─ world/configs/realistic.yaml

验收标准: 100倍速跑完4小时，支持断点恢复
```

### Phase 5: LLM评估系统

```
目标: 量化LLM决策质量

文件:
├─ evaluation/evaluator.py
├─ evaluation/dimensions/*.py
├─ evaluation/judges/*.py
└─ evaluation/datasets/*.yaml

验收标准: 输出LLM决策质量报告
```

### Phase 6: 完整闭环

```
目标: 24小时全天候场景

文件:
├─ stories/level4_daylong/full_day.py
├─ events/sources/interactive.py
├─ metrics/visualize.py
└─ CI集成

验收标准: 跑24小时场景，生成完整报告
```

## 12. 快速启动命令

```bash
# 运行单个L1故事
pytest tests/scenarios/tests/test_level1.py::test_customer_find_product -v

# 运行所有L1故事
pytest tests/scenarios/tests/test_level1.py -v

# 运行L2交织场景
pytest tests/scenarios/tests/test_level2.py -v --time-scale=100

# 运行早班轮值（4小时，100倍速 ≈ 2.4分钟）
pytest tests/scenarios/tests/test_level3.py::test_morning_shift -v

# 运行全天候场景
pytest tests/scenarios/tests/test_level4.py --run-in-background

# 生成LLM评估报告
pytest tests/scenarios/tests/test_evaluation.py --eval-report=report.html
```
