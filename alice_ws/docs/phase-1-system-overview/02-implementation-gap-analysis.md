---
Doc-ID: GAP-2026-01-26-001
Doc-Type: gap-analysis
Owner: alice_ws
Date: 2026-01-26
Version: v1.0
Status: final
Title: 系统实现差距分析报告
Baseline: ARCH-2026-01-26-001, PRD-2026-01-22-002
---

# 系统实现差距分析报告
## Implementation Gap Analysis Report

---

## 文档元信息

| 属性 | 值 |
|------|-----|
| 文档ID | GAP-2026-01-26-001 |
| 文档类型 | 差距分析 |
| 版本 | v1.0 |
| 状态 | Final |
| 分析日期 | 2026-01-26 |
| 对照基准 | PRD-2026-01-22-002 (需求文档)<br>最小系统.md (设计文档)<br>ARCH-2026-01-26-001 (架构文档) |

---

## 执行摘要

本报告对具身机器人上层任务规划系统的实现状态进行全面分析,对照设计文档和需求文档,识别已实现、部分实现和未实现的功能,并给出优先级排序的改进建议。

### 总体完成度

| 维度 | 完成度 | 说明 |
|------|--------|------|
| **核心架构** | 70% | PocketFlow主控流程已建立,L4层未完成集成 |
| **功能需求(REQ)** | 55% | L1/L2/L3基础功能实现,RAG/LLM集成不完整 |
| **非功能需求** | 40% | 可观测性较完善,性能/安全未量化 |
| **测试覆盖** | 35% | 集成测试框架存在,单元测试覆盖不足 |

### 实现状态图例

| 标记 | 含义 | 说明 |
|------|------|------|
| ✅ | **已完成** | 功能完整实现并通过测试 |
| 🟡 | **部分实现** | 有基础实现但缺少关键特性或仅简单逻辑 |
| ⚠️ | **仅有stub** | 接口存在但逻辑为占位符/返回空值 |
| ❌ | **未实现** | 设计中提到但代码中不存在或未集成 |

---

## 1. 按架构层级的差距分析

### 1.1 L1层 (语义精炼层)

#### 1.1.1 EntityLinkerNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **实体识别** | 利用RAG语义库识别实体 | ⚠️ **仅Stub** | 当前使用正则表达式匹配固定模式 |
| **指代消解** | 基于历史栈消解"它"/"那个" | ❌ **未实现** | history_stack未维护 |
| **多模态融合** | 结合VLM识别视觉目标 | ❌ **未实现** | 无VLM集成 |
| **置信度评分** | 返回实体识别置信度 | ❌ **未实现** | 无confidence字段 |

**代码证据**:
```python
# brain/nodes/l1/entity_linker.py:24-36
# 仅使用正则匹配
color_match = re.search(r'(红色|蓝色|绿色|黄色|白色|黑色)', content)
object_match = re.search(r'(盒子|瓶子|杯子|书|手机)', content)
```

**缺失功能**:
1. RAG语义库查询 (应调用`semantic_rag.query()`)
2. 历史栈读取与更新
3. VLM接口调用
4. 实体歧义消解逻辑

**影响范围**: 🔴 高
- 无法处理同义词/近义词("杯子" vs "水杯")
- 无法处理跨轮次指代("把它放回去")
- 限制了系统的自然语言理解能力

#### 1.1.2 IntentRefinerNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **意图分类** | 识别intent_type | 🟡 **部分实现** | 支持4种基础类型,使用关键词匹配 |
| **槽位补全** | 从历史栈补全缺失槽位 | ❌ **未实现** | 无历史栈逻辑 |
| **LLM降级** | 意图不明时调用LLM | 🟡 **部分实现** | 代码存在但触发条件有限 |
| **置信度计算** | 基于多源证据打分 | ⚠️ **简单实现** | 仅硬编码0.9/0.5 |

**代码证据**:
```python
# brain/nodes/l1/intent_refiner.py:28-37
# 仅支持4种intent类型
if "拿" in content or "递" in content or "给我" in content:
    intent_type = "fetch_object"
elif "停" in content or "急停" in content:
    intent_type = "stop"
elif "开门" in content:
    intent_type = "open_door"
elif "放下" in content or "扔" in content:
    intent_type = "release_object"
```

**已实现亮点**:
- ✅ LLM精炼接口完整 (`_llm_refine_intent()`)
- ✅ 支持可选LLM降级

**缺失功能**:
1. 历史栈槽位补全逻辑
2. 多轮对话上下文管理
3. 更丰富的intent_type枚举
4. 置信度量化模型

**影响范围**: 🟡 中
- 简单指令可正常工作
- 复杂/模糊指令依赖LLM(成本高)

#### 1.1.3 历史栈管理

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **history_stack字段** | Session_Context.history_stack | ❌ **未实现** | SharedStore中无此字段 |
| **栈维护逻辑** | 每轮对话更新栈 | ❌ **未实现** | 无push/pop逻辑 |
| **栈容量限制** | 保留最近N轮(如10轮) | ❌ **未实现** | 无容量管理 |

**设计意图**:
```python
# 设计中的用法
history_stack = ["user: 拿苹果", "bot: 好的", "user: 换个橘子"]
# 当用户说"把它放回去",从栈中找到"橘子"作为target
```

**影响范围**: 🔴 高
- 无法处理省略主语的指令
- 无法支持多轮对话

---

### 1.2 L2层 (冲突与安全闸口层)

#### 1.2.1 ConflictAnalyzerNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **冲突检测逻辑** | 多维度冲突分析(资源/优先级/物理可行性) | ⚠️ **仅Stub** | 仅检测EXECUTING状态 |
| **CoT推理** | 使用Chain-of-Thought判断冲突 | ❌ **未实现** | 无LLM调用 |
| **冲突类型分类** | Override/Conflict/Compatible | ⚠️ **简化实现** | 仅区分override/clarify/default |
| **证据追溯** | 记录冲突原因与依据 | ❌ **未实现** | 无metadata字段 |

**代码证据**:
```python
# brain/nodes/l2/conflict_analyzer.py:20-32
def exec(self, inputs):
    intent, brain_state = inputs

    if intent.needs_clarification or intent.intent_type in {"unknown"}:
        return "clarify"

    if brain_state.status == BrainStatus.EXECUTING and intent.intent_type not in {"stop"}:
        return "override"

    return "default"
```

**缺失功能**:
1. 资源冲突检测(如"两只手同时拿不同物体")
2. 优先级判断(CRITICAL vs NORMAL)
3. 物理可达性检查(位置/负载)
4. LLM CoT推理集成

**影响范围**: 🟡 中
- 基础打断场景可work
- 复杂冲突场景判断不准确

#### 1.2.2 SafetyValidatorNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **安全规则校验** | 查询RAG安全库 | ⚠️ **仅Stub** | safety_rag.query()返回空 |
| **规则命中追溯** | 记录rule_id | ❌ **未实现** | 无RagHit.doc_id传递 |
| **危险动作拦截** | 硬编码危险动作黑名单 | ❌ **未实现** | 无黑名单机制 |
| **澄清vs拒绝** | 区分需澄清和直接拒绝 | ⚠️ **简化实现** | 路由存在但逻辑简单 |

**代码证据**:
```python
# brain/nodes/l2/safety_validator.py (文件存在但逻辑简单)
# 当前未实际调用safety_rag
```

**关键问题**:
- RAG stub导致所有安全检查失效
- 无法追溯为什么被拦截(缺少rule_id)

**影响范围**: 🔴 **高 (安全关键)**
- 系统无法拦截危险指令
- 生产环境不可用

#### 1.2.3 澄清与安全流

| Flow | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **ClarificationFlow** | 生成澄清问题+TTS+等待输入 | 🟡 **部分实现** | 流程存在,话术生成简单 |
| **SafetyFlow** | 安全拒绝+记录+TTS | 🟡 **部分实现** | 流程存在,逻辑简单 |
| **用户确认机制** | 支持确认/取消/改口 | ❌ **未实现** | 无回路收敛逻辑 |

**影响范围**: 🟡 中
- 基础澄清可用
- 复杂交互场景未覆盖

---

### 1.3 L3层 (任务生命周期层)

#### 1.3.1 SupervisorFSMNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **HFSM状态机** | 5状态完整转换 | ✅ **已实现** | IDLE/PLANNING/EXECUTING/PAUSED/ERROR |
| **interrupt处理** | 检测interrupt_flag并暂停 | ✅ **已实现** | 逻辑正确 |
| **ActionSeq生成** | 从Intent生成动作序列 | 🟡 **模板实现** | 硬编码模板,未用RAG/LLM |
| **resume_point保存** | 记录恢复点用于断点续传 | ❌ **未实现** | 无resume_point字段 |
| **超时机制** | 执行超时自动转ERROR | ❌ **未实现** | 无超时检测 |

**代码证据**:
```python
# brain/nodes/l3/supervisor_fsm.py:62-83
def _generate_action_sequence(self, intent) -> ActionSequence:
    """Stub: Generate action sequence from intent"""
    task_id = f"task_{uuid.uuid4().hex[:8]}"

    # 简单模板映射
    primitives = []
    if intent.intent_type == "fetch_object":
        primitives = [
            ActionPrimitive(primitive=PrimitiveType.MOVE_TO, params={"x": 1.0, "y": 2.0, "z": 0.5}),
            ActionPrimitive(primitive=PrimitiveType.OPEN_GRIPPER, params={"width": 0.08}),
            ActionPrimitive(primitive=PrimitiveType.CLOSE_GRIPPER, params={"force": 5.0})
        ]
```

**已实现亮点**:
- ✅ 状态转换逻辑清晰
- ✅ 反馈处理正确(SUCCEEDED/FAILED)
- ✅ interrupt响应及时

**缺失功能**:
1. **SOP RAG查询** (设计要求:从KB_SOP生成序列)
2. **LLM动态生成** (降级策略)
3. **resume_point机制** (关键缺失)
4. **参数校验** (primitives参数合法性)

**影响范围**: 🟡 中
- 简单任务可完成
- 无法支持复杂/新SOP
- 中断后无法恢复

#### 1.3.2 ExecutorNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **发送ActionSeq** | 通过ControllerPort发送 | ✅ **已实现** | 逻辑完整 |
| **goal_id管理** | 记录task_id→goal_id映射 | ✅ **已实现** | ControllerPort中实现 |
| **取消机制** | 支持cancel(task_id) | ✅ **已实现** | 接口完整 |

**代码证据**:
```python
# brain/nodes/l3/executor.py
def exec(self, inputs):
    controller_port, action_seq = inputs
    if action_seq:
        goal_id = controller_port.send_action_sequence(action_seq)
    return None
```

**状态**: ✅ **L3执行层实现完善**

#### 1.3.3 FeedbackHandlerNode

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **异步反馈处理** | 更新brain_state | ✅ **已实现** | 逻辑正确 |
| **进度追踪** | 记录progress | ✅ **已实现** | 从ControllerFeedback读取 |
| **失败处理** | FAILED时转ERROR | ✅ **已实现** | 状态转换正确 |

**状态**: ✅ **反馈机制完善**

---

### 1.4 L4层 (物理重规划层)

#### 1.4.1 整体状态

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **Replan Flow** | 完整重规划流程 | ⚠️ **仅骨架** | 文件存在但未集成到Main Flow |
| **SnapshotNode** | VLM状态快照 | ❌ **未集成** | 文件存在但未调用 |
| **ResidualCleanupNode** | 撤销代价计算 | ❌ **未集成** | 文件存在但未调用 |
| **StitcherNode** | 序列缝合(LLM) | ❌ **未集成** | 文件存在但未调用 |

**关键问题**:
- L4节点代码文件存在于`brain/nodes/l4/`,但:
  1. **未在Replan Flow中串联**
  2. **未被Main Flow触发**
  3. **无实际业务逻辑**

**代码证据**:
```python
# brain/flows/replan_flow.py
def create_replan_flow():
    # 当前仅返回简单占位Flow
    from pocketflow import Flow, Node
    class StubReplanNode(Node):
        def exec(self, inputs):
            return None
    return Flow(start=StubReplanNode())
```

**影响范围**: 🔴 **高 (阻塞核心功能)**
- **打断场景无法完整工作** (interrupt后无法生成新序列)
- 设计文档中的"异步打断与重规划"核心亮点无法演示

#### 1.4.2 VLM集成缺失

| 项目 | 设计要求 | 实现状态 |
|------|---------|---------|
| **VLM Port接口** | 定义VlmPort抽象 | ❌ 不存在 |
| **视觉快照** | 获取当前场景图像 | ❌ 未实现 |
| **姿态识别** | 识别机器人当前姿态 | ❌ 未实现 |
| **物体状态** | 识别手持/放置物体 | ❌ 未实现 |

**影响**: 无法实现"停下,去开门"场景(需识别手持物→生成放置动作)

---

### 1.5 Monitor Flow (异步监控)

| 项目 | 设计要求 | 实现状态 | 差距说明 |
|------|---------|---------|---------|
| **异步执行** | 独立线程运行 | ✅ **已实现** | 基于AsyncNode |
| **指令监听** | 监听topic_bus | ✅ **已实现** | MonitorInstructionNode |
| **反馈监听** | 监听controller反馈 | ✅ **已实现** | MonitorControllerFeedbackNode |
| **interrupt_flag写入** | 检测打断并设置标志 | ✅ **已实现** | 正确写入SharedStore |
| **安全告警监听** | 订阅/safety/events | ❌ **未实现** | 仅监听指令+反馈 |

**代码证据**:
```python
# brain/flows/monitor_flow.py:24-26
if "停" in content:
    shared.setdefault("Global_State", {})["interrupt_flag"] = True
    shared.setdefault("Global_State", {})["interrupt_signal"] = "HARD_STOP"
```

**已实现亮点**:
- ✅ 异步机制工作正常
- ✅ 打断响应及时

**缺失功能**:
- 安全告警监听 (设计中提到的独立监听源)

**影响范围**: 🟢 低
- 核心监控功能完善
- 扩展性待提升

---

## 2. 按功能需求(REQ)的差距分析

### 2.1 REQ-001: 统一输入事件模型

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ 支持type/content/timestamp/session_id | ✅ **已实现** | Instruction模型完整 |
| ⚠️ 支持source/confidence扩展字段 | 🟡 **字段存在但未使用** | 已定义但未填充 |
| ✅ 支持voice/text两类指令 | ✅ **已实现** | InstructionType枚举完整 |
| ❌ 支持perception snapshot | ❌ **未实现** | WorldSnapshot schema未集成 |

**代码证据**:
```python
# brain/schemas/instruction.py:11-18
class Instruction(BaseModel):
    type: InstructionType  # ✅
    content: str           # ✅
    timestamp: float       # ✅
    session_id: str        # ✅
    source: Optional[str] = None        # 🟡 未使用
    confidence: Optional[float] = None  # 🟡 未使用
```

**改进建议**:
- 在input适配层填充source字段(如"voice_input"/"text_cli")
- ASR模块提供confidence

### 2.2 REQ-002: Shared Store命名空间

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ Global_State命名空间 | ✅ **已实现** | 包含brain_state/interrupt_flag |
| 🟡 Session_Context命名空间 | 🟡 **部分实现** | 缺少history_stack |
| 🟡 Physical_Snapshot命名空间 | 🟡 **定义存在但未填充** | 字段存在但无实际数据 |
| ❌ 支持版本/时间戳(并发控制) | ❌ **未实现** | 无版本机制 |

**当前结构**:
```python
# 实际运行时SharedStore结构
{
    "Global_State": {
        "brain_state": BrainState(...),  # ✅
        "interrupt_flag": bool,          # ✅
        "interrupt_signal": str          # ✅
    },
    "Session_Context": {
        "current_entities": dict,  # ✅
        # history_stack: 缺失 ❌
    },
    "Physical_Snapshot": {
        # 字段定义存在但从未被填充 🟡
    },
    "ports": {...}  # ✅
}
```

**风险**: 无并发控制可能导致Monitor Flow与Main Flow的竞态

### 2.3 REQ-003: L1语义精炼

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| 🟡 从history_stack补全槽位 | ❌ **未实现** | 无历史栈逻辑 |
| 🟡 缺失则进入澄清 | 🟡 **部分实现** | needs_clarification字段存在 |
| ✅ 输出标准化Intent JSON | ✅ **已实现** | Intent schema完整且可校验 |

**完成度**: 40%

### 2.4 REQ-004: L2冲突分析与安全校验

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| 🟡 兼容性判断(Override/Conflict/Invalid) | ⚠️ **简化实现** | 仅基础规则 |
| ❌ Invalid必须给出rule_id | ❌ **未实现** | 无RagHit传递 |

**完成度**: 30%

### 2.5 REQ-005: 主动澄清流程

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ Conflict情况生成澄清问题 | 🟡 **流程存在** | 话术生成简单 |
| ✅ 进入PAUSED等待输入 | ✅ **已实现** | 状态转换正确 |
| ❌ 支持确认/取消/改口三类回路 | ❌ **未实现** | 无回路收敛逻辑 |

**完成度**: 50%

### 2.6 REQ-006: L3任务生命周期管理

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ 支持5状态与明确转移 | ✅ **已实现** | IDLE/PLANNING/EXECUTING/PAUSED/ERROR |
| ✅ 记录task_id/priority/current_node | ✅ **已实现** | BrainState完整 |
| ❌ 记录resume_point用于恢复 | ❌ **未实现** | 无恢复机制 |

**完成度**: 75%

### 2.7 REQ-007: 异步监控流

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ 异步运行不阻塞主流程 | ✅ **已实现** | AsyncNode机制正确 |
| ✅ 可写入interrupt_signal/flag | ✅ **已实现** | 写入正确 |
| 🟡 可配置监听源 | 🟡 **部分实现** | 仅指令+反馈,缺安全告警 |

**完成度**: 85%

### 2.8 REQ-008: L4物理重规划

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ❌ 基于Physical_Snapshot生成序列 | ❌ **未实现** | L4未集成 |
| ❌ 生成的ActionSeq通过安全校验 | ❌ **未实现** | L4未集成 |

**完成度**: 0%

### 2.9 REQ-009: SOP执行与动态图注入

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| 🟡 从SOP生成静态Graph | ⚠️ **硬编码模板** | 未用RAG |
| ❌ 打断/重规划注入新序列 | ❌ **L4未集成** | 无动态注入 |

**完成度**: 20%

### 2.10 REQ-010: ROS2集成接口

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ 采用action作为执行通道 | ✅ **已实现** | ControllerPort+ActionBus |
| ✅ 采用topic作为事件输入 | ✅ **已实现** | TopicBus |
| ⚠️ 接口定义具备schema_version | ❌ **未实现** | 无版本字段 |
| ⚠️ ROS2实体为仿真实现 | ⚠️ **ActionBus/TopicBus为内存仿真** | 非真实ROS2 |

**当前实现**:
- ✅ 接口抽象(ControllerPort)完整
- ✅ 仿真实现(Ros2SimControllerPort)可用
- ❌ 真实ROS2桥接(Ros2RealControllerPort)未实现

**建议ROS2 Topics** (设计中提到但未实现):
```
Input Topics:
  /brain/input/instruction
  /perception/world_snapshot
  /controller/feedback
  /safety/events

Output Topics:
  /brain/state
  /brain/audit

Actions:
  /controller/execute_action_sequence
```

**完成度**: 60% (接口设计完善,真实集成缺失)

### 2.11 REQ-011: QoS、时间与回放

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ❌ 定义关键topic的QoS | ❌ **未实现** | 仿真模式无QoS概念 |
| ❌ rosbag2录制与回放 | ❌ **未实现** | 无ROS2集成 |

**完成度**: 0%

### 2.12 REQ-012: 审计与可观测性

| 验收标准 | 实现状态 | 说明 |
|---------|---------|------|
| ✅ 关键事件可追踪 | ✅ **已实现** | EventLog+HTTP/SSE |
| ✅ 按session_id/task_id回放 | 🟡 **基础支持** | EventLog.query()可按session_id过滤 |

**已实现亮点**:
- ✅ InMemoryEventLog (持久化到JSONL)
- ✅ HTTP Server (SSE实时流)
- ✅ React UI (workflow可视化)

**完成度**: 80%

---

## 3. 知识库(RAG)实现差距

### 3.1 RAG接口定义

| RAG类型 | 接口定义 | stub实现 | 真实实现 | 状态 |
|--------|---------|---------|---------|------|
| **SopRagPort** | ✅ 完整 | ⚠️ 返回空列表 | ❌ 无 | 阻塞功能 |
| **SafetyRagPort** | ✅ 完整 | ⚠️ 返回空列表 | ❌ 无 | 阻塞功能 |
| **SemanticRagPort** | ✅ 完整 | ⚠️ 返回空列表 | ❌ 无 | 阻塞功能 |
| **OntologyRagPort** | ❌ 未定义 | - | ❌ 无 | 设计中提到 |

**代码证据**:
```python
# brain/knowledge/rag_stub.py
def create_default_stub_rags():
    class StubSopRag(SopRagPort):
        def query(self, intent_type: str, top_k: int = 3) -> List[RagHit]:
            return []  # ⚠️ 返回空列表

    # 所有RAG均返回空列表
```

### 3.2 RAG数据准备

| 项目 | 状态 | 说明 |
|------|------|------|
| **数据目录** | ❌ 不存在 | 应建立`brain/knowledge/data/` |
| **SOP示例数据** | ❌ 无 | 需要JSON格式SOP定义 |
| **安全规则数据** | ❌ 无 | 需要规则库JSON |
| **向量数据库** | ❌ 未集成 | 如ChromaDB/Milvus |

**建议数据格式**:
```json
// brain/knowledge/data/sop_fetch_object.json
{
  "intent_type": "fetch_object",
  "sop_id": "sop_001",
  "name": "标准抓取流程",
  "primitives": [
    {"primitive": "MOVE_TO", "params": {"target": "$target"}},
    {"primitive": "OPEN_GRIPPER", "params": {"width": 0.08}},
    {"primitive": "CLOSE_GRIPPER", "params": {"force": 5.0}}
  ],
  "constraints": {
    "max_weight": 5.0,
    "safe_zones": ["table", "shelf"]
  }
}
```

### 3.3 RAG影响范围汇总

| 受影响组件 | 影响程度 | 说明 |
|-----------|---------|------|
| EntityLinkerNode | 🔴 高 | 无法进行语义实体对齐 |
| SafetyValidatorNode | 🔴 **关键** | 安全检查完全失效 |
| SupervisorFSM | 🔴 高 | 无法从SOP生成序列 |
| ConflictAnalyzerNode | 🟡 中 | 冲突规则缺失但有简单逻辑 |

---

## 4. LLM集成差距

### 4.1 LLM客户端实现

| 项目 | 状态 | 说明 |
|------|------|------|
| **LlmPort接口** | ✅ 完整 | 抽象定义清晰 |
| **QwenChatClient** | ✅ 完整 | 支持Qwen API |
| **环境变量配置** | ✅ 完整 | QWEN_API_KEY等 |
| **OpenAI客户端** | ❌ 未实现 | 可扩展 |

### 4.2 LLM调用点

| 调用点 | 设计要求 | 实现状态 | 使用频率 |
|-------|---------|---------|---------|
| **IntentRefinerNode** | 意图不明时精炼 | ✅ **已实现** | 🟡 触发条件有限 |
| **StitcherNode(L4)** | 序列缝合 | ❌ **未集成** | - |
| **ClarificationFlow** | 澄清话术生成 | ❌ **未集成** | - |
| **ConflictAnalyzerNode** | CoT推理 | ❌ **未集成** | - |

**代码证据**:
```python
# brain/nodes/l1/intent_refiner.py:59-78
def _llm_refine_intent(self, llm: LlmPort, ...):
    # ✅ LLM调用逻辑完整
    res = llm.chat([...], temperature=0.2)
    data = json.loads(res.content.strip())
    return Intent(**data)
```

**完成度**: 30%
- 基础设施完善(Port+Client)
- 实际调用点覆盖不足

---

## 5. 按优先级排序的待办清单

### 5.1 P0 (阻塞核心功能,必须立即完成)

| 序号 | 任务 | 影响组件 | 预估工作量 |
|------|------|---------|-----------|
| P0-1 | **补全SafetyValidator真实RAG查询** | L2安全层 | 2天 |
| P0-2 | **实现L4 Replan Flow完整逻辑** | L4层/打断场景 | 5天 |
| P0-3 | **集成VLM接口用于Snapshot** | L4层 | 3天 |
| P0-4 | **准备RAG数据集(SOP+Safety)** | 所有RAG调用点 | 3天 |

**P0-1详细说明**:
```python
# 目标: brain/nodes/l2/safety_validator.py
def exec(self, inputs):
    intent, safety_rag = inputs

    # 1. 查询安全库
    hits = safety_rag.query(f"{intent.intent_type} {intent.slots}")

    # 2. 检查是否命中危险规则
    for hit in hits:
        if hit.metadata.get("is_dangerous"):
            # 记录rule_id
            shared["safety_violation"] = {
                "rule_id": hit.doc_id,
                "reason": hit.content
            }
            return "invalid"

    return "default"
```

**P0-2详细说明**:
```python
# 目标: brain/flows/replan_flow.py
from brain.nodes.l4.snapshot_node import VlmSnapshotNode
from brain.nodes.l4.residual_cleanup import ResidualCleanupNode
from brain.nodes.l4.stitcher import ActionStitcherNode

def create_replan_flow():
    snapshot = VlmSnapshotNode()
    cleanup = ResidualCleanupNode()
    stitcher = ActionStitcherNode()

    snapshot >> cleanup >> stitcher
    return Flow(start=snapshot)
```

### 5.2 P1 (影响关键功能,高优先级)

| 序号 | 任务 | 影响组件 | 预估工作量 |
|------|------|---------|-----------|
| P1-1 | **EntityLinker实际RAG查询** | L1实体对齐 | 2天 |
| P1-2 | **ConflictAnalyzer CoT推理** | L2冲突检测 | 3天 |
| P1-3 | **实现历史栈管理** | L1槽位补全 | 2天 |
| P1-4 | **SupervisorFSM从RAG生成ActionSeq** | L3序列生成 | 3天 |
| P1-5 | **实现resume_point恢复机制** | L3恢复能力 | 3天 |
| P1-6 | **真实ROS2桥接(Ros2RealControllerPort)** | ROS2集成 | 5天 |

### 5.3 P2 (增强鲁棒性,中优先级)

| 序号 | 任务 | 影响组件 | 预估工作量 |
|------|------|---------|-----------|
| P2-1 | **SharedStore并发控制(版本号)** | 全局状态管理 | 2天 |
| P2-2 | **澄清回路收敛逻辑(确认/取消/改口)** | ClarificationFlow | 2天 |
| P2-3 | **安全告警监听(Monitor Flow扩展)** | Monitor Flow | 1天 |
| P2-4 | **Schema版本化(schema_version字段)** | 接口演进 | 1天 |
| P2-5 | **补充单元测试(L1/L2/L3节点)** | 测试覆盖 | 5天 |

### 5.4 P3 (优化提升,低优先级)

| 序号 | 任务 | 预估工作量 |
|------|------|-----------|
| P3-1 | 性能监控指标采集(延迟/成功率) | 2天 |
| P3-2 | LLM调用缓存机制 | 1天 |
| P3-3 | EventLog批量写入优化 | 1天 |
| P3-4 | 配置管理规范化(Settings类) | 1天 |

---

## 6. 风险评估

### 6.1 高风险项 (🔴)

| 风险 | 当前状态 | 影响 | 缓解措施 |
|------|---------|------|---------|
| **L4未完成** | ❌ 未集成 | 核心打断场景无法演示 | **P0-2**: 立即实现Replan Flow |
| **RAG stub** | ⚠️ 所有查询返回空 | 安全/冲突检测失效 | **P0-1/P0-4**: 补全RAG实现+数据 |
| **无恢复机制** | ❌ 无resume_point | 中断后无法续传 | **P1-5**: 实现恢复点保存 |
| **仿真vs真实ROS2** | ⚠️ 仅内存仿真 | 生产环境不可用 | **P1-6**: 真实ROS2桥接 |

### 6.2 中风险项 (🟡)

| 风险 | 当前状态 | 影响 | 缓解措施 |
|------|---------|------|---------|
| **历史栈缺失** | ❌ 未实现 | 省略指令无法理解 | **P1-3**: 实现history_stack |
| **并发竞态** | ❌ 无版本控制 | Monitor与Main竞态写 | **P2-1**: SharedStore版本控制 |
| **测试覆盖不足** | 🟡 35% | 回归风险高 | **P2-5**: 补充单元测试 |

### 6.3 低风险项 (🟢)

| 风险 | 当前状态 | 影响 | 缓解措施 |
|------|---------|------|---------|
| **LLM成本** | 🟡 调用点有限 | 成本可控 | 增加缓存(P3-2) |
| **性能未量化** | ❌ 无指标 | 优化方向不明 | 性能监控(P3-1) |

---

## 7. 按模块的完成度总结

### 7.1 完成度矩阵

| 模块 | 设计完成度 | 实现完成度 | 测试完成度 | 总体评分 |
|------|-----------|-----------|-----------|---------|
| **L1层** | 90% | 40% | 30% | 🟡 D |
| **L2层** | 90% | 35% | 25% | 🟡 D |
| **L3层** | 95% | 75% | 50% | 🟡 C+ |
| **L4层** | 85% | 5% | 0% | 🔴 F |
| **Monitor Flow** | 90% | 85% | 60% | 🟢 B+ |
| **RAG子系统** | 80% | 10% | 0% | 🔴 F |
| **LLM子系统** | 85% | 30% | 20% | 🟡 D+ |
| **ROS2集成** | 90% | 60% | 40% | 🟡 C |
| **可观测性** | 95% | 80% | 70% | 🟢 B |

**评分说明**:
- A (90-100%): 生产就绪
- B (75-89%): 基本可用,需优化
- C (60-74%): 核心功能可用,边界场景缺失
- D (40-59%): 仅骨架/stub,功能不完整
- F (<40%): 未实现或严重缺失

### 7.2 关键路径分析

**阻塞生产部署的关键路径**:
```
L4 Replan Flow (P0-2)
    ↓
VLM Snapshot (P0-3)
    ↓
RAG数据准备 (P0-4) + RAG实现 (P0-1)
    ↓
真实ROS2集成 (P1-6)
    ↓
测试验证 (P2-5)
```

**预估总工作量**: 30-35人天
**建议时间线**: 6-8周 (1人全职)

---

## 8. 测试场景覆盖分析

### 8.1 集成测试覆盖

| 场景 | 是否有测试 | 测试文件 | 覆盖组件 | 状态 |
|------|----------|---------|---------|------|
| **正常执行(fetch_object)** | ✅ 是 | `tests/scenarios/tests/test_system_validation.py` | L1→L2→L3 | ✅ 通过 |
| **打断重规划** | ⚠️ 部分 | 同上 | L1→L2→L3→Monitor | 🟡 L4未覆盖 |
| **澄清回路** | ⚠️ 部分 | 同上 | L1→L2→Clarify | 🟡 回路未完整 |
| **安全拒绝** | ❌ 无 | - | L2→Safety | ❌ RAG缺失 |
| **LLM意图精炼** | ⚠️ 单元测试 | `tests/test_qwen_client.py` | LLM | 🟡 仅client测试 |

### 8.2 单元测试缺失清单

**L1层**:
- ❌ `test_entity_linker.py`: EntityLinker各种实体模式
- ❌ `test_intent_refiner.py`: IntentRefiner各种intent_type
- ❌ `test_intent_refiner_llm_fallback.py`: LLM降级逻辑

**L2层**:
- ❌ `test_conflict_analyzer.py`: 各种冲突场景(override/conflict/compatible)
- ❌ `test_safety_validator.py`: 安全规则命中与拒绝

**L3层**:
- 🟡 `test_supervisor_fsm.py`: 状态转移(部分覆盖)
- ❌ `test_executor.py`: ActionSequence发送
- ❌ `test_feedback_handler.py`: 各种FeedbackStatus

**L4层**:
- ❌ `test_snapshot_node.py`: 快照生成
- ❌ `test_stitcher_node.py`: 序列缝合逻辑

### 8.3 测试基础设施

**已有**:
- ✅ Scenario测试框架 (`tests/scenarios/`)
- ✅ YAML场景定义
- ✅ 共享Fixtures

**缺失**:
- ❌ Mock工具库 (MockRag/MockLlm)
- ❌ 测试SharedStore工厂
- ❌ 断言辅助函数

---

## 9. 改进路线图建议

### Phase 1: 紧急修复 (Week 1-2)

**目标**: 解除核心功能阻塞

- [ ] P0-4: 准备RAG数据集(手工编写10条SOP+20条安全规则)
- [ ] P0-1: SafetyValidator RAG查询
- [ ] P0-2: Replan Flow基础逻辑(不含VLM,使用mock)

**验收标准**:
- 安全拒绝场景可演示
- 打断场景可生成简单恢复序列

### Phase 2: 核心补全 (Week 3-5)

**目标**: 补全L1/L2/L4关键功能

- [ ] P0-3: VLM Snapshot集成
- [ ] P1-1: EntityLinker RAG查询
- [ ] P1-2: ConflictAnalyzer CoT推理
- [ ] P1-3: 历史栈管理
- [ ] P1-4: SupervisorFSM从RAG生成序列

**验收标准**:
- 所有4层架构完整运行
- 打断+重规划场景端到端可演示

### Phase 3: 生产就绪 (Week 6-8)

**目标**: 真实集成与测试

- [ ] P1-5: resume_point恢复机制
- [ ] P1-6: 真实ROS2桥接
- [ ] P2-1: SharedStore并发控制
- [ ] P2-5: 补充单元测试

**验收标准**:
- 可部署到真实ROS2环境
- 单元测试覆盖率>70%
- 通过压力测试(并发/长时运行)

### Phase 4: 优化提升 (Week 9+)

**目标**: 性能优化与监控

- [ ] P3-1: 性能监控
- [ ] P3-2: LLM缓存
- [ ] P2-2: 澄清回路完善
- [ ] P2-3: 安全告警监听

---

## 10. 关键度量指标 (当前 vs 目标)

| 指标 | 当前值 | 目标值 | 差距 |
|------|-------|-------|------|
| **架构完成度** | 70% | 95% | -25% |
| **功能需求完成度** | 55% | 90% | -35% |
| **测试覆盖率** | 35% | 75% | -40% |
| **RAG可用性** | 0% | 80% | -80% |
| **L4集成度** | 5% | 85% | -80% |
| **单元测试数** | ~5个 | ~30个 | -25个 |

---

## 11. 结论与建议

### 11.1 关键发现

1. **架构设计优秀**: PocketFlow架构设计清晰,4层逻辑分层合理
2. **L3层最完善**: 任务生命周期管理与Monitor Flow实现质量高
3. **RAG是最大阻塞点**: 所有RAG查询返回空,导致L1/L2功能受限
4. **L4是关键缺失**: 核心"打断重规划"场景无法完整演示

### 11.2 优先建议

**立即行动** (本周):
1. 准备RAG数据集(手工编写,快速验证)
2. 补全SafetyValidator真实逻辑
3. 启动L4 Replan Flow开发

**短期目标** (4周内):
1. 完成L4完整集成
2. 补充核心单元测试
3. 端到端场景可演示

**中长期目标** (8周内):
1. 真实ROS2集成
2. 向量数据库RAG替换stub
3. 生产环境部署就绪

### 11.3 风险提示

- **不建议**在RAG未补全前对外演示L2安全层
- **不建议**在L4未集成前宣称支持打断重规划
- **建议**优先保证核心流程质量,再扩展边界功能

---

**附录: 差距清单Excel导出** (建议后续生成)
- 按优先级排序的任务清单
- 按组件分类的缺失功能
- 测试场景覆盖矩阵

---

**文档维护**:
- 随实现进度定期更新(建议每2周)
- ✅/🟡/⚠️/❌标记应与代码同步
- 新增功能需补充到本文档

**反馈渠道**:
- 如发现分析有误,请提交Issue
- 建议补充分析维度,请在Issue中说明

---

**文档结束**
