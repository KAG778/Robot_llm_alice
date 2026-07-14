# L0 层系统架构文档

## 概述

L0 层是 Brain 系统的**语言理解与任务图构建层**，负责将用户的自然语言指令解析为 **Task 级别的有向无环图 (DAG)**，并注入世界模型上下文。

### 核心职责

- **输入**: 用户自然语言指令
- **输出**: Task DAG (任务有向无环图) + 实体对齐信息
- **不负责**: Skill 级别的分解 (由下游 L1 层处理)

### 层级定位

```
用户指令 ──▶ [L0: Task DAG] ──▶ [L1: Skill DAG] ──▶ [L2: Action序列] ──▶ 执行
              (本层)            (任务细化)         (动作规划)
```

---

## 已实现：L0 层核心功能

> **状态**: ✅ 已完成
> **版本**: v1.0

### 核心组件

| 组件 | 文件 | 功能 |
|------|------|------|
| TaskDAGParserNode | `brain/nodes/l0/task_dag_parser.py` | 单次 LLM 调用解析用户指令为 Task DAG |
| WorldContextInjectorNode | `brain/nodes/l0/world_context_injector.py` | 世界模型上下文注入（RAG + 感知） |
| TaskDAG | `brain/schemas/task_dag.py` | DAG 数据结构与操作方法 |
| VersionedTaskDAG | `brain/schemas/task_dag.py` | 版本化 DAG（支持快照与回滚） |

### 已实现功能清单

**1. Task DAG 解析**
- ✅ LLM 单次调用解析（任务识别 + 依赖分析）
- ✅ 8 种 TaskType 支持（DELIVERY, TRANSPORT, ARRANGE, INVENTORY, MAINTENANCE, GUIDE, PATROL, STANDBY）
- ✅ 主谓宾语义结构
- ✅ 无 LLM 时的回退解析

**2. 世界模型注入**
- ✅ 两分支并发执行（感知 + RAG）
- ✅ 置信度驱动的上下文选择（规则表 / LLM 复核）
- ✅ 实体对齐（raw_name → world_id）
- ✅ 多 RAG 库并发查询
- ✅ 多感知配置并发激活

**3. DAG 结构操作**
- ✅ 节点增删改（add_node, remove_node, update_node）
- ✅ 依赖管理（add_dependency, remove_dependency）
- ✅ 结构验证（validate_structure）
- ✅ 循环检测（_has_cycle）

**4. DAG 执行追踪**
- ✅ 6 种 TaskStatus 状态机（PENDING → READY → RUNNING → COMPLETED/FAILED → SKIPPED）
- ✅ 可执行任务获取（get_ready_tasks）
- ✅ 状态标记（mark_running, mark_completed, mark_failed）
- ✅ 失败传播机制（_propagate_skip）
- ✅ 进度统计（get_progress）

**5. Replan 支持**
- ✅ 上下游任务查询（get_upstream_tasks, get_downstream_tasks）
- ✅ 失败子图提取（get_failed_subgraph）
- ✅ 子图替换（replace_subgraph）
- ✅ 失败任务重置（reset_failed_tasks）
- ✅ 版本快照与回滚（create_snapshot, rollback_to）
- ✅ Replan 历史记录（record_replan, get_replan_summary）

**6. 可视化**
- ✅ ASCII 格式输出（to_ascii）
- ✅ Mermaid 图表生成（to_mermaid）
- ✅ 深拷贝（clone）

---

## 待实现：DAG 动态调整策略

> **状态**: 🚧 待实现
> **优先级**: 高
> **依赖**: TaskDAG 基础功能已完成

### 待实现功能总结

| 模块 | 功能 | 核心接口 | 优先级 |
|------|------|----------|--------|
| 失败恢复策略 | 自动重试、任务降级、智能跳过、LLM辅助恢复 | `FailureRecoveryStrategy` | P0 |
| 动态任务注入 | 前置条件检测、运行时发现、外部事件触发、监控反馈 | `DynamicTaskInjector` | P1 |
| 优先级调度 | 任务优先级、资源约束、时间约束、关键路径 | `TaskScheduler` | P1 |
| 多层级协调 | 向上传播、向下通知、跨层同步 | `ReplanCoordinator` | P2 |

当前 DAG 系统已具备基础的结构操作和 replan 支持，但缺少以下动态调整策略：

### 1. 失败恢复策略 (Failure Recovery)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         失败恢复策略设计                                       │
└─────────────────────────────────────────────────────────────────────────────┘

策略类型:
├── 自动重试 (Auto Retry)
│   ├── 最大重试次数
│   ├── 重试间隔 (指数退避)
│   └── 重试条件判断
│
├── 任务降级 (Degradation)
│   ├── 降级任务映射表
│   ├── 降级条件触发
│   └── 降级后状态同步
│
├── 智能跳过 (Smart Skip)
│   ├── 可跳过任务标记
│   ├── 跳过影响评估
│   └── 跳过后路径重算
│
└── LLM 辅助恢复 (LLM-Assisted)
    ├── 错误分析
    ├── 替代方案生成
    └── 方案验证

待实现接口:
```python
class FailureRecoveryStrategy:
    def should_retry(task: TaskNode, error: str) -> bool
    def get_retry_delay(task: TaskNode, attempt: int) -> float
    def get_degraded_task(task: TaskNode) -> Optional[TaskNode]
    def can_skip(task: TaskNode, dag: TaskDAG) -> bool
    def generate_recovery_plan(task: TaskNode, error: str, llm: LlmPort) -> TaskDAG
```

### 2. 动态任务注入 (Dynamic Task Injection)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         动态任务注入设计                                       │
└─────────────────────────────────────────────────────────────────────────────┘

注入场景:
├── 前置条件检测
│   └── 发现需要先完成某个前置任务
│
├── 运行时发现
│   └── 执行过程中发现需要额外步骤
│
├── 外部事件触发
│   └── 用户中断、环境变化等
│
└── 监控反馈
    └── Monitor 层检测到异常需要插入处理任务

待实现接口:
```python
class DynamicTaskInjector:
    def inject_before(dag: TaskDAG, target_id: str, new_task: TaskNode) -> bool
    def inject_after(dag: TaskDAG, target_id: str, new_task: TaskNode) -> bool
    def inject_parallel(dag: TaskDAG, target_id: str, new_task: TaskNode) -> bool
    def inject_from_feedback(dag: TaskDAG, feedback: MonitorFeedback) -> bool
```

### 3. 优先级调度策略 (Priority Scheduling)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         优先级调度策略设计                                     │
└─────────────────────────────────────────────────────────────────────────────┘

调度因素:
├── 任务优先级
│   ├── 用户指定优先级
│   ├── 任务类型默认优先级
│   └── 动态优先级调整
│
├── 资源约束
│   ├── 机器人数量
│   ├── 并行执行能力
│   └── 资源占用情况
│
├── 时间约束
│   ├── 截止时间
│   ├── 预估执行时间
│   └── 等待超时
│
└── 依赖关系
    ├── 关键路径识别
    ├── 并行度最大化
    └── 瓶颈任务优先

待实现接口:
```python
class TaskScheduler:
    def get_next_tasks(dag: TaskDAG, max_parallel: int) -> List[str]
    def update_priority(dag: TaskDAG, task_id: str, priority: int)
    def get_critical_path(dag: TaskDAG) -> List[str]
    def estimate_completion_time(dag: TaskDAG) -> float
```

### 4. 多层级 Replan 协调 (Multi-Level Replan Coordination)

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         多层级 Replan 协调设计                                 │
└─────────────────────────────────────────────────────────────────────────────┘

层级关系:
    L0 (Task DAG)
        │
        ├── Replan 触发条件
        │   ├── L1 多次失败上报
        │   ├── 用户指令变更
        │   └── 环境重大变化
        │
        ▼
    L1 (Skill DAG)
        │
        ├── Replan 触发条件
        │   ├── L2 执行失败
        │   ├── 技能不可用
        │   └── 参数不匹配
        │
        ▼
    L2 (Action Sequence)
        │
        └── Replan 触发条件
            ├── 动作执行失败
            ├── 传感器异常
            └── 安全约束违反

协调机制:
├── 向上传播 (Escalation)
│   └── 下层多次失败 → 上层 replan
│
├── 向下通知 (Notification)
│   └── 上层 replan → 下层重置
│
└── 跨层同步 (Synchronization)
    └── 状态一致性保证

待实现接口:
```python
class ReplanCoordinator:
    def should_escalate(level: int, failure_count: int, error: str) -> bool
    def propagate_replan(from_level: int, to_level: int, affected_ids: Set[str])
    def sync_state(l0_dag: TaskDAG, l1_dag: SkillDAG, l2_seq: ActionSequence)
    def get_replan_scope(level: int, failed_id: str) -> ReplanScope
```

### 实现路线图

```
Phase 1: 失败恢复策略
├── [ ] 定义 FailureRecoveryStrategy 接口
├── [ ] 实现自动重试逻辑
├── [ ] 实现任务降级映射
└── [ ] 集成到 DAG 执行流程

Phase 2: 动态任务注入
├── [ ] 定义 DynamicTaskInjector 接口
├── [ ] 实现任务注入方法
├── [ ] 与 Monitor 层集成
└── [ ] 添加注入验证

Phase 3: 优先级调度
├── [ ] 定义 TaskScheduler 接口
├── [ ] 实现优先级计算
├── [ ] 实现关键路径分析
└── [ ] 集成资源约束

Phase 4: 多层级协调
├── [ ] 定义 ReplanCoordinator 接口
├── [ ] 实现层级间通信
├── [ ] 实现状态同步
└── [ ] 端到端测试
```

---

## 系统架构图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                              L0 Layer                                        │
│                     (语言理解与任务图构建层)                                    │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌────────────────────────────────┐       ┌──────────────────────────────┐  │
│  │     TaskDAGParserNode          │──────▶│  WorldContextInjectorNode    │  │
│  │   (任务解析 + DAG构建)          │       │      (世界上下文注入)          │  │
│  │                                │       │                              │  │
│  │   LLM 调用 (单次)              │       │   规则匹配 (无LLM)            │  │
│  └────────────────────────────────┘       └──────────────────────────────┘  │
│              │                                        │                     │
│              ▼                                        ▼                     │
│       ┌──────────────┐                      ┌──────────────────┐            │
│       │   TaskDAG    │                      │  AlignedTaskDAG  │            │
│       └──────────────┘                      └──────────────────┘            │
│                                                                              │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
                            ┌──────────────┐
                            │   L1 Layer   │
                            │
                            └──────────────┘
```

## Task 类型定义 (无人商超场景)

| TaskType | 说明 | 示例 |
|----------|------|------|
| DELIVERY | 商品交付 | "把可乐拿给顾客" |
| TRANSPORT | 商品搬运 | "把牛奶从仓库搬到货架" |
| ARRANGE | 商品整理 | "整理零食区货架" |
| INVENTORY | 库存盘点 | "检查饮料区库存" |
| MAINTENANCE | 清洁维护 | "清理地上的碎玻璃" |
| GUIDE | 顾客引导 | "带顾客去找酱油" |
| PATROL | 安全巡检 | "巡视店内情况" |
| STANDBY | 等待待命 | "在入口处等待" |

## 核心数据模型

### TaskNode (任务节点)

```python
class TaskNode(BaseModel):
    """Task DAG 中的单个任务节点"""
    task_id: str                    # 唯一标识 (如 "T1", "T2")
    task_type: TaskType             # 任务类别

    # 主谓宾结构
    subject: str = "robot"          # 主语 (通常是机器人，可隐含)
    verb: str                       # 谓语/动词 (拿给/搬到/整理...)
    objects: Dict[str, Any]         # 宾语/对象参数

    # DAG 依赖
    dependencies: List[str] = []    # 前置任务ID列表

    # 元信息
    raw_text: str                   # 原始自然语言片段
    confidence: float = 0.0         # 解析置信度
```

### TaskDAG (任务有向无环图)

```python
class TaskDAG(BaseModel):
    """Task 级别的有向无环图"""
    raw_input: str                  # 原始用户输入
    nodes: Dict[str, TaskNode]      # 任务节点字典 {task_id: TaskNode}
    edges: List[Tuple[str, str]]    # 依赖边列表 [(from_id, to_id), ...]
    parse_confidence: float = 0.0   # 整体解析置信度
```

### AlignedEntity (对齐实体)

```python
class AlignedEntity(BaseModel):
    """世界模型对齐后的实体"""
    raw_name: str                    # 原始名称 (如 "红色盒子")
    world_id: Optional[str] = None   # 世界模型 ID (如 "box_001")
    position: Optional[List[float]] = None  # 位置坐标
    properties: Dict[str, Any] = {}  # 属性信息
    confidence: float = 0.0          # 对齐置信度
    sources: List[str] = []          # 数据来源 (如 ["rag:semantic", "perception:vlm"])
```

### AlignedTaskDAG (对齐后的任务DAG)

```python
class AlignedTaskDAG(BaseModel):
    """注��世界模型上下文后的 Task DAG"""
    dag: TaskDAG                                # 原始 DAG
    aligned_entities: Dict[str, AlignedEntity]  # 对齐后的实体
    context_selection: ContextSelection         # 上下文选择结果
```

## DAG 构建示例

### 示例 1: 单任务

**用户输入**: "帮我把红色盒子拿给小明"

```
        ┌─────────────────────────────┐
        │ T1                          │
        │ type: DELIVERY              │
        │ verb: 拿给                   │
        │ objects:                    │
        │   item: "红色盒子"           │
        │   recipient: "小明"          │
        │ dependencies: []            │
        └─────────────────────────────┘
```

**注意**: 这是一个完整的 Task，不需要拆分为"定位→抓取→交付"。Skill 级别的拆分由 L1 层负责。

### 示例 2: 多任务串行依赖

**用户输入**: "先帮我拿红色盒子给小明，然后把蓝色杯子放到厨房"

```
        ┌─────────────────────────────┐
        │ T1                          │
        │ type: DELIVERY              │
        │ verb: 拿给                   │
        │ objects:                    │
        │   item: "红色盒子"           │
        │   recipient: "小明"          │
        │ dependencies: []            │
        └──────────────┬──────────────┘
                       │
                       ▼
        ┌─────────────────────────────┐
        │ T2                          │
        │ type: TRANSPORT             │
        │ verb: 放到                   │
        │ objects:                    │
        │   item: "蓝色杯子"           │
        │   destination: "厨房"        │
        │ dependencies: ["T1"]        │
        └─────────────────────────────┘
```

### 示例 3: 多任务并行

**用户输入**: "帮我整理货架，同时检查一下库存"

```
        ┌─────────────────────────────┐     ┌─────────────────────────────┐
        │ T1                          │     │ T2                          │
        │ type: ARRANGE               │     │ type: INVENTORY             │
        │ verb: 整理                   │     │ verb: 检查                   │
        │ objects:                    │     │ objects:                    │
        │   target: "货架"             │     │   target: "库存"             │
        │ dependencies: []            │     │ dependencies: []            │
        └─────────────────────────────┘     └─────────────────────────────┘
                       │                               │
                       └───────────────┬───────────────┘
                                       ▼
                              (可并行执行)
```

### 示例 4: 复杂依赖 (菱形DAG)

**用户输入**: "先去A区拿苹果，再去B区拿香蕉，然后把它们都送给顾客"

```
        ┌─────────────────┐     ┌─────────────────┐
        │ T1              │     │ T2              │
        │ type: TRANSPORT │     │ type: TRANSPORT │
        │ verb: 拿         │     │ verb: 拿         │
        │ item: "苹果"     │     │ item: "香蕉"     │
        │ from: "A区"      │     │ from: "B区"      │
        │ deps: []        │     │ deps: []        │
        └────────┬────────┘     └────────┬────────┘
                 │                       │
                 └───────────┬───────────┘
                             ▼
                 ┌─────────────────────┐
                 │ T3                  │
                 │ type: DELIVERY      │
                 │ verb: 送给           │
                 │ items: ["苹果","香蕉"]│
                 │ recipient: "顾客"    │
                 │ deps: ["T1", "T2"]  │
                 └─────────────────────┘
```

## 核心组件

### 1. TaskDAGParserNode (任务DAG解析节点)

**职责**: 将自然语言指令解析为完整的 Task DAG（包含任务列表和依赖关系）

**输入**: `Instruction` (用户指令)

**输出**: `TaskDAG` (包含节点和依赖边的完整 DAG)

**LLM 调用**: **单次调用**，同时完成任务识别和依赖分析

**LLM Prompt 设计**:
```
你是一个机器人任务解析器。将用户的自然语言指令解析为 Task DAG。

Task 类型包括：
- DELIVERY: 商品交付 (把X拿给Y)
- TRANSPORT: 商品搬运 (把X从A搬到B)
- ARRANGE: 商品整理 (整理X)
- INVENTORY: 库存盘点 (检查/盘点X)
- MAINTENANCE: 清洁维护 (清理/维护X)
- GUIDE: 顾客引导 (带Y去X)
- PATROL: 安全巡检 (巡视X)
- STANDBY: 等待待命 (在X等待)

依赖关系识别：
- "先...然后"、"之后"、"接着" → 串行依赖
- "同时"、"一边...一边" → 并行无依赖
- 如果 Task B 的输入依赖 Task A 的输出 → 串行依赖

输出 JSON 格式：
{
  "tasks": [
    {
      "task_id": "T1",
      "task_type": "DELIVERY",
      "verb": "拿给",
      "objects": {"item": "红色盒子", "recipient": "小明"},
      "dependencies": [],
      "raw_text": "帮我拿红色盒子给小明"
    },
    {
      "task_id": "T2",
      "task_type": "TRANSPORT",
      "verb": "放到",
      "objects": {"item": "蓝色杯子", "destination": "厨房"},
      "dependencies": ["T1"],
      "raw_text": "把蓝色杯子放到厨房"
    }
  ],
  "confidence": 0.9
}
```

**设计说明**: 任务识别和依赖分析对 LLM 来说是语义连贯的单一任务，合并为单次调用可以：
- 减少 LLM 调用次数和延迟
- 避免上下文信息（如依赖词）在传递中丢失
- 降低成本

### 2. WorldContextInjectorNode (世界上下文注入节点)

**职责**: 将世界模型信息注入 DAG（实体对齐）

**输入**: `TaskDAG`, `ports`, `physical_snapshot`

**输出**: `AlignedTaskDAG`

**LLM 调用**: **无** (纯规则匹配 + RAG 查询)

**处理流程**:
```
TaskDAG
    │
    ├──▶ 提取所有实体名称 (从 objects 字段)
    │
    ├──▶ 并发执行:
    │     • RAG 查询: 实体名 → world_id
    │     • 感知数据: 位置、状态等
    │
    └──▶ 融合结果 → AlignedTaskDAG
```

## 端到端工作流示例

**用户输入**: "先帮我拿红色盒子给小明，然后把蓝色杯子放到厨房"

```
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 1: TaskDAGParserNode (LLM 单次调用)                                     │
├─────────────────────────────────────────────────────────────────────────────┤
│ 输出 TaskDAG:                                                                │
│ {                                                                            │
│   "tasks": [                                                                 │
│     TaskNode(id="T1", type=DELIVERY, verb="拿给",                            │
│              objects={item:"红色盒子", recipient:"小明"},                     │
│              dependencies=[]),                                               │
│     TaskNode(id="T2", type=TRANSPORT, verb="放到",                           │
│              objects={item:"蓝色杯子", destination:"厨房"},                   │
│              dependencies=["T1"])                                            │
│   ],                                                                         │
│   "edges": [(T1, T2)]                                                        │
│ }                                                                            │
│                                                                              │
│         T1 ──────▶ T2                                                        │
│      (DELIVERY)  (TRANSPORT)                                                 │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
┌─────────────────────────────────────────────────────────────────────────────┐
│ Step 2: WorldContextInjectorNode (无LLM，规则匹配)                            │
├─────────────────────────────────────────────────────────────────────────────┤
│ 并发执行:                                                                     │
│  • RAG 查询: "红色盒子" → box_001, "小明" → person_007, ...                   │
│  • 感知激活: VLM 快照, 位置信息                                                │
│                                                                              │
│ 输出 AlignedTaskDAG:                                                         │
│   aligned_entities: {                                                        │
│     "红色盒子": AlignedEntity(world_id="box_001", position=[1.2, 0.5, 0.8])  │
│     "小明": AlignedEntity(world_id="person_007", position=[3.0, 2.0, 0.0])   │
│     "蓝色杯子": AlignedEntity(world_id="cup_003", ...)                       │
│     "厨房": AlignedEntity(world_id="kitchen_zone", ...)                      │
│   }                                                                          │
└─────────────────────────────────────────────────────────────────────────────┘
                                    │
                                    ▼
                          AlignedTaskDAG
                       (传递给 L1 层: Skill DAG 构建)
```

## LLM 调用统计

| 节点 | LLM 调用 | 说明 |
|------|---------|------|
| TaskDAGParserNode | 1 次 | 任务解析 + 依赖分析 |
| WorldContextInjectorNode | 0 次 | 纯规则匹配 + RAG |
| **L0 层总计** | **1 次** | |

## 与业界方法对比

本设计参考了以下研究:

| 方法 | 相似点 | 差异点 |
|------|--------|--------|
| [DART-LLM](https://arxiv.org/html/2411.09022) | DAG 结构、依赖关系建模 | DART 直接到 Skill 级别，本设计分层 |
| [MLDT](https://arxiv.org/html/2403.18760v2) | 多级分解思想 | MLDT 是 Goal→Task→Action，本设计是 Task→Skill→Action |
| [Goal Refinement Graph](https://www.promptlayer.com/research-papers/language-models-are-robotic-planners-reframing-plans-as-goal-refinement-graphs) | 图结构表示任务 | 本设计更强调主谓宾语义结构 |

## 设计特点

1. **单次 LLM 调用**: 任务解析和依赖分析合并，减少延迟和成本
2. **Task 级别抽象**: 不过早拆分到 Skill，保持语义完整性
3. **DAG 支持并行**: 无依赖的任务可并行执行
4. **主谓宾结构**: 符合自然语言语义，便于 LLM 理解
5. **世界模型对齐**: 将自然语言实体映射到世界模型 ID（无需 LLM）
6. **分层设计**: L0 (Task) → L1 (Skill) → L2 (Action) 职责清晰

---

## DAG 完整系统架构

### TaskStatus 状态机

```
                    ┌─────────────────────────────────────────────────────┐
                    │              TaskStatus 状态转换图                    │
                    └─────────────────────────────────────────────────────┘

                              ┌──────────┐
                              │ PENDING  │ ← 初始状态
                              │    ○     │
                              └────┬─────┘
                                   │ 依赖满足
                                   ▼
                              ┌──────────┐
                              │  READY   │ ← 可执行
                              │    ◎     │
                              └────┬─────┘
                                   │ 开始执行
                                   ▼
                              ┌──────────┐
                    ┌─────────│ RUNNING  │─────────┐
                    │         │    ●     │         │
                    │         └──────────┘         │
                    │ 成功                          │ 失败
                    ▼                              ▼
              ┌──────────┐                  ┌──────────┐
              │COMPLETED │                  │  FAILED  │
              │    ✓     │                  │    ✗     │
              └──────────┘                  └────┬─────┘
                                                 │ 传播到下游
                                                 ▼
                                           ┌──────────┐
                                           │ SKIPPED  │
                                           │    ⊘     │
                                           └──────────┘
```

### TaskDAG 完整方法列表

```python
class TaskDAG(BaseModel):
    """Task 级别的有向无环图 - 完整功能"""

    # ═══════════════════════════════════════════════════════════════
    # 基础属性
    # ═══════════════════════════════════════════════════════════════
    raw_input: str                      # 原始用户输入
    nodes: Dict[str, TaskNode]          # 任务节点字典
    edges: List[Tuple[str, str]]        # 依赖边列表
    parse_confidence: float             # 整体解析置信度

    # ═══════════════════════════════════════════════════════════════
    # 节点操作方法
    # ═══════════════════════════════════════════════════════════════
    def add_node(node: TaskNode) -> bool        # 添加节点（自动更新边）
    def remove_node(task_id: str) -> bool       # 移除节点（检查依赖）
    def update_node(task_id: str, **kwargs)     # 更新节点属性
    def add_dependency(task_id, dep_id) -> bool # 添加依赖（检查循环）
    def remove_dependency(task_id, dep_id)      # 移除依赖

    # ═══════════════════════════════════════════════════════════════
    # 结构验证方法
    # ═══════════════════════════════════════════════════════════════
    def validate_structure() -> Tuple[bool, List[str]]  # 验证DAG结构
    def _has_cycle() -> bool                            # 检测循环
    def _topological_levels() -> List[List[str]]        # 拓扑层级

    # ═══════════════════════════════════════════════════════════════
    # 执行追踪方法
    # ═══════════════════════════════════════════════════════════════
    def get_ready_tasks() -> List[str]          # 获取可执行任务
    def mark_running(task_id: str)              # 标记为运行中
    def mark_completed(task_id: str, result)    # 标记为完成
    def mark_failed(task_id: str, error_msg)    # 标记为失败（传播）
    def is_completed() -> bool                  # 检查DAG是否完成
    def get_progress() -> Dict                  # 获取执行进度

    # ═══════════════════════════════════════════════════════════════
    # Replan 支持方法
    # ═══════════════════════════════════════════════════════════════
    def get_upstream_tasks(task_id) -> Set[str]     # 获取上游任务
    def get_downstream_tasks(task_id) -> Set[str]   # 获取下游任务
    def get_failed_subgraph() -> TaskDAG            # 提取失败子图
    def replace_subgraph(old_ids, new_dag, connect_to)  # 替换子图
    def reset_failed_tasks() -> List[str]           # 重置失败任务

    # ═══════════════════════════════════════════════════════════════
    # 可视化方法
    # ═══════════════════════════════════════════════════════════════
    def to_ascii() -> str                       # ASCII 可视化
    def to_mermaid() -> str                     # Mermaid 图表
    def clone() -> TaskDAG                      # 深拷贝
```

### VersionedTaskDAG (版本化DAG)

```python
class VersionedTaskDAG(BaseModel):
    """支持版本追踪和 Replan 历史的 TaskDAG 包装器"""

    dag: TaskDAG                                # 当前 DAG
    version: int = 1                            # 当前版本号
    replan_history: List[ReplanRecord] = []     # Replan 历史记录
    snapshots: List[DAGSnapshot] = []           # DAG 快照列表

    def create_snapshot(reason: str) -> DAGSnapshot     # 创建快照
    def replan_failed_subgraph(new_dag, reason) -> bool # 执行 Replan
    def rollback_to_version(version: int) -> bool       # 回滚到指定版本
```

### DAG 执行流程图

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         DAG 执行追踪流程                                      │
└─────────────────────────────────────────────────────────────────────────────┘

    初始状态                    执行过程                      完成状态
    ────────                    ────────                      ────────

    ○ T1 (PENDING)              ● T1 (RUNNING)               ✓ T1 (COMPLETED)
    │                           │                            │
    ├─○ T2 (PENDING)            ├─○ T2 (PENDING)             ├─● T2 (RUNNING)
    │                           │                            │
    └─○ T3 (PENDING)            └─○ T3 (PENDING)             └─◎ T3 (READY)

    get_ready_tasks()           mark_running("T1")           mark_completed("T1")
    → ["T1"]                    mark_completed("T1")         get_ready_tasks()
                                get_ready_tasks()            → ["T2", "T3"]
                                → ["T2", "T3"]               (可并行执行)
```

### 失败传播机制

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         失败传播示例                                          │
└─────────────────────────────────────────────────────────────────────────────┘

    正常执行                    T2 失败                       传播结果
    ────────                    ────────                      ────────

    ✓ T1 (COMPLETED)           ✓ T1 (COMPLETED)              ✓ T1 (COMPLETED)
    │                          │                             │
    └─● T2 (RUNNING)           └─✗ T2 (FAILED)               └─✗ T2 (FAILED)
       │                          │                             │
       └─○ T3 (PENDING)           └─○ T3 (PENDING)              └─⊘ T3 (SKIPPED)

                               mark_failed("T2", "错误信息")
                               → T3 自动标记为 SKIPPED
                               → error_msg 保存在 T2.error_msg
```

### Replan 子图替换

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         Replan 子图替换示例                                   │
└─────────────────────────────────────────────────────────────────────────────┘

    原始 DAG (T2 失败)                    替换后 DAG
    ─────────────────                    ───────────

    ✓ T1 ──▶ ✗ T2 ──▶ ⊘ T3              ✓ T1 ──▶ ○ T2_NEW ──▶ ○ T2_RETRY
                                                    │
                                                    └── 新的执行路径

    操作步骤:
    1. get_failed_subgraph() → 提取 {T2, T3}
    2. 创建新 DAG: T2_NEW → T2_RETRY
    3. replace_subgraph({T2, T3}, new_dag, connect_to=["T1"])
    4. 新节点 T2_NEW 依赖 T1
```

---

## L0 层测试架构

### 测试设计理念

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                         L0 测试金字塔                                         │
└─────────────────────────────────────────────────────────────────────────────┘

                              ┌───────────┐
                              │  E2E 测试  │  ← 完整流程验证
                              │  (少量)    │
                              └─────┬─────┘
                                    │
                         ┌──────────┴──────────┐
                         │     集成测试         │  ← 组件交互验证
                         │    (适量)           │
                         └──────────┬──────────┘
                                    │
              ┌─────────────────────┴─────────────────────┐
              │              单元测试 (大量)                │  ← 功能验证
              │  Schema | Parser | Execution | Replan     │
              └───────────────────────────────────────────┘
```

### 测试文件结构

```
tests/
├── test_dag_visual.py              # DAG 可视化测试 (本文档重点)
│   ├── TestTaskDAGSchemaVisual     # Schema 操作测试
│   ├── TestTaskDAGParserVisual     # Parser 节点测试
│   ├── TestDAGExecutionVisual      # 执行追踪测试
│   ├── TestDAGReplanVisual         # Replan 功能测试
│   └── TestDAGVisualizationVisual  # 可视化方法测试
│
├── test_l0_l1_flow_visual.py       # L0-L1 流程测试
├── test_intent_parser.py           # 意图解析测试
├── test_context_selector.py        # 上下文选择测试
└── utils/
    ├── __init__.py
    └── visual_test_helper.py       # 可视化测试工具
```

### 测试覆盖矩阵

```
┌─────────────────────────────────────────────────────────────────────────────┐
│                    test_dag_visual.py 测试覆盖                               │
├─────────────────────────────────────────────────────────────────────────────┤
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │ TestTaskDAGSchemaVisual (3 tests)                                   │    │
│  │ ─────────────────────────────────────────────────────────────────── │    │
│  │ ✓ test_dag_creation_and_structure    DAG 创建与结构验证              │    │
│  │ ✓ test_dag_node_operations           节点增删改操作                  │    │
│  │ ✓ test_dag_cycle_detection           循环检测与预防                  │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │ TestTaskDAGParserVisual (2 tests)                                   │    │
│  │ ─────────────────────────────────────────────────────────────────── │    │
│  │ ✓ test_parser_fallback_single_task   无LLM回退解析                   │    │
│  │ ✓ test_parser_multi_task_instruction 多任务指令解析                  │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │ TestDAGExecutionVisual (3 tests)                                    │    │
│  │ ─────────────────────────────────────────────────────────────────── │    │
│  │ ✓ test_execution_flow_linear         线性DAG执行流程                 │    │
│  │ ✓ test_execution_flow_parallel       并行DAG执行流程                 │    │
│  │ ✓ test_execution_failure_propagation 失败传播机制                    │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │ TestDAGReplanVisual (5 tests)                                       │    │
│  │ ─────────────────────────────────────────────────────────────────── │    │
│  │ ✓ test_subgraph_extraction           失败子图提取                    │    │
│  │ ✓ test_upstream_downstream_tasks     上下游任务查询                  │    │
│  │ ✓ test_subgraph_replacement          子图替换操作                    │    │
│  │ ✓ test_versioned_dag_replan          版本化DAG Replan               │    │
│  │ ✓ test_reset_failed_tasks            失败任务重置                    │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  ┌─────────────────────────────────────────────────────────────────────┐    │
│  │ TestDAGVisualizationVisual (3 tests)                                │    │
│  │ ─────────────────────────────────────────────────────────────────── │    │
│  │ ✓ test_ascii_visualization           ASCII 图表生成                  │    │
│  │ ✓ test_mermaid_visualization         Mermaid 图表生成                │    │
│  │ ✓ test_dag_clone                     DAG 深拷贝                      │    │
│  └─────────────────────────────────────────────────────────────────────┘    │
│                                                                              │
│  总计: 5 个测试类, 16 个测试方法                                              │
└─────────────────────────────────────────────────────────────────────────────┘
```

### 可视化测试输出示例

```
======================================================================
🧪 TEST: DAG Creation and Structure
======================================================================

📋 SETUP: Creating Diamond DAG
──────────────────────────────────────────────────

🔹 Adding Nodes:
  ✓ add_node(T1): DELIVERY
  ✓ add_node(T2): INVENTORY
  ✓ add_node(T3): ARRANGE
  ✓ add_node(T4): DELIVERY

📊 Created DAG:
  raw_input: "先拿红色盒子，检查质量和准备包装，然后送给顾客"
  confidence: 0.85
  nodes: 4 task(s)
  edges: 4 dependency(s)
    ○ [T1] DELIVERY: 拿取
       objects: {'item': '红色盒子'}
    ○ [T2] INVENTORY: 检查 ← [T1]
       objects: {'target': '质量'}
    ○ [T3] ARRANGE: 准备 ← [T1]
       objects: {'target': '包装'}
    ○ [T4] DELIVERY: 送给 ← [T2, T3]
       objects: {'recipient': '顾客'}

🔗 Topological Structure:
  Level 0:
    ○ [T1] DELIVERY: 拿取
      ↓
  Level 1:
    ○ [T2] INVENTORY: 检查
    ○ [T3] ARRANGE: 准备
      ↓
  Level 2:
    ○ [T4] DELIVERY: 送给

🔹 Structure Validation:
  ✓ DAG structure is valid
  ✓ Has 4 nodes
  ✓ Has 4 edges (T1→T2, T1→T3, T2→T4, T3→T4)

──────────────────────────────────────────────────
✅ TEST PASSED
======================================================================
```

### 运行测试命令

```bash
# 运行所有 DAG 可视化测试
python -c "
import sys
sys.path.insert(0, '.')
from tests.test_dag_visual import *

# Schema 测试
TestTaskDAGSchemaVisual().test_dag_creation_and_structure()
TestTaskDAGSchemaVisual().test_dag_node_operations()
TestTaskDAGSchemaVisual().test_dag_cycle_detection()

# Parser 测试
TestTaskDAGParserVisual().test_parser_fallback_single_task()
TestTaskDAGParserVisual().test_parser_multi_task_instruction()

# 执行追踪测试
TestDAGExecutionVisual().test_execution_flow_linear()
TestDAGExecutionVisual().test_execution_flow_parallel()
TestDAGExecutionVisual().test_execution_failure_propagation()

# Replan 测试
TestDAGReplanVisual().test_subgraph_extraction()
TestDAGReplanVisual().test_upstream_downstream_tasks()
TestDAGReplanVisual().test_subgraph_replacement()
TestDAGReplanVisual().test_versioned_dag_replan()
TestDAGReplanVisual().test_reset_failed_tasks()

# 可视化测试
TestDAGVisualizationVisual().test_ascii_visualization()
TestDAGVisualizationVisual().test_mermaid_visualization()
TestDAGVisualizationVisual().test_dag_clone()

print('\\n' + '='*70)
print('🎉 All 16 tests passed!')
print('='*70)
"
```

### 测试工具类

```python
# tests/utils/visual_test_helper.py

class FlowVisualizer:
    """可视化测试辅助类"""

    def print_header()              # 打印测试标题
    def print_input(label, data)    # 打印输入数据
    def print_output(label, data)   # 打印输出数据
    def print_node_execution(name, status)  # 打印节点执行状态
    def print_assertion(condition, message) # 打印断言结果
    def print_separator()           # 打印分隔线
    def print_summary(passed)       # 打印测试总结

class Colors:
    """ANSI 颜色代码"""
    HEADER, BLUE, CYAN, GREEN, YELLOW, RED, BOLD, GRAY, END

class NodeStatus(Enum):
    """节点执行状态"""
    PENDING, RUNNING, SUCCESS, FAILED
```

