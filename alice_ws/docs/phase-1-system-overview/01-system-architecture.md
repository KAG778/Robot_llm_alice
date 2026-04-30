---
Doc-ID: ARCH-2026-01-26-001
Doc-Type: architecture
Owner: alice_ws
Date: 2026-01-26
Version: v1.0
Status: final
Title: 具身机器人上层任务规划系统架构文档
---

# 具身机器人上层任务规划系统架构文档
## Embodied AI Upper-Level Task Planning System Architecture

---

## 文档元信息

| 属性 | 值 |
|------|-----|
| 文档ID | ARCH-2026-01-26-001 |
| 文档类型 | 系统架构文档 |
| 版本 | v1.0 |
| 状态 | Final |
| 创建日期 | 2026-01-26 |
| 负责人 | alice_ws团队 |
| 关联文档 | PRD-2026-01-22-002 (系统需求定义), 最小系统.md |

## 系统概述

**一句话描述**: 基于PocketFlow的具身机器人上层任务规划大脑,实现指令理解→冲突检测→安全校验→任务执行→异步监控→动态重规划的完整闭环。

**核心定位**:
- 本系统是具身人形机器人的"上层任务规划大脑"
- 负责将多模态用户指令转化为底层可执行的原子动作序列
- 在保证安全性与一致性的前提下,支持毫秒级异步打断与动态重规划

**技术栈**:
- **工作流引擎**: PocketFlow (基于图的异步工作流框架)
- **通信层**: ROS2 (Topics/Actions/Services)
- **知识增强**: 多源RAG (SOP/Safety/Semantic知识库)
- **大模型**: LLM/VLM (用于意图精炼和序列生成)
- **可观测性**: EventLog + HTTP/SSE + React UI

**架构风格**: Async-Event Driven Graph (异步事件驱动图)
- 主控制流(Main Flow): 同步顺序执行L1→L2→L3
- 异步监控流(Monitor Flow): 独立线程监听打断信号
- 动态重规划流(Replan Flow): 按需生成的L4临时图

---

## 1. 架构可视化

### 1.1 系统全景图

```
┌─────────────────────────────────────────────────────────────────┐
│                         输入层 (Input Layer)                      │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │语音指令   │  │文本指令   │  │视觉感知   │  │控制反馈   │        │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘        │
└───────┼─────────────┼─────────────┼─────────────┼──────────────┘
        │             │             │             │
        └─────────────┴─────────────┴─────────────┘
                              ↓
┌─────────────────────────────────────────────────────────────────┐
│                    PocketFlow 引擎 (Core Engine)                 │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │                   Main Flow (主控制流)                    │   │
│  │  L1: EntityLinker → IntentRefiner                        │   │
│  │       ↓                                                   │   │
│  │  L2: ConflictAnalyzer → SafetyValidator                  │   │
│  │       ↓                    ↓              ↓              │   │
│  │   [Clarify]          [Safety Halt]    [Continue]         │   │
│  │                                           ↓               │   │
│  │  L3: SupervisorFSM → Executor → FeedbackHandler          │   │
│  └─────────────────────────────────────────────────────────┘   │
│                                                                   │
│  ┌──────────────────────┐    ┌───────────────────────────┐     │
│  │  Monitor Flow (异步)  │    │   Replan Flow (L4重规划)   │     │
│  │  • 指令监听          │    │  Snapshot → Cleanup        │     │
│  │  • 反馈监听          │    │     ↓                      │     │
│  │  • 写interrupt_flag  │    │  Stitcher → Executor       │     │
│  └──────────────────────┘    └───────────────────────────┘     │
│                                                                   │
│  ┌─────────────────────────────────────────────────────────┐   │
│  │              Shared Store (共享状态存储)                  │   │
│  │  • Global_State      • Session_Context                   │   │
│  │  • Physical_Snapshot • ports (RAG/LLM/Controller)        │   │
│  └─────────────────────────────────────────────────────────┘   │
└───────────────────────────────┬─────────────────────────────────┘
                                ↓
┌─────────────────────────────────────────────────────────────────┐
│                      输出层 (Output Layer)                        │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐        │
│  │动作序列   │  │TTS语音   │  │状态发布   │  │审计事件   │        │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘        │
└─────────────────────────────────────────────────────────────────┘
```

### 1.2 四层架构映射图

```
┌─────────────────────────────────────────────────────────────────┐
│  逻辑层级           PocketFlow组件              核心职责           │
├─────────────────────────────────────────────────────────────────┤
│  L1: 语义精炼层     Sequential Flow            理解+对齐          │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  EntityLinkerNode  →  IntentRefinerNode                  │  │
│  │  (实体对齐/RAG)      (意图提取/槽位补全)                  │  │
│  │  [文件: brain/nodes/l1/entity_linker.py]                 │  │
│  │  [文件: brain/nodes/l1/intent_refiner.py]                │  │
│  └──────────────────────────────────────────────────────────┘  │
│                            ↓ Intent                             │
├─────────────────────────────────────────────────────────────────┤
│  L2: 冲突闸口层     Conditional Branch         决策+检验          │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  ConflictAnalyzerNode  →  SafetyValidatorNode            │  │
│  │  (冲突检测/CoT)          (安全规则/RAG)                   │  │
│  │  [文件: brain/nodes/l2/conflict_analyzer.py]             │  │
│  │  [文件: brain/nodes/l2/safety_validator.py]              │  │
│  └──────┬────────────┬────────────┬────────────────────────┘  │
│         ↓            ↓            ↓                            │
│    [clarify]    [invalid]    [default]                         │
│         ↓            ↓            ↓                            │
├─────────────────────────────────────────────────────────────────┤
│  L3: 任务生命周期   State Machine Flow         编排+监控          │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │           ┌─→ IDLE ←──────┐                              │  │
│  │           │    ↓           ↑                              │  │
│  │           │  PLANNING      │                              │  │
│  │  SupervisorFSM  ↓       PAUSED ← interrupt_flag          │  │
│  │           │  EXECUTING     ↑                              │  │
│  │           │    ↓           │                              │  │
│  │           └─→ ERROR ───────┘                              │  │
│  │  [文件: brain/nodes/l3/supervisor_fsm.py]                 │  │
│  │  [文件: brain/nodes/l3/executor.py]                       │  │
│  │  [文件: brain/nodes/l3/feedback_handler.py]               │  │
│  │                                                            │  │
│  │  ExecutorNode → [发送ActionSequence] → FeedbackHandler   │  │
│  └──────────────────────────────────────────────────────────┘  │
├─────────────────────────────────────────────────────────────────┤
│  L4: 物理重规划层   Agentic Flow (动态图)      缝合+执行          │
│  ┌──────────────────────────────────────────────────────────┐  │
│  │  SnapshotNode → ResidualCleanupNode → StitcherNode       │  │
│  │  (VLM快照)      (撤销代价计算)          (序列缝合/LLM)     │  │
│  │  [文件: brain/nodes/l4/snapshot_node.py]                 │  │
│  │  [文件: brain/nodes/l4/residual_cleanup.py]              │  │
│  │  [文件: brain/nodes/l4/stitcher.py]                      │  │
│  │                                    ↓                      │  │
│  │                            [新ActionSequence]             │  │
│  └──────────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────────┘
```

### 1.3 数据流转图

```
 用户指令
    ↓
[TopicBus] /brain/input/instruction
    ↓
┌────────────────────────────────────┐
│ Main Flow                          │
│                                    │
│  Instruction → Intent              │  ← [RAG] Semantic KB
│       ↓                            │
│  Intent → ConflictCheck            │  ← [Session] history_stack
│       ↓                            │
│  Intent → SafetyCheck              │  ← [RAG] Safety KB
│       ↓                            │
│  Intent → ActionSequence           │  ← [RAG] SOP KB
│       ↓                            │
└─────┬──────────────────────────────┘
      ↓
[ControllerPort] send_action_sequence
      ↓
[ActionBus] /controller/execute_action_sequence
      ↓
   执行器
      ↓
[TopicBus] /controller/feedback
      ↓
┌────────────────────────────────────┐
│ Monitor Flow (Async)               │
│  feedback → update brain_state     │
└────────────────────────────────────┘
      ↓
[EventLog] → HTTP/SSE → React UI
```

### 1.4 关键业务流程序列图

#### 1.4.1 正常执行流程 (Happy Path)

```
User    TopicBus    MainFlow(L1)  MainFlow(L2)  MainFlow(L3)  Controller
 │          │            │             │             │             │
 │─指令───→│            │             │             │             │
 │          │──Instruction→│            │             │             │
 │          │            │─entity_link─│             │             │
 │          │            │─intent────→ │             │             │
 │          │            │             │─conflict?───│             │
 │          │            │             │─safety? ────│             │
 │          │            │             │             │─plan────────│
 │          │            │             │             │─ActionSeq──→│
 │          │            │             │             │             │──执行
 │          │            │             │             │←feedback────│
 │          │            │             │             │─SUCCEEDED───│
 │          │            │             │             │─IDLE────────│
 │          │            │             │             │             │
```

#### 1.4.2 打断与重规划流程 (Interrupt Loop)

```
User  MonitorFlow  MainFlow(L3)  ReplanFlow(L4)  Controller
 │         │            │              │              │
 │         │            │─EXECUTING────│              │
 │─"停"──→│            │              │              │
 │         │─interrupt_flag=True──→   │              │
 │         │            │─PAUSED───────│              │
 │         │            │──────────────│─Snapshot────→│
 │         │            │              │←current_pose─│
 │         │            │              │─Cleanup──────│
 │         │            │              │─Stitcher─────│
 │         │            │              │  (LLM生成)   │
 │         │            │←new_ActionSeq│              │
 │         │            │─EXECUTING────│              │
 │         │            │──────────────│─execute─────→│
```

#### 1.4.3 澄清流程 (Clarification Loop)

```
User   MainFlow(L1)  MainFlow(L2)  ClarifyFlow   User
 │          │             │             │          │
 │─"把它"→│             │             │          │
 │          │─Intent──────│             │          │
 │          │  (target=?) │             │          │
 │          │             │─needs_clarify→         │
 │          │             │             │─generate_Q│
 │          │             │             │─PAUSED────│
 │          │             │             │─TTS───────→│
 │          │             │             │            │
 │←"哪个?"│             │             │            │
 │          │             │             │            │
 │─"蓝色的"────────────────────────────→│          │
 │          │             │←补全Intent───│          │
 │          │             │─continue─────│          │
```

#### 1.4.4 安全拦截流程 (Safety Halt)

```
User   MainFlow(L2)    SafetyFlow    EventLog    User
 │          │              │             │         │
 │─"扔掉"→│              │             │         │
 │          │─SafetyCheck──│             │         │
 │          │  (RAG查询)   │             │         │
 │          │─INVALID──────│             │         │
 │          │              │─log_event──→│         │
 │          │              │─TTS生成─────│         │
 │          │              │─PAUSED──────│         │
 │          │              │─"这是贵重物品"───────→│
```

### 1.5 状态机转换图

```
                    ┌──────────────────┐
         ┌─────────→│      IDLE        │←────────┐
         │          └────────┬─────────┘         │
         │                   │                    │
         │              new_intent                │
         │                   ↓                    │
         │          ┌──────────────────┐         │
         │          │    PLANNING      │         │
         │          └────────┬─────────┘         │
         │                   │                    │
         │           action_seq_ready         feedback
         │                   ↓               =SUCCEEDED
    ERROR│          ┌──────────────────┐         │
    (超时) │          │   EXECUTING      │─────────┘
         │          └────┬────┬────────┘
         │               │    │
         │     interrupt │    │ feedback=FAILED
         │      _flag    │    │
         │               ↓    ↓
         │          ┌──────────────────┐
         └──────────│     PAUSED       │
                    └──────┬───────────┘
                           │
                      user_confirm
                           │
                           ↓
                    ┌──────────────────┐
                    │      ERROR       │
                    └──────────────────┘
                           │
                      manual_reset
                           │
                           └─────→ IDLE
```

### 1.6 SharedStore内存布局图

```
SharedStore (dict)
│
├─ Global_State (dict)
│  ├─ brain_state: BrainState
│  │  ├─ status: BrainStatus (IDLE/PLANNING/EXECUTING/PAUSED/ERROR)
│  │  ├─ task_id: Optional[str]
│  │  ├─ current_node: Optional[str]
│  │  ├─ interrupt_flag: bool
│  │  └─ timestamp: float
│  │
│  ├─ interrupt_flag: bool
│  └─ interrupt_signal: Optional[str] ("HARD_STOP"/"OVERRIDE")
│
├─ Session_Context (dict)
│  ├─ history_stack: List[str] (设计中,未实现)
│  └─ current_entities: dict
│     └─ {"target": "object_id", "location": "xyz"}
│
├─ Physical_Snapshot (dict)
│  ├─ arm_pose: List[float]
│  ├─ grasped_object: Optional[str]
│  └─ safety_zone: str
│
├─ ports (dict)
│  ├─ controller: ControllerPort (发送动作序列)
│  ├─ topic_bus: TopicBus (订阅ROS2 topics)
│  ├─ action_bus: ActionBus (ROS2 actions)
│  ├─ event_log: EventLog (可观测性)
│  ├─ llm: Optional[LlmPort] (大模型)
│  ├─ safety_rag: SafetyRagPort (安全知识库)
│  ├─ sop_rag: SopRagPort (SOP知识库)
│  └─ semantic_rag: SemanticRagPort (语义库)
│
├─ current_instruction: Instruction
├─ current_intent: Intent
├─ current_action_sequence: ActionSequence
├─ latest_controller_feedback: ControllerFeedback
└─ audit_log: List[AuditEvent] (已废弃,改用EventLog)
```

### 1.7 ROS2通信拓扑图

```
┌─────────────────────────────────────────────────────────────┐
│                    Brain System (本系统)                     │
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │           PocketFlow Engine                           │  │
│  └────┬──────────────────────────────────────┬──────────┘  │
│       │ publish                               │ subscribe   │
│       ↓                                       ↓             │
│  ┌─────────────┐                        ┌─────────────┐    │
│  │ TopicBus    │                        │ ActionBus   │    │
│  │ (ROS2 Pub)  │                        │ (Action     │    │
│  └──────┬──────┘                        │  Client)    │    │
│         │                                └──────┬──────┘    │
└─────────┼───────────────────────────────────────┼───────────┘
          │                                       │
          │ /brain/state                          │ /controller/
          │ /brain/audit                          │  execute_action_sequence
          ↓                                       ↓
═══════════════════════════════════════════════════════════════
          ↑                                       ↑
          │ /brain/input/instruction              │ feedback
          │ /perception/world_snapshot            │ result
          │ /controller/feedback                  │
          │ /safety/events                        │
          │                                       │
┌─────────┼───────────────────────────────────────┼───────────┐
│  ┌──────┴──────┐                        ┌───────┴──────┐   │
│  │ TopicPub    │                        │ ActionServer │   │
│  │ (外部系统)   │                        │ (控制器)     │   │
│  └─────────────┘                        └──────────────┘   │
│                                                              │
│         Other ROS2 Nodes (感知/控制/语音/TTS)                │
└──────────────────────────────────────────────────────────────┘
```

**当前实现状态**:
- ✅ 使用`ActionBus`和`TopicBus`仿真实现(内存队列+调度器)
- ❌ 真实ROS2节点桥接尚未实现
- 📁 接口抽象层已定义: `brain/interfaces/controller_ports.py`

### 1.8 可观测性事件流图

```
┌─────────────────────────────────────────────────────────────┐
│                  Brain Node (各层级节点)                      │
│                                                               │
│  L1_IntentRefiner  L2_SafetyValidator  L3_Supervisor         │
│       │                    │                  │              │
│       │ emit_audit_event   │                  │              │
│       └────────────────────┴──────────────────┘              │
│                            ↓                                  │
│                    ┌──────────────┐                          │
│                    │  EventLog    │                          │
│                    │  (内存队列)   │                          │
│                    └───┬──────────┘                          │
│                        │                                      │
│                   ┌────┴────┐                                │
│                   │         │                                │
└───────────────────┼─────────┼────────────────────────────────┘
                    ↓         ↓
          ┌─────────────┐  ┌──────────────┐
          │ JSONL File  │  │ HTTP Server  │
          │ (持久化)     │  │ (SSE Stream) │
          └─────────────┘  └──────┬───────┘
                                  │
                                  ↓ SSE
                         ┌─────────────────┐
                         │   React UI      │
                         │  (ReactFlow)    │
                         │                 │
                         │  ┌───────────┐  │
                         │  │Workflow图 │  │
                         │  ├───────────┤  │
                         │  │事件时间轴 │  │
                         │  └───────────┘  │
                         └─────────────────┘
```

**文件路径**:
- EventLog实现: `brain/observability/event_log.py`
- HTTP服务: `brain/observability/http_server.py`
- 事件发射器: `brain/observability/emit.py`
- React UI: `ui/src/`

---

## 2. 核心组件清单

### 2.1 Flows (流程编排)

| Flow名称 | 文件路径 | 作用 | 入口节点 | 状态 |
|---------|---------|------|---------|------|
| **MainFlow** | `brain/flows/main_flow.py` | L1→L2→L3主控制流 | EntityLinkerNode | ✅已实现 |
| **MonitorFlow** | `brain/flows/monitor_flow.py` | 异步监控指令与反馈 | MonitorInstructionNode | ✅已实现 |
| **ClarificationFlow** | `brain/flows/clarification_flow.py` | 澄清流程(L2触发) | ClarificationNode | 🟡部分实现 |
| **SafetyFlow** | `brain/flows/safety_flow.py` | 安全中止流程 | SafetyHaltNode | 🟡部分实现 |
| **ReplanFlow** | `brain/flows/replan_flow.py` | L4重规划流程 | SnapshotNode | ⚠️仅骨架 |

**MainFlow节点串联**:
```python
entity_linker >> intent_refiner >> conflict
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

### 2.2 Nodes (处理节点)

#### L1层节点

| 节点名称 | 文件路径 | 职责 | 输入(prep) | 输出(post) | 状态 |
|---------|---------|------|-----------|-----------|------|
| **EntityLinkerNode** | `brain/nodes/l1/entity_linker.py` | 实体对齐(指代消解) | `current_instruction` | `Session_Context.current_entities` | ⚠️Stub(正则匹配) |
| **IntentRefinerNode** | `brain/nodes/l1/intent_refiner.py` | 意图精炼+槽位补全 | `current_instruction`, `current_entities`, `llm` | `current_intent` | 🟡部分实现 |

#### L2层节点

| 节点名称 | 文件路径 | 职责 | 输入(prep) | 输出(post) | 路由标签 | 状态 |
|---------|---------|------|-----------|-----------|---------|------|
| **ConflictAnalyzerNode** | `brain/nodes/l2/conflict_analyzer.py` | 冲突检测(新旧指令) | `current_intent`, `brain_state` | `interrupt_flag`(if override) | `clarify/override/default` | ⚠️Stub |
| **SafetyValidatorNode** | `brain/nodes/l2/safety_validator.py` | 安全规则校验 | `current_intent`, `safety_rag` | - | `clarify/invalid/default` | ⚠️Stub |

#### L3层节点

| 节点名称 | 文件路径 | 职责 | 输入(prep) | 输出(post) | 路由标签 | 状态 |
|---------|---------|------|-----------|-----------|---------|------|
| **SupervisorFSMNode** | `brain/nodes/l3/supervisor_fsm.py` | 任务生命周期状态机 | `brain_state`, `intent`, `interrupt_flag`, `feedback` | `brain_state`, `current_action_sequence` | `execute/default` | ✅已实现 |
| **ExecutorNode** | `brain/nodes/l3/executor.py` | 发送ActionSequence到控制器 | `current_action_sequence`, `controller_port` | - | - | ✅已实现 |
| **FeedbackHandlerNode** | `brain/nodes/l3/feedback_handler.py` | 处理控制器异步反馈 | `latest_controller_feedback` | `brain_state` | - | ✅已实现 |

#### L4层节点 (未完成集成)

| 节点名称 | 文件路径 | 职责 | 状态 |
|---------|---------|------|------|
| **SnapshotNode** | `brain/nodes/l4/snapshot_node.py` | VLM视觉状态快照 | ❌文件存在但未集成 |
| **ResidualCleanupNode** | `brain/nodes/l4/residual_cleanup.py` | 撤销代价计算 | ❌文件存在但未集成 |
| **StitcherNode** | `brain/nodes/l4/stitcher.py` | 动作序列缝合(LLM) | ❌文件存在但未集成 |

### 2.3 Schemas (数据模型)

#### 输入模型

```python
# brain/schemas/instruction.py
class Instruction(BaseModel):
    type: InstructionType  # VOICE | TEXT
    content: str
    timestamp: float
    session_id: str
    source: Optional[str]     # 新增字段(未充分使用)
    confidence: Optional[float]  # 新增字段(未充分使用)

class Intent(BaseModel):
    intent_type: str  # "fetch_object", "open_door", "stop"
    slots: Dict[str, Any]
    confidence: float
    needs_clarification: bool
```

#### 状态模型

```python
# brain/schemas/state.py
class BrainStatus(str, Enum):
    IDLE = "IDLE"
    PLANNING = "PLANNING"
    EXECUTING = "EXECUTING"
    PAUSED = "PAUSED"
    ERROR = "ERROR"

class BrainState(BaseModel):
    status: BrainStatus
    task_id: Optional[str]
    current_node: Optional[str]
    interrupt_flag: bool
    timestamp: float
```

#### 动作模型

```python
# brain/schemas/actions.py
class PrimitiveType(str, Enum):
    STOP_MOVE = "STOP_MOVE"
    MOVE_TO = "MOVE_TO"
    OPEN_GRIPPER = "OPEN_GRIPPER"
    CLOSE_GRIPPER = "CLOSE_GRIPPER"
    ROTATE_ARM = "ROTATE_ARM"

class ActionSequence(BaseModel):
    task_id: str
    priority: Priority  # LOW/NORMAL/HIGH/CRITICAL
    primitives: List[ActionPrimitive]
    metadata: Dict[str, Any]

class ControllerFeedback(BaseModel):
    task_id: str
    status: FeedbackStatus  # RUNNING/SUCCEEDED/FAILED/CANCELED
    progress: float  # 0.0 to 1.0
    error_code: Optional[str]
    message: Optional[str]
```

#### 事件模型

```python
# brain/schemas/state.py
class EventType(str, Enum):
    INPUT = "INPUT"
    DECISION = "DECISION"
    RAG_HIT = "RAG_HIT"
    ACTION_SENT = "ACTION_SENT"
    FEEDBACK = "FEEDBACK"
    ERROR = "ERROR"
    WORKFLOW_SNAPSHOT = "WORKFLOW_SNAPSHOT"
    NODE_STATE = "NODE_STATE"
    WORKFLOW_ADJUSTMENT = "WORKFLOW_ADJUSTMENT"
    METRIC = "METRIC"

class AuditEvent(BaseModel):
    event_type: EventType
    payload: Dict[str, Any]
    timestamp: float
    session_id: str
    task_id: Optional[str]
```

### 2.4 Ports (接口抽象)

#### ControllerPort

```python
# brain/interfaces/controller_ports.py
class ControllerPort(ABC):
    @abstractmethod
    def send_action_sequence(self, seq: ActionSequence) -> str:
        """Send action sequence, returns goal_id"""
        pass

    @abstractmethod
    def cancel(self, task_id: str) -> None:
        """Cancel ongoing task"""
        pass

# 当前实现
class Ros2SimControllerPort(ControllerPort):
    """ROS2仿真实现(基于ActionBus)"""
    pass

# 未来实现
class Ros2RealControllerPort(ControllerPort):
    """真实ROS2 Action Client"""
    pass
```

#### RagPort

```python
# brain/knowledge/rag_ports.py
class RagPort(ABC):
    @abstractmethod
    def query(self, query_text: str, top_k: int = 3) -> List[RagHit]:
        pass

class SopRagPort(RagPort):
    """SOP知识库接口"""
    pass

class SafetyRagPort(RagPort):
    """安全规则知识库接口"""
    pass

class SemanticRagPort(RagPort):
    """语义映射知识库接口"""
    pass
```

**当前实现状态**:
- ✅ 接口定义完整
- ⚠️ `brain/knowledge/rag_stub.py`中所有实现返回空列表
- ❌ 真实向量数据库RAG未集成

#### LlmPort

```python
# brain/llm/ports.py
class LlmPort(ABC):
    @abstractmethod
    def chat(self, messages: List[ChatMessage], temperature: float = 0.7) -> ChatResponse:
        pass

# 当前实现
class QwenChatClient(LlmPort):
    """Qwen大模型客户端"""
    # 文件: brain/llm/qwen_client.py
    pass
```

---

## 3. PocketFlow执行机制详解

### 3.1 节点执行三阶段模型

```
┌─────────────────────────────────────────────────────────────┐
│                    Node执行三阶段模型                          │
│                                                               │
│  ┌──────────┐      ┌──────────┐      ┌──────────┐          │
│  │   prep   │ ───→ │   exec   │ ───→ │   post   │          │
│  └──────────┘      └──────────┘      └──────────┘          │
│       │                  │                  │                │
│       ↓                  ↓                  ↓                │
│  从shared读取        纯函数计算         写回shared          │
│  提取依赖数据        处理业务逻辑       更新状态             │
│                                          返回路由标签         │
└─────────────────────────────────────────────────────────────┘
```

**示例: IntentRefinerNode**

```python
class IntentRefinerNode(Node):
    def prep(self, shared):
        """Phase 1: 提取依赖数据"""
        instruction = shared.get("current_instruction")
        entities = shared.get("Session_Context", {}).get("current_entities", {})
        llm = shared.get("ports", {}).get("llm")
        return (instruction, entities, llm)

    def exec(self, inputs):
        """Phase 2: 纯函数业务逻辑"""
        instruction, entities, llm = inputs

        # 规则匹配
        intent_type = self._match_intent_type(instruction.content)

        # LLM降级
        if llm and intent_type == "unknown":
            intent = self._llm_refine_intent(llm, instruction.content, entities)
            return intent

        return Intent(intent_type=intent_type, slots=entities, confidence=0.9)

    def post(self, shared, prep_res, exec_res):
        """Phase 3: 写回shared,发射事件"""
        shared["current_intent"] = exec_res
        emit_audit_event(shared, AuditEvent(...))
        return "default"  # 路由标签
```

### 3.2 Flow路由与分支决策

```
                        Main Flow Entry
                              │
                              ↓
                    ┌─────────────────┐
                    │ EntityLinkerNode│
                    └────────┬────────┘
                             ↓
                    ┌─────────────────┐
                    │IntentRefinerNode│
                    └────────┬────────┘
                             ↓
                    ┌──────────────────┐
                    │ConflictAnalyzer  │
                    └────┬────┬────┬───┘
                         │    │    │
          ┌──────────────┘    │    └──────────────┐
          ↓                   ↓                    ↓
    "clarify"            "override"           "default"
          │                   │                    │
          ↓                   ↓                    ↓
┌──────────────────┐  ┌────────────────┐  ┌──────────────────┐
│ClarificationFlow │  │Set interrupt   │  │SafetyValidator   │
│                  │  │_flag=True      │  └────┬────┬────┬───┘
│  ┌────────────┐  │  │   ↓            │       │    │    │
│  │Generate    │  │  │ReplanFlow(L4)  │  "clarify" │ "invalid"
│  │Question    │  │  └────────────────┘       │  "default"
│  ├────────────┤  │                           │    │    │
│  │TTS Output  │  │                           │    ↓    ↓
│  ├────────────┤  │                           │  Safety Clarify
│  │PAUSED State│  │                           │  Flow   Flow
│  ├────────────┤  │                           │    │    │
│  │Wait Input  │  │                           ↓    ↓    ↓
│  └────────────┘  │                      ┌──────────────────┐
└──────────────────┘                      │SupervisorFSM     │
                                          └────┬────┬────────┘
                                               │    │
                                          "execute" "default"
                                               ↓    ↓
                                          ┌──────────────────┐
                                          │ExecutorNode      │
                                          └────────┬─────────┘
                                                   ↓
                                          ┌──────────────────┐
                                          │FeedbackHandler   │
                                          └──────────────────┘
```

**路由实现机制**:
- 节点`post()`返回字符串标签: `"default"`, `"clarify"`, `"execute"`, etc.
- Flow中使用`>>`连接默认路径, 使用`- "label" >>`连接条件路径
- 示例: `conflict - "clarify" >> clarification_flow`

### 3.3 Monitor Flow异步执行模型

```
┌─────────────────────────────────────────────────────────────┐
│                    Main Flow (同步主线程)                      │
│                                                               │
│  EntityLinker → IntentRefiner → ConflictAnalyzer → ...      │
│                                                               │
│  执行时间: ████████████████████ (阻塞式顺序执行)              │
└─────────────────────────────────────────────────────────────┘

┌─────────────────────────────────────────────────────────────┐
│                   Monitor Flow (异步线程)                      │
│                                                               │
│  while True:                                                  │
│    ┌─────────────────────────────────────────────┐          │
│    │ MonitorInstructionNode                      │          │
│    │   ↓                                         │          │
│    │ msg = topic_bus.take("/brain/input/...")   │          │
│    │   ↓                                         │          │
│    │ if "停" in msg.content:                    │          │
│    │     shared["interrupt_flag"] = True         │          │
│    └─────────────────────────────────────────────┘          │
│         ↓                                                     │
│    ┌─────────────────────────────────────────────┐          │
│    │ MonitorControllerFeedbackNode               │          │
│    │   ↓                                         │          │
│    │ feedback = topic_bus.take("/controller/...") │         │
│    │   ↓                                         │          │
│    │ shared["latest_controller_feedback"] = fb   │          │
│    └─────────────────────────────────────────────┘          │
│         ↓                                                     │
│    await asyncio.sleep(0.01)  # 10ms轮询                    │
│                                                               │
│  执行时间: ░░░░░░░░░░░░░░░░░░░░ (非阻塞持续运行)             │
└─────────────────────────────────────────────────────────────┘

         Main Flow读取 interrupt_flag
                  ↓
         检测到True → 触发状态转换
```

**关键代码**:
```python
# brain/flows/monitor_flow.py
class MonitorInstructionNode(AsyncNode):
    async def exec_async(self, topic_bus):
        if topic_bus is None:
            return None
        return topic_bus.take("/brain/input/instruction")

    async def post_async(self, shared, prep_res, exec_res):
        msg = exec_res
        if "停" in getattr(msg, "content", ""):
            shared.setdefault("Global_State", {})["interrupt_flag"] = True
            shared.setdefault("Global_State", {})["interrupt_signal"] = "HARD_STOP"
        return "default"
```

---

## 4. 关键技术子系统

### 4.1 RAG知识库子系统

```
┌─────────────────────────────────────────────────────────────┐
│                     节点发起RAG查询                           │
│                (SafetyValidator / EntityLinker)              │
└──────────────────────────┬──────────────────────────────────┘
                           ↓
              ┌────────────────────────┐
              │ RagPort.query(keyword) │
              └────────────┬───────────┘
                           ↓
         ┌─────────────────┴─────────────────┐
         │                                   │
         ↓ 当前实现(stub)                    ↓ 未来实现
┌──────────────────┐              ┌──────────────────────┐
│ rag_stub.py      │              │ Vector DB RAG        │
│                  │              │                      │
│ def query(...):  │              │ 1. Embedding查询词   │
│   return []      │              │ 2. 向量相似度搜索    │
│                  │              │ 3. 返回Top-K文档     │
│ (空列表)         │              │ 4. 带score和metadata │
└────────┬─────────┘              └──────────┬───────────┘
         │                                   │
         └─────────────────┬─────────────────┘
                           ↓
              ┌────────────────────────┐
              │ List[RagHit]           │
              │ ┌────────────────────┐ │
              │ │ RagHit             │ │
              │ │ - doc_id: str      │ │
              │ │ - content: str     │ │
              │ │ - score: float     │ │
              │ │ - metadata: dict   │ │
              │ └────────────────────┘ │
              └────────────┬───────────┘
                           ↓
              ┌────────────────────────┐
              │ 节点使用RAG结果        │
              │ - 安全规则判断         │
              │ - 实体ID对齐           │
              │ - SOP序列生成          │
              └────────────────────────┘
```

**数据模型**:
```python
# brain/knowledge/rag_ports.py
class RagHit(BaseModel):
    doc_id: str
    content: str
    score: float
    metadata: Dict[str, Any]
```

**知识库类型**:
| RAG类型 | 用途 | 查询场景 | 实现状态 |
|--------|------|---------|---------|
| KB_SOP | 标准作业程序 | SupervisorFSM生成ActionSequence时 | ⚠️Stub |
| KB_Safety | 安全红线规则 | SafetyValidator校验时 | ⚠️Stub |
| KB_Semantic | 语义映射库 | EntityLinker实体对齐时 | ⚠️Stub |
| KB_Ontology | 物理常识库 | (设计中,未定义接口) | ❌未实现 |

### 4.2 LLM集成子系统

```
┌─────────────────────────────────────────────────────────────┐
│                    LlmPort (抽象接口)                         │
│                                                               │
│  class LlmPort(ABC):                                         │
│    @abstractmethod                                           │
│    def chat(messages: List[ChatMessage]) -> ChatResponse     │
└───────────────────────┬─────────────────────────────────────┘
                        │
        ┌───────────────┼───────────────┐
        ↓               ↓               ↓
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│ QwenClient   │ │ OpenAIClient │ │ StubLlm      │
│              │ │              │ │              │
│ - API Key    │ │ - API Key    │ │ - 返回固定   │
│ - Model      │ │ - Model      │ │   JSON模板   │
│ - Base URL   │ │ - Endpoint   │ │ - 用于测试   │
└──────┬───────┘ └──────┬───────┘ └──────┬───────┘
       │                │                │
       └────────────────┴────────────────┘
                        │
                        ↓
        ┌───────────────────────────────┐
        │  SharedStore["ports"]["llm"]  │
        └───────────────┬───────────────┘
                        │
        ┌───────────────┼───────────────┐
        ↓               ↓               ↓
┌──────────────┐ ┌──────────────┐ ┌──────────────┐
│IntentRefiner │ │StitcherNode  │ │ClarifyFlow   │
│              │ │              │ │              │
│意图不明时    │ │序列缝合时    │ │话术生成时    │
│调用LLM精炼   │ │调用LLM生成   │ │调用LLM生成   │
└──────────────┘ └──────────────┘ └──────────────┘
```

**当前实现**:
- ✅ QwenChatClient实现完整 (`brain/llm/qwen_client.py`)
- ✅ IntentRefinerNode中可选调用LLM
- ❌ StitcherNode与ClarifyFlow中LLM集成未完成

**LLM调用示例**:
```python
# brain/nodes/l1/intent_refiner.py
def _llm_refine_intent(self, llm: LlmPort, instruction_text: str, entities: dict):
    sys = "你是一个机器人上层任务规划系统的意图解析器。请把用户指令解析为严格JSON..."
    user = f"指令：{instruction_text}\n已有实体抽取：{json.dumps(entities, ensure_ascii=False)}"

    res = llm.chat([
        ChatMessage(role="system", content=sys),
        ChatMessage(role="user", content=user)
    ], temperature=0.2)

    data = json.loads(res.content.strip())
    return Intent(**data)
```

### 4.3 ActionSequence生成与执行

```
┌──────────────────────────────────────────────────────────────┐
│                    Intent (L1输出)                            │
│  {                                                            │
│    "intent_type": "fetch_object",                            │
│    "slots": {"target": "blue_box", "location": "table"},     │
│    "confidence": 0.95                                        │
│  }                                                            │
└────────────────────────┬─────────────────────────────────────┘
                         ↓
┌──────────────────────────────────────────────────────────────┐
│            SupervisorFSM._generate_action_sequence           │
│                                                               │
│  当前实现: 模板映射                                           │
│  ┌────────────────────────────────────────────────────┐     │
│  │ if intent_type == "fetch_object":                  │     │
│  │   primitives = [                                   │     │
│  │     MOVE_TO(x, y, z),                              │     │
│  │     OPEN_GRIPPER(width),                           │     │
│  │     CLOSE_GRIPPER(force)                           │     │
│  │   ]                                                 │     │
│  └────────────────────────────────────────────────────┘     │
│                                                               │
│  未来实现: RAG + LLM                                          │
│  ┌────────────────────────────────────────────────────┐     │
│  │ sop_hits = sop_rag.query(intent_type)              │     │
│  │ if sop_hits:                                       │     │
│  │   primitives = parse_sop(sop_hits[0])             │     │
│  │ else:                                              │     │
│  │   primitives = llm.generate_sequence(intent)      │     │
│  └────────────────────────────────────────────────────┘     │
└────────────────────────┬─────────────────────────────────────┘
                         ↓
┌──────────────────────────────────────────────────────────────┐
│                   ActionSequence (L3输出)                     │
│  {                                                            │
│    "task_id": "task_a1b2c3d4",                               │
│    "priority": "NORMAL",                                     │
│    "primitives": [                                           │
│      {"primitive": "MOVE_TO", "params": {...}},              │
│      {"primitive": "OPEN_GRIPPER", "params": {...}},         │
│      {"primitive": "CLOSE_GRIPPER", "params": {...}}         │
│    ]                                                          │
│  }                                                            │
└────────────────────────┬─────────────────────────────────────┘
                         ↓
┌──────────────────────────────────────────────────────────────┐
│                   ExecutorNode.run()                          │
│                                                               │
│  controller_port = shared["ports"]["controller"]             │
│  goal_id = controller_port.send_action_sequence(action_seq)  │
└────────────────────────┬─────────────────────────────────────┘
                         ↓
┌──────────────────────────────────────────────────────────────┐
│              Ros2SimControllerPort (当前)                     │
│                                                               │
│  action_bus.send_goal(                                       │
│    "/controller/execute_action_sequence",                    │
│    action_seq.model_dump()                                   │
│  )                                                            │
└────────────────────────┬─────────────────────────────────────┘
                         ↓
                  ┌─────────────┐
                  │  Controller  │
                  │  (执行器)    │
                  └──────┬──────┘
                         ↓
                  发送feedback/result
```

**代码路径**:
- 序列生成: `brain/nodes/l3/supervisor_fsm.py::_generate_action_sequence()`
- 动作发送: `brain/nodes/l3/executor.py`
- 控制器端口: `brain/interfaces/controller_ports.py`

### 4.4 可观测性事件类型分类

```
┌─────────────────────────────────────────────────────────────┐
│                    EventType枚举                              │
└─────────────────────────────────────────────────────────────┘
                           │
        ┌──────────────────┼──────────────────┐
        ↓                  ↓                  ↓
┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│ 输入事件      │  │ 处理事件      │  │ 输出事件      │
└──────────────┘  └──────────────┘  └──────────────┘
      │                  │                  │
      ↓                  ↓                  ↓
  INPUT            DECISION           ACTION_SENT
                   RAG_HIT            FEEDBACK
                   NODE_STATE

        ┌──────────────────┼──────────────────┐
        ↓                  ↓                  ↓
┌──────────────┐  ┌──────────────┐  ┌──────────────┐
│ 系统事件      │  │ 异常事件      │  │ 元事件        │
└──────────────┘  └──────────────┘  └──────────────┘
      │                  │                  │
      ↓                  ↓                  ↓
WORKFLOW_SNAPSHOT   ERROR            METRIC
WORKFLOW_ADJUSTMENT
```

**示例事件流 (按时间轴)**:
```
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
t0: INPUT          用户指令 "拿蓝色盒子"
t1: DECISION       L1生成Intent {type: fetch_object, ...}
t2: RAG_HIT        安全库查询 [rule_102: 重量限制]
t3: DECISION       L2判断通过
t4: DECISION       L3生成ActionSequence
t5: ACTION_SENT    发送到Controller
t6: FEEDBACK       Controller反馈 {status: RUNNING, progress: 0.3}
t7: FEEDBACK       Controller反馈 {status: RUNNING, progress: 0.7}
t8: FEEDBACK       Controller反馈 {status: SUCCEEDED, progress: 1.0}
t9: NODE_STATE     BrainState更新 {status: IDLE}
━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━━
```

**EventLog API**:
```python
# brain/observability/event_log.py
class InMemoryEventLog:
    def append(self, type: str, session_id: str, timestamp: float, data: dict)
    def query(self, session_id: str = None, since_seq: int = 0) -> List[dict]
    def wait_for_new(self, since_seq: int, timeout: float = 30.0) -> List[dict]
```

---

## 5. 系统部署与运行

### 5.1 开发/测试环境部署

```
┌─────────────────────────────────────────────────────────────┐
│                    开发/测试环境部署                          │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Terminal 1: Brain System                            │  │
│  │  $ source .env                                        │  │
│  │  $ python brain/app/run_sim.py                       │  │
│  │                                                       │  │
│  │  [启动] PocketFlow Engine                            │  │
│  │  [启动] SimClock, ActionBus, TopicBus                │  │
│  │  [启动] EventLog + HTTP Server (8000)                │  │
│  └──────────────────────────────────────────────────────┘  │
│                           ↕                                  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Terminal 2: React UI (可选)                         │  │
│  │  $ cd ui                                              │  │
│  │  $ npm run dev                                        │  │
│  │                                                       │  │
│  │  [监听] http://localhost:5173                        │  │
│  │  [连接] http://localhost:8000/events/stream (SSE)    │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

**环境变量配置** (`.env`):
```bash
# 场景指令
SCENARIO_INSTRUCTION="拿那个蓝色盒子给我"

# 可观测性
OBS_HTTP_ENABLE=1
OBS_HTTP_HOST=127.0.0.1
OBS_HTTP_PORT=8000
OBS_PERSIST_PATH=docs/obs-events.jsonl
OBS_BLOCK=1  # 保持进程运行

# LLM配置(可选)
LLM_PROVIDER=qwen
QWEN_API_KEY=your_api_key
QWEN_BASE_URL=https://dashscope.aliyuncs.com/compatible-mode/v1
QWEN_MODEL=qwen-plus
```

### 5.2 生产环境部署 (未来)

```
┌─────────────────────────────────────────────────────────────┐
│                    生产环境部署 (未来)                        │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  ROS2 Launch File                                     │  │
│  │  $ ros2 launch brain_bringup brain.launch.py         │  │
│  │                                                       │  │
│  │  Node 1: brain_node (主程序)                         │  │
│  │    - PocketFlow Engine                               │  │
│  │    - ROS2 Topic Subscribers                          │  │
│  │    - ROS2 Action Client                              │  │
│  │                                                       │  │
│  │  Node 2: observability_node                          │  │
│  │    - EventLog持久化                                  │  │
│  │    - 指标收集                                        │  │
│  │                                                       │  │
│  │  Node 3: rag_service_node                            │  │
│  │    - Vector DB连接                                   │  │
│  │    - ROS2 Service Server                             │  │
│  └──────────────────────────────────────────────────────┘  │
│                           ↕                                  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  ROS2 Topics/Actions (DDS通信)                       │  │
│  └──────────────────────────────────────────────────────┘  │
│                           ↕                                  │
│  ┌──────────────────────────────────────────────────────┐  │
│  │  Controller/Perception/TTS 等其他ROS2节点            │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                               │
└─────────────────────────────────────────────────────────────┘
```

### 5.3 启动流程

**当前启动流程** (`brain/app/run_sim.py`):
1. 加载环境变量 (`load_dotenv()`)
2. 初始化仿真基础设施:
   - SimClock (仿真时钟)
   - SimScheduler (事件调度器)
   - TopicBus (topic订阅/发布)
   - ActionBus (action客户端)
3. 注册假控制器 (fake_controller)
4. 初始化SharedStore:
   - `Global_State.brain_state = IDLE`
   - `ports` (controller/topic_bus/rags/llm)
5. 初始化可观测性:
   - EventLog (内存+JSONL持久化)
   - HTTP Server (可选,端口8000)
6. 发送初始指令到TopicBus
7. 发送workflow_snapshot (静态图)
8. 创建并运行Main Flow
9. 运行调度器直到空闲
10. 阻塞等待 (如果OBS_BLOCK=1)

### 5.4 模块依赖关系

```
                          ┌─────────────┐
                          │  run_sim.py │
                          │  (入口程序)  │
                          └──────┬──────┘
                                 │
                 ┌───────────────┼───────────────┐
                 ↓               ↓               ↓
        ┌────────────┐  ┌────────────┐  ┌────────────┐
        │ main_flow  │  │monitor_flow│  │replan_flow │
        └──────┬─────┘  └──────┬─────┘  └──────┬─────┘
               │                │                │
       ┌───────┼────────┐       │        ┌───────┼───────┐
       ↓       ↓        ↓       ↓        ↓       ↓       ↓
   ┌────┐  ┌────┐  ┌────┐  ┌────┐  ┌────┐  ┌────┐  ┌────┐
   │L1  │  │L2  │  │L3  │  │L3  │  │L4  │  │L4  │  │L4  │
   │节点│  │节点│  │节点│  │节点│  │节点│  │节点│  │节点│
   └─┬──┘  └─┬──┘  └─┬──┘  └─┬──┘  └─┬──┘  └─┬──┘  └─┬──┘
     │       │       │       │       │       │       │
     └───────┴───────┴───────┴───────┴───────┴───────┘
                            ↓
              ┌─────────────────────────────┐
              │       依赖的基础模块          │
              ├─────────────────────────────┤
              │ schemas (数据模型)           │
              │   - Instruction             │
              │   - Intent                  │
              │   - BrainState              │
              │   - ActionSequence          │
              │   - AuditEvent              │
              ├─────────────────────────────┤
              │ interfaces (端口抽象)        │
              │   - ControllerPort          │
              │   - RagPort系列             │
              │   - LlmPort                 │
              ├─────────────────────────────┤
              │ knowledge (知识库)           │
              │   - rag_stub                │
              │   - rag_ports               │
              ├─────────────────────────────┤
              │ llm (大模型)                 │
              │   - QwenChatClient          │
              ├─────────────────────────────┤
              │ observability (可观测)       │
              │   - EventLog                │
              │   - emit helpers            │
              │   - http_server             │
              ├─────────────────────────────┤
              │ store (状态管理)             │
              │   - SharedStore             │
              ├─────────────────────────────┤
              │ config (配置)                │
              │   - env loader              │
              └─────────────────────────────┘
                            ↓
              ┌─────────────────────────────┐
              │     第三方依赖               │
              ├─────────────────────────────┤
              │ pocketflow                  │
              │ pydantic                    │
              │ httpx / requests (LLM)      │
              │ uvicorn (HTTP Server)       │
              └─────────────────────────────┘
```

---

## 6. 错误处理与恢复

### 6.1 错误恢复策略

```
                    错误发生
                       │
        ┌──────────────┼──────────────┐
        ↓              ↓              ↓
  ┌──────────┐  ┌──────────┐  ┌──────────┐
  │LLM超时   │  │RAG查询失败│  │控制器异常 │
  └────┬─────┘  └────┬─────┘  └────┬─────┘
       │             │             │
       ↓             ↓             ↓
  ┌──────────────────────────────────────┐
  │        捕获异常并分类                 │
  └──────────────┬───────────────────────┘
                 │
     ┌───────────┼───────────┐
     ↓           ↓           ↓
┌─────────┐ ┌─────────┐ ┌─────────┐
│可恢复   │ │可降级   │ │致命错误  │
└────┬────┘ └────┬────┘ └────┬────┘
     │           │           │
     ↓           ↓           ↓
┌─────────────────────────────────────┐
│ 恢复策略                             │
│                                      │
│ 可恢复:                              │
│   - 重试(指数退避)                   │
│   - 写ERROR状态到SharedStore         │
│   - 等待人工/新指令                  │
│                                      │
│ 可降级:                              │
│   - LLM失败→使用规则模板             │
│   - RAG失败→使用默认规则             │
│   - 记录降级事件到EventLog           │
│                                      │
│ 致命错误:                            │
│   - 设置brain_state=ERROR            │
│   - 发送EMERGENCY_STOP到控制器       │
│   - 记录完整调用栈                   │
│   - 触发告警                         │
└─────────────────────────────────────┘
```

### 6.2 状态恢复机制 (未完成实现)

**设计目标**:
- 从PAUSED/ERROR状态恢复
- 保存resume_point用于断点续传
- 支持部分rollback

**当前缺失**:
- ❌ resume_point字段保存
- ❌ 恢复流程逻辑
- ❌ 回滚机制

---

## 7. 性能监控指标 (设计)

```
┌─────────────────────────────────────────────────────────────┐
│               Brain System监控仪表盘                          │
├─────────────────────────────────────────────────────────────┤
│                                                               │
│  ┌─────────────────┐  ┌─────────────────┐                   │
│  │ 系统状态         │  │ 任务统计         │                   │
│  │ ● EXECUTING     │  │ 成功: 142        │                   │
│  │   task_abc123   │  │ 失败: 3          │                   │
│  │   进度: 67%     │  │ 进行中: 1        │                   │
│  └─────────────────┘  └─────────────────┘                   │
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ 端到端延迟 (P50/P95/P99)                              │  │
│  │ ────────────────────────────────────────────────────  │  │
│  │ 指令→Intent:      120ms / 250ms / 450ms              │  │
│  │ Intent→Action:    80ms  / 180ms / 320ms              │  │
│  │ Action→Feedback:  1.2s  / 2.5s  / 4.8s               │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ 组件调用频率 (最近1小时)                              │  │
│  │ ────────────────────────────────────────────────────  │  │
│  │ IntentRefiner:    ████████████████░░  87次            │  │
│  │ SafetyValidator:  ████████████████░░  87次            │  │
│  │ LLM调用:          ████░░░░░░░░░░░░░  12次            │  │
│  │ RAG查询:          ██████████░░░░░░░  45次            │  │
│  └──────────────────────────────────────────────────────┘  │
│                                                               │
│  ┌──────────────────────────────────────────────────────┐  │
│  │ 错误率 (最近24小时)                                   │  │
│  │ ────────────────────────────────────────────────────  │  │
│  │ LLM超时:          █░░░░░░░░░░░░░░░  1.2%             │  │
│  │ 安全拒绝:         ███░░░░░░░░░░░░░  3.5%             │  │
│  │ 控制器失败:       ░░░░░░░░░░░░░░░░  0.3%             │  │
│  └──────────────────────────────────────────────────────┘  │
└─────────────────────────────────────────────────────────────┘
```

**关键指标** (待实现):
- 任务成功率 (按intent_type分类)
- 打断响应延迟 (P50/P95/P99)
- LLM/RAG调用延迟与成功率
- 内存/CPU使用率

---

## 8. 测试场景覆盖矩阵

```
┌─────────────────────────────────────────────────────────────┐
│              测试场景 vs 系统组件覆盖矩阵                      │
├─────────────┬────┬────┬────┬────┬────┬────┬────┬────┬────┤
│   场景/组件  │ L1 │ L2 │ L3 │ L4 │Mon │RAG │LLM │ROS │UI  │
├─────────────┼────┼────┼────┼────┼────┼────┼────┼────┼────┤
│正常执行      │ ✅ │ ✅ │ ✅ │    │    │    │    │ ✅ │ ✅ │
│打断重规划    │ ✅ │ ✅ │ ✅ │ ❌ │ ✅ │    │    │ ✅ │    │
│澄清回路      │ ✅ │ ✅ │ ✅ │    │    │    │ ⚠️ │    │ ✅ │
│安全拒绝      │    │ ✅ │ ✅ │    │    │ ⚠️ │    │    │ ✅ │
│LLM意图精炼   │ ✅ │    │    │    │    │    │ ⚠️ │    │    │
│反馈状态更新  │    │    │ ✅ │    │ ✅ │    │    │ ✅ │ ✅ │
│历史栈补全    │ ❌ │    │    │    │    │    │    │    │    │
│SOP动态生成   │    │    │ ❌ │    │    │ ❌ │ ❌ │    │    │
│物理缝合      │    │    │    │ ❌ │    │    │ ❌ │    │    │
├─────────────┼────┼────┼────┼────┼────┼────┼────┼────┼────┤
│ 图例         │ ✅=已测试  ⚠️=部分测试  ❌=未测试            │
└─────────────┴────┴────┴────┴────┴────┴────┴────┴────┴────┘
```

**测试文件映射**:
- `tests/scenarios/tests/test_system_validation.py` - 集成场景测试
- `tests/test_monitor_mechanism.py` - Monitor Flow测试
- `tests/test_qwen_client.py` - LLM集成测试
- `tests/test_env_loader.py` - 配置加载测试

---

## 9. 关键文件索引

### 9.1 核心流程

| 文件路径 | 说明 |
|---------|------|
| `brain/app/run_sim.py` | 主入口程序 |
| `brain/flows/main_flow.py` | 主控制流定义 |
| `brain/flows/monitor_flow.py` | 异步监控流 |
| `brain/flows/clarification_flow.py` | 澄清流 |
| `brain/flows/safety_flow.py` | 安全中止流 |
| `brain/flows/replan_flow.py` | 重规划流(未完成) |

### 9.2 节点实现

| 层级 | 文件路径 |
|------|---------|
| L1 | `brain/nodes/l1/entity_linker.py` |
| L1 | `brain/nodes/l1/intent_refiner.py` |
| L2 | `brain/nodes/l2/conflict_analyzer.py` |
| L2 | `brain/nodes/l2/safety_validator.py` |
| L3 | `brain/nodes/l3/supervisor_fsm.py` |
| L3 | `brain/nodes/l3/executor.py` |
| L3 | `brain/nodes/l3/feedback_handler.py` |
| L4 | `brain/nodes/l4/snapshot_node.py` |
| L4 | `brain/nodes/l4/residual_cleanup.py` |
| L4 | `brain/nodes/l4/stitcher.py` |

### 9.3 数据模型

| 文件路径 | 说明 |
|---------|------|
| `brain/schemas/instruction.py` | Instruction/Intent模型 |
| `brain/schemas/state.py` | BrainState/EventType/AuditEvent |
| `brain/schemas/actions.py` | ActionSequence/Primitive/Feedback |
| `brain/schemas/world.py` | WorldSnapshot(设计中) |
| `brain/schemas/monitor.py` | Monitor相关模型 |

### 9.4 接口抽象

| 文件路径 | 说明 |
|---------|------|
| `brain/interfaces/controller_ports.py` | ControllerPort接口 |
| `brain/interfaces/ros2_sim/actions.py` | ActionBus仿真实现 |
| `brain/interfaces/ros2_sim/topics.py` | TopicBus仿真实现 |
| `brain/knowledge/rag_ports.py` | RAG接口定义 |
| `brain/knowledge/rag_stub.py` | RAG stub实现 |
| `brain/llm/ports.py` | LlmPort接口 |
| `brain/llm/qwen_client.py` | Qwen客户端 |

### 9.5 可观测性

| 文件路径 | 说明 |
|---------|------|
| `brain/observability/event_log.py` | EventLog实现 |
| `brain/observability/http_server.py` | HTTP/SSE服务 |
| `brain/observability/emit.py` | 事件发射工具 |

### 9.6 配置与工具

| 文件路径 | 说明 |
|---------|------|
| `brain/config/env.py` | 环境变量加载 |
| `brain/store/shared_store.py` | SharedStore实现 |
| `.env.example` | 环境变量示例 |

---

## 10. 附录

### 10.1 关联文档

| 文档名称 | 路径 | 说明 |
|---------|------|------|
| 系统需求定义 | `系统需求定义.md` | PRD文档 |
| 最小系统设计 | `最小系统.md` | 架构设计V2.0 |
| 实现报告 | `docs/implementation-report.md` | 可观测性实现报告 |
| ROS层重构设计 | `docs/plans/2026-01-23-ros-layer-refactor-design.md` | ROS2集成设计 |
| Monitor机制设计 | `docs/plans/2026-01-23-monitor-mechanism-design.md` | Monitor Flow设计 |
| L1路由设计 | `docs/plans/2026-01-23-l1-intent-routing-design.md` | Intent路由设计 |

### 10.2 下一步阅读

建议按以下顺序阅读配套文档:
1. **本文档** (系统架构总览)
2. **差距分析报告** (`docs/phase-1-system-overview/02-implementation-gap-analysis.md`)
3. **重构指南** (`docs/phase-1-system-overview/03-refactoring-guide.md`)
4. **附录: 四层架构详解** (`docs/phase-1-system-overview/appendix/layer-mapping.md`)

---

**文档维护说明**:
- 本文档应在架构重大变更时更新
- 可视化图表应与代码实现保持同步
- 状态标记(✅/🟡/⚠️/❌)应定期审查

**反馈与改进**:
- 如发现文档与实现不一致,请提交Issue
- 建议添加新的可视化图表,请在Issue中说明

---

**文档结束**
