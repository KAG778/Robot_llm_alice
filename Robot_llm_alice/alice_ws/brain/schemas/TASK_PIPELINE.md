# Task 系统完整链路文档

## 概述

Task 系统是 Alice Brain 的核心处理链路，将用户自然语言指令转化为机器人可执行的 SkillDAG，
经过安全验证后下发给 ROS2 控制器执行。

**完整链路**:
```
用户指令 → L0 (解析) → L0.5 (世界模型注入) → L1 (实体链接 + 意图精炼 + SkillDAG构建 + 参数绑定)
         → L2 (冲突检测 + 安全验证) → L3 (调度执行 + 反馈处理) → ROS2 下发
```

---

## 系统架构总览

```
┌─────────────────────────────────────────────────────────────────┐
│                        用户输入                                  │
│              "把杯子拿给张三，然后关灯"                            │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  L0: 意图解析层                                                   │
│  ┌──────────────────┐   ┌──────────────────────────┐             │
│  │ TaskDAGParser    │   │ ResourceConflictDetector  │             │
│  │ (LLM 解析)       │──→│ (资源冲突检测)             │             │
│  └──────────────────┘   └──────────────────────────┘             │
│  输出: TaskDAG {T1: DELIVERY, T2: SWITCH_CONTROL}                │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  L0.5: 世界模型注入层                                              │
│  ┌─────────────────────────────────────────────────────┐         │
│  │ WorldContextInjector                                 │         │
│  │  分支1 (串行): 置信度计算 → ContextSelection → 感知激活 │         │
│  │  分支2 (并发): RAG 并发查询                            │         │
│  │  → 结果融合 → AlignedTaskDAG                          │         │
│  └─────────────────────────────────────────────────────┘         │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  L1: 任务规划层                                                   │
│  ┌────────────┐  ┌──────────────┐  ┌──────────────┐  ┌────────┐ │
│  │EntityLinker│→│IntentRefiner │→│SkillDAGBuilder│→│ParamBinder│ │
│  │(实体链接)   │  │(意图精炼)     │  │(DAG构建)      │  │(参数绑定) │ │
│  └────────────┘  └──────────────┘  └──────────────┘  └────────┘ │
│  输出: 每个 TaskNode 附带完整参数绑定的 SkillDAG                    │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  L2: 验证层                                                       │
│  ┌──────────────────┐   ┌──────────────────┐                     │
│  │ConflictAnalyzer  │──→│SafetyValidator   │                     │
│  │(冲突分析)         │   │(安全验证)         │                     │
│  └──────────────────┘   └──────────────────┘                     │
│  分支: clarify → 澄清流程 / invalid → 安全流程 / override → 重规划  │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  L3: 执行层                                                       │
│  ┌──────────────┐  ┌──────────┐  ┌──────────────────┐           │
│  │SupervisorFSM │→│Executor  │→│FeedbackHandler   │           │
│  │(状态机调度)    │  │(动作执行)  │  │(反馈处理)         │           │
│  └──────────────┘  └──────────┘  └──────────────────┘           │
│  + SkillScheduler / SkillExecutor / SkillReplanner              │
└──────────────────────┬──────────────────────────────────────────┘
                       ▼
┌──────────────────────────────────────────────────────────────────┐
│  ROS2 通信层 (ros2_comm)                                          │
│  SkillDAG → JSON → HTTP POST → 轮询等待 → 下一个 SkillDAG         │
└──────────────────────────────────────────────────────────────────┘
```

---

## 数据流详解

### 1. 输入: Instruction

```python
class Instruction(BaseModel):
    type: InstructionType       # "voice" | "text"
    content: str                # "把杯子拿给张三，然后关灯"
    timestamp: float
    session_id: str
```

### 2. L0: TaskDAG 解析

文件: `brain/nodes/l0/task_dag_parser.py`

LLM 将自然语言解析为结构化 TaskDAG:

```
"把杯子拿给张三，然后关灯"
  ↓ LLM (1次调用)
TaskDAG:
  T1: DELIVERY  verb="拿给"  objects={item: "杯子", recipient: "张三"}
  T2: SWITCH_CONTROL  verb="关灯"  objects={switch: "办公室灯"}  dependencies=[T1]
```

**TaskNode 主谓宾结构**:
```python
class TaskNode(BaseModel):
    task_id: str              # "T1", "T2"
    task_type: TaskType       # DELIVERY, TRANSPORT, GUIDE, ...
    subject: str = "robot"    # 主语
    verb: str                 # 谓语 (拿给/搬到/关灯...)
    objects: Dict[str, Any]   # 宾语 {item, recipient, destination, ...}
    dependencies: List[str]   # 前置任务 ["T1"]
    raw_text: str             # 原始文本片段
    confidence: float         # 解析置信度
    skill_dag: Optional[Any]  # L1 构建后填充
```

**TaskType 枚举** (11 种):

| TaskType | 说明 | 示例 |
|----------|------|------|
| DELIVERY | 商品交付 | 把X拿给Y |
| TRANSPORT | 商品搬运 | 把X从A搬到B |
| ARRANGE | 商品整理 | 整理X |
| INVENTORY | 库存盘点 | 检查/盘点X |
| MAINTENANCE | 清洁维护 | 清理/维护X |
| GUIDE | 顾客引导 | 带Y去X |
| PATROL | 安全巡检 | 巡视X |
| STANDBY | 等待待命 | 在X等待 |
| SWITCH_CONTROL | 开关控制 | 关灯/开灯 |
| CHARGE | 回充电桩 | 回去充电 |
| NOTIFY | 通知告知 | 告诉Y某事 |

**依赖关系识别**:
- "先...然后"、"之后"、"接着" → 串行依赖
- "同时"、"一边...一边" → 并行无依赖
- Task B 输入依赖 Task A 输出 → 串行依赖

### 3. L0: 资源冲突检测

文件: `brain/nodes/l0/resource_conflict_detector.py`

检测并行 Task 间的互斥资源冲突，自动添加依赖关系串行化:

| 资源类型 | 说明 | 涉及 TaskType |
|----------|------|---------------|
| GRIPPER | 机械臂/夹爪 | DELIVERY, TRANSPORT, ARRANGE |
| NAVIGATION | 导航路径 | DELIVERY, TRANSPORT, GUIDE, PATROL, ... |
| WORKSPACE | 操作区域 | ARRANGE, MAINTENANCE |
| TARGET_OBJECT | 目标物体 | 同一物体的多个操作 |

### 4. L0.5: 世界模型注入

文件: `brain/nodes/l0/world_context_injector.py`

两分支并发执行:

```
分支1 (串行):
  置信度计算 → ContextSelection (选择 RAG + 感知配置) → 感知并发激活

分支2 (并发):
  RAG 并发查询 (semantic_rag, ontology_rag, ...)

→ 结果融合 → AlignedTaskDAG
```

**输出**: `AlignedTaskDAG`
```python
class AlignedTaskDAG(BaseModel):
    dag: TaskDAG                                    # 原始 TaskDAG
    aligned_entities: Dict[str, AlignedEntity]      # 对齐后的实体
    context_selection: ContextSelection             # 选择的 RAG + 感知配置
```

**AlignedEntity**: 融合 RAG 和感知结果的实体信息
```python
class AlignedEntity(BaseModel):
    raw_name: str                    # 原始名称 ("杯子")
    world_id: Optional[str]          # 世界模型 ID
    position: Optional[List[float]]  # 坐标 [x, y, z]
    properties: Dict[str, Any]       # 属性 (高度、颜色...)
    confidence: float                # 对齐置信度
    sources: List[str]               # 来源 ["rag:semantic_rag", "perception:vlm"]
```

### 5. L1: 实体链接 + 意图精炼

文件: `brain/nodes/l1/entity_linker.py`, `brain/nodes/l1/intent_refiner.py`

**EntityLinker**: 将指令中的实体链接到世界模型对象
- 优先使用 L0.5 的 AlignedEntity
- 回退: 正则匹配 (颜色+物体、位置)
- 输出写入 `shared["Session_Context"]["current_entities"]`

**IntentRefiner**: 精炼意图为结构化 Intent
- 优先使用 L0.5 的 AlignedIntentSequence
- 回退: 关键词匹配 + 可选 LLM 精炼
- 输出: `Intent(intent_type, slots, confidence, needs_clarification)`

### 6. L1: SkillDAG 构建 + 参数绑定

文件: `brain/nodes/l1/skill_dag_builder.py`, `brain/nodes/l1/skill_param_binder.py`

(详见 SKILL_SYSTEM.md)

**SkillDAGBuilder**: TaskNode → SkillDAG (模板匹配 + 按需 LLM)
**SkillParamBinder**: 占位符 → 实际参数 (三阶段绑定)

### 7. L2: 冲突分析 + 安全验证

文件: `brain/nodes/l2/`

**ConflictAnalyzer**: 分析 SkillDAG 间的冲突
- 输出分支: `default` (通过) / `clarify` (需澄清) / `override` (需重规划)

**SafetyValidator**: 验证 SkillDAG 的安全性
- 静态约束检查 (SKILL_STATIC_CONSTRAINTS)
- 输出分支: `default` (通过) / `clarify` (需澄清) / `invalid` (不安全)

**SkillDAGValidator**: DAG 结构合法性验证
- 依赖存在性、无环检测、边一致性

### 8. L3: 调度执行 + 反馈处理

文件: `brain/nodes/l3/`

| 节点 | 职责 |
|------|------|
| SupervisorFSM | 状态机调度，决定执行/等待/重规划 |
| SkillScheduler | 按拓扑序调度 ready 的 Skill |
| SkillExecutor | 执行单个 Skill (下发 ROS2) |
| SkillFeedbackHandler | 处理 Skill 执行反馈 |
| SkillReplanner | Skill 失败时的重规划 |
| RuntimePreconditionChecker | 运行时前置条件检查 |

### 9. ROS2 通信层

文件: `brain/interfaces/ros2_comm/`

(详见 ros2_comm/README.md)

SkillDAG → JSON → HTTP POST → 轮询等待完成 → 下一个 SkillDAG

---

## 主流程 (main_flow.py)

```python
# L0 → L0.5 → L1 → L2 → L3
intent_parser >> world_injector >> entity_linker
entity_linker >> intent_refiner >> skill_dag_builder
skill_dag_builder >> skill_param_binder >> conflict
conflict - "clarify" >> clarification_flow
conflict - "override" >> replan_flow
conflict >> safety
safety - "clarify" >> clarification_flow
safety - "invalid" >> safety_flow
safety >> supervisor
supervisor - "execute" >> executor
supervisor >> feedback_handler
executor >> feedback_handler
replan_flow - "execute" >> executor
```

### 分支流程

| 流程 | 触发条件 | 说明 |
|------|----------|------|
| clarification_flow | L2 冲突/安全需澄清 | 向用户请求补充信息 |
| safety_flow | L2 安全验证不通过 | 安全处理流程 |
| replan_flow | L2 冲突需重规划 | 重新规划 SkillDAG |

---

## shared 数据流

各节点通过 `shared` 字典传递数据:

```
shared = {
    # 输入
    "current_instruction": Instruction,
    "ports": {"llm": LlmPort, "topic_bus": ..., ...},
    "Physical_Snapshot": {...},

    # L0 输出
    "task_dag": TaskDAG,
    "resource_conflicts": [...],

    # L0.5 输出
    "aligned_task_dag": AlignedTaskDAG,
    "context_selection": ContextSelection,

    # L1 输出
    "Session_Context": {"current_entities": {...}},
    "current_intent": Intent,
    "param_binding_results": [...],

    # L2 输出
    "conflict_result": ...,
    "safety_result": ...,

    # L3 输出
    "execution_results": [...],
}
```

---

## TaskDAG 核心方法

| 方法 | 说明 |
|------|------|
| `validate_structure()` | 验证 DAG 合法性 |
| `get_ready_tasks()` | 获取可执行任务 |
| `mark_running/completed/failed()` | 状态追踪 |
| `get_progress()` | 执行进度统计 |
| `to_ascii()` / `to_mermaid()` | 可视化 |

### Replan 支持

| 方法 | 说明 |
|------|------|
| `get_failed_subgraph()` | 提取失败子图 |
| `get_downstream/upstream_tasks()` | 获取上下游任务 |
| `replace_subgraph()` | 替换子图 (replan) |
| `reset_failed_tasks()` | 重置失败任务 |

### VersionedTaskDAG

带版本追踪的 TaskDAG，支持快照和回滚:

```python
class VersionedTaskDAG(BaseModel):
    dag: TaskDAG
    version: int = 1
    replan_history: List[ReplanRecord]
    snapshots: List[DAGSnapshot]
```

| 方法 | 说明 |
|------|------|
| `create_snapshot()` | 创建状态快照 |
| `rollback_to(version)` | 回滚到指定版本 |
| `replan_failed_subgraph()` | 对失败子图重规划 |

---

## 完整示例

输入: `"把杯子拿给张三，然后关灯"`

```
L0: TaskDAGParser
  → T1: DELIVERY  verb="拿给"  objects={item:"杯子", recipient:"张三"}
  → T2: SWITCH_CONTROL  verb="关灯"  objects={switch:"办公室灯"}  deps=[T1]

L0: ResourceConflictDetector
  → T1 需要 GRIPPER+NAVIGATION, T2 无冲突 (已有依赖)

L0.5: WorldContextInjector
  → AlignedEntity: 杯子 → position=[1.2, 3.4], 张三 → workstation=[5.6, 7.8]

L1: EntityLinker → current_entities = {杯子: {...}, 张三: {...}}
L1: IntentRefiner → Intent(fetch_object, slots={...})
L1: SkillDAGBuilder
  → T1 SkillDAG: S1(Nav)→S2(Localize)→S3(Grasp)→S4(Nav)→S5(Talk)→S6(Localize)→S7(Release)
  → T2 SkillDAG: S1(TurnOffLight)
L1: SkillParamBinder
  → T1: $item_area=[1.2,3.4], $item="杯子", $recipient_workstation=[5.6,7.8], ...
  → T2: $switch="办公室灯"

L2: ConflictAnalyzer → pass
L2: SafetyValidator → pass

L3: SupervisorFSM → execute T1
  → SkillScheduler: S1→S2→S3→S4→S5→S6→S7
  → HTTP POST T1 SkillDAG → 轮询等待完成
  → execute T2
  → HTTP POST T2 SkillDAG → 轮询等待完成
  → 全部完成
```
