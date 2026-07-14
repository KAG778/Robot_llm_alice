---
Doc-ID: REFACTOR-2026-01-26-001
Doc-Type: refactoring-guide
Owner: alice_ws
Date: 2026-01-26
Version: v1.0
Status: final
Title: 系统重构指南
Baseline: ARCH-2026-01-26-001, GAP-2026-01-26-001
---

# 系统重构指南
## System Refactoring Guide

---

## 文档元信息

| 属性 | 值 |
|------|-----|
| 文档ID | REFACTOR-2026-01-26-001 |
| 文档类型 | 重构指南 |
| 版本 | v1.0 |
| 状态 | Final |
| 创建日期 | 2026-01-26 |
| 对照文档 | ARCH-2026-01-26-001 (架构文档)<br>GAP-2026-01-26-001 (差距分析) |

---

## 文档目的

本指南面向系统维护者与开发者,提供:
1. **架构改进建议**: 提升系统可扩展性/可维护性
2. **代码质量优化**: 消除重复/提升可读性
3. **性能优化方案**: 减少延迟/提升吞吐
4. **测试覆盖改进**: 提升测试质量与覆盖率
5. **重构实施路线**: 渐进式重构策略

---

## 1. 重构原则与策略

### 1.1 核心原则

| 原则 | 说明 | 反例 |
|------|------|------|
| **渐进式重构** | 小步迭代,每步可验证 | ❌ 推倒重来式大重构 |
| **接口优先** | 先稳定接口,再优化实现 | ❌ 直接修改实现破坏调用方 |
| **测试先行** | 重构前补充测试,保证不引入回归 | ❌ 无测试保护下大改代码 |
| **向后兼容** | 保留旧接口过渡期(至少1个版本) | ❌ 直接删除旧接口 |
| **文档同步** | 重构同步更新架构文档与注释 | ❌ 代码与文档脱节 |

### 1.2 重构优先级矩阵

```
    影响范围
      ↑
  大  │  P1: 重要但不紧急    │  P0: 重要且紧急
      │  (架构优化)          │  (阻塞功能)
      │─────────────────────┼──────────────────
      │  P3: 不重要不紧急    │  P2: 紧急但不重要
  小  │  (代码美化)          │  (局部优化)
      └──────────────────────────────────────→
                    紧急度
```

**优先级定义**:
- **P0** (Critical): 阻塞核心功能,必须立即修复 (如安全漏洞/RAG缺失)
- **P1** (High): 影响系统可扩展性,需优先处理 (如并发控制/接口规范)
- **P2** (Medium): 影响局部性能或质量 (如代码重复/命名不规范)
- **P3** (Low): 锦上添花的优化 (如注释完善/日志美化)

### 1.3 重构决策树

```
是否需要重构?
    │
    ├─ 是否阻塞核心功能? ──Yes→ P0立即重构
    │         │
    │        No
    │         ↓
    ├─ 是否影响3个以上组件? ──Yes→ P1优先重构
    │         │
    │        No
    │         ↓
    ├─ 是否有性能瓶颈? ──Yes→ P2考虑重构
    │         │
    │        No
    │         ↓
    └─ 是否影响代码可读性? ──Yes→ P3择机重构
              │
             No → 暂不重构
```

---

## 2. 架构层面重构

### 2.1 SharedStore并发安全改进

#### 2.1.1 现状问题

**问题描述**:
- SharedStore为普通Python dict,无版本控制
- Monitor Flow(异步)与Main Flow(同步)可能同时写入
- 存在竞态条件: `shared["Global_State"]["interrupt_flag"]`可能被覆盖

**风险场景**:
```python
# Monitor Flow (AsyncNode线程)
shared["Global_State"]["interrupt_flag"] = True  # 写入1

# Main Flow (主线程,同时发生)
shared["Global_State"]["interrupt_flag"] = False  # 写入2覆盖

# 结果: 打断信号丢失
```

#### 2.1.2 重构方案

**方案A: 乐观锁 + 版本号** (推荐)

```python
# brain/store/versioned_store.py
from threading import Lock
from typing import Tuple, Any, Optional

class VersionedDict:
    """带版本控制的字典,支持乐观锁"""

    def __init__(self):
        self._data = {}
        self._versions = {}  # key → version
        self._lock = Lock()

    def read(self, key: str) -> Tuple[Any, int]:
        """读取值与版本号"""
        with self._lock:
            value = self._data.get(key)
            version = self._versions.get(key, 0)
            return value, version

    def write(self, key: str, value: Any, expected_version: int) -> bool:
        """
        写入值,仅当版本匹配时成功
        返回: True=成功, False=版本冲突
        """
        with self._lock:
            current_version = self._versions.get(key, 0)
            if current_version != expected_version:
                return False  # 版本冲突

            self._data[key] = value
            self._versions[key] = current_version + 1
            return True

    def force_write(self, key: str, value: Any):
        """强制写入(不检查版本)"""
        with self._lock:
            self._data[key] = value
            self._versions[key] = self._versions.get(key, 0) + 1
```

**使用示例**:
```python
# brain/nodes/l3/supervisor_fsm.py
def post(self, shared, prep_res, exec_res):
    brain_state, action_seq = exec_res

    # 使用版本控制写入
    store = shared.get("_versioned_store")
    old_state, version = store.read("brain_state")

    max_retries = 3
    for _ in range(max_retries):
        if store.write("brain_state", brain_state, version):
            break  # 写入成功
        # 版本冲突,重新读取
        old_state, version = store.read("brain_state")
    else:
        # 重试失败,使用force_write
        store.force_write("brain_state", brain_state)
```

**方案B: 事务 + 回滚** (更复杂,适合未来扩展)

```python
class TransactionalStore:
    def begin_transaction(self) -> str:
        """开始事务,返回事务ID"""
        tx_id = uuid.uuid4().hex
        self._transactions[tx_id] = {"writes": []}
        return tx_id

    def write(self, tx_id: str, key: str, value: Any):
        """在事务中写入"""
        self._transactions[tx_id]["writes"].append((key, value))

    def commit(self, tx_id: str) -> bool:
        """提交事务(原子操作)"""
        with self._lock:
            for key, value in self._transactions[tx_id]["writes"]:
                self._data[key] = value
            del self._transactions[tx_id]
            return True

    def rollback(self, tx_id: str):
        """回滚事务"""
        del self._transactions[tx_id]
```

#### 2.1.3 迁移路径

**Phase 1**: 引入VersionedDict
```bash
1. 创建 brain/store/versioned_store.py
2. 在run_sim.py中注入: shared["_versioned_store"] = VersionedDict()
3. 编写单元测试: tests/test_versioned_store.py
```

**Phase 2**: 关键路径先迁移
```bash
1. interrupt_flag (Monitor Flow写,Main Flow读)
2. brain_state (L3写,Monitor读)
3. latest_controller_feedback (Monitor写,L3读)
```

**Phase 3**: 全面迁移
```bash
1. 所有Global_State字段
2. Session_Context字段
3. 废弃直接dict访问,统一通过VersionedDict
```

**风险评估**: 🟡 中
- 需要修改多个节点的post()方法
- 建议先在dev分支验证

---

### 2.2 RAG接口实现补全

#### 2.2.1 现状问题

**问题**: 所有RAG Port的query()返回空列表,导致:
- EntityLinker无法进行语义对齐
- SafetyValidator安全检查失效
- SupervisorFSM无法从SOP生成序列

**代码证据**:
```python
# brain/knowledge/rag_stub.py
class StubSopRag(SopRagPort):
    def query(self, intent_type: str, top_k: int = 3) -> List[RagHit]:
        return []  # ⚠️ 返回空列表
```

#### 2.2.2 重构方案

**阶段1: 文件/内存RAG** (快速验证)

```python
# brain/knowledge/file_rag.py
import json
from pathlib import Path
from typing import List
from .rag_ports import SopRagPort, RagHit

class FileBasedSopRag(SopRagPort):
    """基于JSON文件的SOP RAG(用于MVP验证)"""

    def __init__(self, data_dir: str = "brain/knowledge/data/sop"):
        self.data_dir = Path(data_dir)
        self._index = self._build_index()

    def _build_index(self) -> dict:
        """加载所有JSON文件构建索引"""
        index = {}
        for json_file in self.data_dir.glob("*.json"):
            data = json.loads(json_file.read_text(encoding="utf-8"))
            intent_type = data.get("intent_type")
            if intent_type:
                index[intent_type] = data
        return index

    def query(self, intent_type: str, top_k: int = 3) -> List[RagHit]:
        """根据intent_type精确匹配"""
        sop = self._index.get(intent_type)
        if not sop:
            return []

        return [RagHit(
            doc_id=sop.get("sop_id", "unknown"),
            content=json.dumps(sop.get("primitives", []), ensure_ascii=False),
            score=1.0,  # 精确匹配
            metadata=sop
        )]
```

**数据准备**:
```bash
# 创建数据目录
mkdir -p brain/knowledge/data/sop
mkdir -p brain/knowledge/data/safety
```

```json
// brain/knowledge/data/sop/fetch_object.json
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

```json
// brain/knowledge/data/safety/dangerous_actions.json
{
  "rule_id": "safety_001",
  "rule_type": "forbidden_action",
  "patterns": ["扔", "丢弃", "砸"],
  "conditions": {
    "object_value": "> 1000"  // 价值>1000元
  },
  "severity": "CRITICAL",
  "message": "贵重物品不可丢弃"
}
```

**阶段2: 向量数据库RAG** (生产级)

```python
# brain/knowledge/vector_rag.py
import chromadb
from chromadb.utils import embedding_functions
from typing import List
from .rag_ports import SopRagPort, RagHit

class VectorSopRag(SopRagPort):
    """基于ChromaDB的向量RAG"""

    def __init__(self, collection_name: str = "sop_knowledge"):
        self.client = chromadb.Client()
        self.embedding_fn = embedding_functions.SentenceTransformerEmbeddingFunction(
            model_name="paraphrase-multilingual-MiniLM-L12-v2"
        )
        self.collection = self.client.get_or_create_collection(
            name=collection_name,
            embedding_function=self.embedding_fn
        )

    def query(self, query_text: str, top_k: int = 3) -> List[RagHit]:
        """向量相似度搜索"""
        results = self.collection.query(
            query_texts=[query_text],
            n_results=top_k
        )

        hits = []
        for i in range(len(results["ids"][0])):
            hits.append(RagHit(
                doc_id=results["ids"][0][i],
                content=results["documents"][0][i],
                score=results["distances"][0][i],
                metadata=results["metadatas"][0][i]
            ))
        return hits
```

**集成点修改**:
```python
# brain/app/run_sim.py
from brain.knowledge.file_rag import FileBasedSopRag, FileBasedSafetyRag

# 替换stub
shared["ports"]["sop_rag"] = FileBasedSopRag()
shared["ports"]["safety_rag"] = FileBasedSafetyRag()
```

#### 2.2.3 迁移路径

**Week 1**: 数据准备
- [ ] 编写10条SOP JSON(覆盖fetch/open/stop/release)
- [ ] 编写20条安全规则JSON
- [ ] 建立数据schema与验证脚本

**Week 2**: FileRAG实现
- [ ] 实现FileBasedSopRag/SafetyRag/SemanticRag
- [ ] 编写单元测试
- [ ] 集成到run_sim.py

**Week 3**: 节点适配
- [ ] SupervisorFSM使用SOP RAG生成序列
- [ ] SafetyValidator使用Safety RAG校验
- [ ] EntityLinker使用Semantic RAG对齐

**Week 4+**: 向量RAG升级
- [ ] 集成ChromaDB
- [ ] 数据导入与embedding
- [ ] A/B测试对比准确率

---

### 2.3 L4层完整集成

#### 2.3.1 现状问题

**问题**: L4节点文件存在但:
1. 未在Replan Flow中串联
2. 未被Main Flow触发
3. 无实际业务逻辑

**代码证据**:
```python
# brain/flows/replan_flow.py (当前仅占位)
def create_replan_flow():
    class StubReplanNode(Node):
        def exec(self, inputs):
            return None
    return Flow(start=StubReplanNode())
```

#### 2.3.2 重构方案

**Step 1: 定义L4触发条件**

```python
# brain/nodes/l3/supervisor_fsm.py
def exec(self, inputs):
    brain_state, intent, interrupt_flag, latest_feedback = inputs

    # 新增: 检测L4触发条件
    if interrupt_flag and shared.get("Global_State", {}).get("interrupt_signal") == "OVERRIDE":
        # 需要重规划
        return brain_state, None, "replan"  # 新路由标签

    # ... 原有逻辑
```

**Step 2: 补全Replan Flow逻辑**

```python
# brain/flows/replan_flow.py
from brain.nodes.l4.snapshot_node import VlmSnapshotNode
from brain.nodes.l4.residual_cleanup import ResidualCleanupNode
from brain.nodes.l4.stitcher import ActionStitcherNode
from pocketflow import Flow

def create_replan_flow():
    """L4重规划流程: Snapshot → Cleanup → Stitcher"""

    snapshot = VlmSnapshotNode()
    cleanup = ResidualCleanupNode()
    stitcher = ActionStitcherNode()

    snapshot >> cleanup >> stitcher

    return Flow(start=snapshot)
```

**Step 3: 集成到Main Flow**

```python
# brain/flows/main_flow.py
def create_main_flow():
    # ... 原有节点

    # 新增replan_flow路由
    replan_flow = create_replan_flow()

    supervisor - "replan" >> replan_flow - "execute" >> executor

    return Flow(start=entity_linker)
```

**Step 4: 实现L4节点逻辑**

```python
# brain/nodes/l4/snapshot_node.py
from pocketflow import Node
from brain.schemas.world import PhysicalSnapshot

class VlmSnapshotNode(Node):
    """VLM视觉状态快照"""

    def prep(self, shared):
        vlm_port = shared.get("ports", {}).get("vlm")
        current_action_seq = shared.get("current_action_sequence")
        return vlm_port, current_action_seq

    def exec(self, inputs):
        vlm_port, current_action_seq = inputs

        if not vlm_port:
            # 降级: 使用mock数据
            return PhysicalSnapshot(
                arm_pose=[0.0, 0.0, 0.0],
                grasped_object="unknown",
                safety_zone="clear"
            )

        # 调用VLM获取当前状态
        image = vlm_port.capture_image()
        snapshot = vlm_port.analyze(image, prompt="识别机器人当前状态")
        return snapshot

    def post(self, shared, prep_res, exec_res):
        shared["Physical_Snapshot"] = exec_res
        return "default"
```

```python
# brain/nodes/l4/stitcher.py
from pocketflow import Node
from brain.schemas.actions import ActionSequence

class ActionStitcherNode(Node):
    """动作序列缝合(LLM生成)"""

    def prep(self, shared):
        snapshot = shared.get("Physical_Snapshot")
        new_intent = shared.get("current_intent")
        llm = shared.get("ports", {}).get("llm")
        return snapshot, new_intent, llm

    def exec(self, inputs):
        snapshot, new_intent, llm = inputs

        # 构建prompt
        prompt = f"""
        当前状态: {snapshot}
        新指令: {new_intent}

        请生成动作序列包含:
        1. 撤销动作(如放下手持物)
        2. 过渡动作(如移动到新位置)
        3. 新任务动作

        返回JSON格式的ActionSequence.
        """

        if llm:
            response = llm.chat([{"role": "user", "content": prompt}])
            # 解析LLM返回的JSON
            action_seq = ActionSequence.model_validate_json(response.content)
        else:
            # 降级: 简单模板
            action_seq = self._template_stitching(snapshot, new_intent)

        return action_seq

    def post(self, shared, prep_res, exec_res):
        shared["current_action_sequence"] = exec_res
        return "execute"  # 路由到executor
```

#### 2.3.3 VLM集成需求

**定义VlmPort接口**:
```python
# brain/interfaces/vlm_ports.py
from abc import ABC, abstractmethod
from typing import Any
from brain.schemas.world import PhysicalSnapshot

class VlmPort(ABC):
    @abstractmethod
    def capture_image(self) -> Any:
        """捕获当前场景图像"""
        pass

    @abstractmethod
    def analyze(self, image: Any, prompt: str) -> PhysicalSnapshot:
        """分析图像并返回结构化状态"""
        pass
```

**Stub实现**:
```python
class StubVlm(VlmPort):
    def capture_image(self):
        return None

    def analyze(self, image, prompt):
        return PhysicalSnapshot(
            arm_pose=[0.0, 0.0, 0.0],
            grasped_object=None,
            safety_zone="clear"
        )
```

---

### 2.4 真实ROS2集成替换

#### 2.4.1 现状问题

**问题**: ActionBus/TopicBus为内存仿真,无法与真实ROS2系统交互

**当前架构**:
```
brain → ActionBus(仿真) → fake_controller(内存函数)
```

**目标架构**:
```
brain → Ros2RealControllerPort → rclpy.Action → 真实ROS2 Controller Node
```

#### 2.4.2 重构方案

**新增真实ROS2实现**:
```python
# brain/interfaces/ros2_real/controller_port.py
import rclpy
from rclpy.action import ActionClient
from brain_msgs.action import ExecuteActionSequence
from brain.interfaces.controller_ports import ControllerPort

class Ros2RealControllerPort(ControllerPort):
    """真实ROS2 Action Client实现"""

    def __init__(self, node: rclpy.node.Node):
        self.node = node
        self.action_client = ActionClient(
            node,
            ExecuteActionSequence,
            '/controller/execute_action_sequence'
        )
        self._task_to_goal = {}

    def send_action_sequence(self, seq: ActionSequence) -> str:
        """发送action goal"""
        # 等待action server可用
        if not self.action_client.wait_for_server(timeout_sec=5.0):
            raise RuntimeError("Action server not available")

        # 构建goal消息
        goal_msg = ExecuteActionSequence.Goal()
        goal_msg.task_id = seq.task_id
        goal_msg.priority = seq.priority.value
        # 转换primitives到ROS消息
        for prim in seq.primitives:
            action_prim = ActionPrimitive()
            action_prim.primitive = prim.primitive.value
            action_prim.params = json.dumps(prim.params)
            goal_msg.primitives.append(action_prim)

        # 异步发送
        send_goal_future = self.action_client.send_goal_async(goal_msg)
        goal_handle = send_goal_future.result()

        goal_id = goal_handle.goal_id.uuid
        self._task_to_goal[seq.task_id] = goal_id
        return goal_id

    def cancel(self, task_id: str):
        """取消action"""
        goal_id = self._task_to_goal.get(task_id)
        if goal_id:
            # 发送cancel请求
            cancel_future = self.action_client._cancel_goal_async(goal_id)
            cancel_future.result()
```

**环境变量切换**:
```python
# brain/app/run_sim.py
import os

ROS2_MODE = os.getenv("ROS2_MODE", "sim")  # "sim" | "real"

if ROS2_MODE == "real":
    # 真实ROS2
    import rclpy
    rclpy.init()
    node = rclpy.create_node("brain_node")
    controller_port = Ros2RealControllerPort(node)
else:
    # 仿真
    action_bus = ActionBus(scheduler, topic_bus=topic_bus)
    controller_port = Ros2SimControllerPort(action_bus)
```

**迁移路径**:
1. 保留ros2_sim用于单元测试(快速/隔离)
2. 新增ros2_real用于集成测试与生产
3. 通过环境变量无缝切换

---

## 3. 代码质量重构

### 3.1 消除代码重复

#### 3.1.1 问题: 重复的SharedStore访问模式

**当前代码**:
```python
# 在多个节点中重复
brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())
```

**重构方案**:
```python
# brain/utils/shared_helpers.py
from brain.schemas.state import BrainState

def get_brain_state(shared: dict) -> BrainState:
    """从SharedStore读取brain_state"""
    return shared.get("Global_State", {}).get("brain_state", BrainState())

def set_brain_state(shared: dict, state: BrainState):
    """写入brain_state到SharedStore"""
    if "Global_State" not in shared:
        shared["Global_State"] = {}
    shared["Global_State"]["brain_state"] = state

def get_interrupt_flag(shared: dict) -> bool:
    """读取interrupt_flag"""
    return shared.get("Global_State", {}).get("interrupt_flag", False)

def set_interrupt_flag(shared: dict, flag: bool, signal: str = None):
    """设置interrupt_flag"""
    if "Global_State" not in shared:
        shared["Global_State"] = {}
    shared["Global_State"]["interrupt_flag"] = flag
    if signal:
        shared["Global_State"]["interrupt_signal"] = signal
```

**使用示例**:
```python
# brain/nodes/l3/supervisor_fsm.py
from brain.utils.shared_helpers import get_brain_state, set_brain_state

def prep(self, shared):
    brain_state = get_brain_state(shared)  # ✅ 简洁
    # vs
    # brain_state = shared.get("Global_State", {}).get("brain_state", BrainState())  # ❌ 冗长
```

#### 3.1.2 问题: 重复的审计事件创建

**当前代码**:
```python
# 在多个节点中重复
audit_event = AuditEvent(
    event_type=EventType.DECISION,
    payload={"intent": intent.model_dump()},
    timestamp=time.time(),
    session_id=shared.get("current_instruction").session_id if shared.get("current_instruction") else "unknown"
)
emit_audit_event(shared, audit_event)
```

**重构方案**:
```python
# brain/observability/builders.py
import time
from brain.schemas.state import AuditEvent, EventType

class AuditEventBuilder:
    """审计事件构建器"""

    @staticmethod
    def decision(shared: dict, payload: dict, task_id: str = None) -> AuditEvent:
        """构建DECISION事件"""
        return AuditEvent(
            event_type=EventType.DECISION,
            payload=payload,
            timestamp=time.time(),
            session_id=_get_session_id(shared),
            task_id=task_id
        )

    @staticmethod
    def rag_hit(shared: dict, hits: list, query: str, task_id: str = None) -> AuditEvent:
        """构建RAG_HIT事件"""
        return AuditEvent(
            event_type=EventType.RAG_HIT,
            payload={"query": query, "hits": [h.model_dump() for h in hits]},
            timestamp=time.time(),
            session_id=_get_session_id(shared),
            task_id=task_id
        )

    @staticmethod
    def action_sent(shared: dict, action_seq: ActionSequence) -> AuditEvent:
        """构建ACTION_SENT事件"""
        return AuditEvent(
            event_type=EventType.ACTION_SENT,
            payload={"action_sequence": action_seq.model_dump()},
            timestamp=time.time(),
            session_id=_get_session_id(shared),
            task_id=action_seq.task_id
        )

def _get_session_id(shared: dict) -> str:
    """提取session_id"""
    instruction = shared.get("current_instruction")
    return instruction.session_id if instruction else "unknown"
```

**使用示例**:
```python
# brain/nodes/l1/intent_refiner.py
from brain.observability.builders import AuditEventBuilder
from brain.observability.emit import emit_audit_event

def post(self, shared, prep_res, exec_res):
    intent = exec_res
    shared["current_intent"] = intent

    # ✅ 简洁
    event = AuditEventBuilder.decision(shared, {"intent": intent.model_dump()})
    emit_audit_event(shared, event)
```

### 3.2 类型注解完善

#### 3.2.1 问题: shared参数类型隐式

**当前代码**:
```python
def prep(self, shared):  # shared类型未标注
    ...
```

**重构方案**:
```python
# brain/types/shared_state.py
from typing import Protocol, TypedDict, Optional, Dict, Any
from brain.schemas.state import BrainState
from brain.schemas.instruction import Instruction, Intent
from brain.interfaces.controller_ports import ControllerPort

class GlobalState(TypedDict, total=False):
    brain_state: BrainState
    interrupt_flag: bool
    interrupt_signal: Optional[str]

class SessionContext(TypedDict, total=False):
    history_stack: list[str]
    current_entities: dict[str, Any]

class Ports(TypedDict, total=False):
    controller: ControllerPort
    llm: Any  # LlmPort
    safety_rag: Any  # SafetyRagPort
    sop_rag: Any  # SopRagPort

class SharedState(Protocol):
    """SharedStore类型协议"""

    def get(self, key: str, default: Any = None) -> Any: ...
    def __getitem__(self, key: str) -> Any: ...
    def __setitem__(self, key: str, value: Any) -> None: ...
    def __contains__(self, key: str) -> bool: ...
```

**使用示例**:
```python
# brain/nodes/l1/intent_refiner.py
from brain.types.shared_state import SharedState
from typing import Tuple

def prep(self, shared: SharedState) -> Tuple[Instruction, dict, Any]:
    """Phase 1: 提取依赖数据"""
    instruction = shared.get("current_instruction")
    entities = shared.get("Session_Context", {}).get("current_entities", {})
    llm = shared.get("ports", {}).get("llm")
    return instruction, entities, llm
```

### 3.3 错误处理增强

#### 3.3.1 问题: 异常捕获范围过宽

**当前代码**:
```python
# brain/nodes/l1/intent_refiner.py:77
try:
    res = llm.chat([...])
    data = json.loads(res.content.strip())
    return Intent(**data)
except Exception:  # ❌ 捕获所有异常
    return None
```

**重构方案**:
```python
# brain/exceptions.py
class BrainException(Exception):
    """系统基础异常"""
    pass

class LlmError(BrainException):
    """LLM调用错误"""
    pass

class RagQueryError(BrainException):
    """RAG查询错误"""
    pass

class SafetyViolation(BrainException):
    """安全规则违反"""
    def __init__(self, rule_id: str, message: str):
        self.rule_id = rule_id
        super().__init__(f"[{rule_id}] {message}")
```

**使用示例**:
```python
# brain/nodes/l1/intent_refiner.py
import logging
from brain.exceptions import LlmError

logger = logging.getLogger(__name__)

def _llm_refine_intent(self, llm, instruction_text, entities):
    try:
        res = llm.chat([...], temperature=0.2)
        data = json.loads(res.content.strip())
        return Intent(**data)
    except json.JSONDecodeError as e:
        logger.warning(f"LLM returned invalid JSON: {e}")
        raise LlmError("LLM response format error")
    except httpx.TimeoutException:
        logger.error("LLM request timeout")
        raise LlmError("LLM timeout")
    except Exception as e:
        logger.error(f"Unexpected LLM error: {e}")
        raise LlmError(f"LLM error: {e}")
```

**降级策略**:
```python
# brain/nodes/l2/safety_validator.py
from brain.exceptions import RagQueryError

def exec(self, inputs):
    intent, safety_rag = inputs

    try:
        hits = safety_rag.query(f"{intent.intent_type}")
    except RagQueryError as e:
        # 降级: 使用默认安全规则
        logger.warning(f"RAG query failed: {e}, using default rules")
        hits = self._get_default_safety_rules()

    # ... 继续处理
```

### 3.4 配置管理规范化

#### 3.4.1 问题: 环境变量散落各处

**当前代码**:
```python
# 在run_sim.py中
obs_path = os.getenv("OBS_PERSIST_PATH")
if not obs_path:
    obs_path = "docs/obs-events.jsonl"

# 在http_server.py中
host = os.getenv("OBS_HTTP_HOST", "127.0.0.1")
```

**重构方案**:
```python
# brain/config/settings.py
from pydantic_settings import BaseSettings
from typing import Optional

class BrainSettings(BaseSettings):
    """系统配置(从环境变量加载)"""

    # ROS2配置
    ros2_mode: str = "sim"  # "sim" | "real"
    ros2_namespace: str = "/brain"

    # 可观测性
    obs_http_enable: bool = False
    obs_http_host: str = "127.0.0.1"
    obs_http_port: int = 8000
    obs_persist_path: str = "docs/obs-events.jsonl"
    obs_block: bool = False

    # LLM配置
    llm_provider: str = "qwen"  # "qwen" | "openai" | "none"
    llm_api_key: Optional[str] = None
    llm_base_url: Optional[str] = None
    llm_model: str = "qwen-plus"

    # RAG配置
    rag_backend: str = "file"  # "file" | "vector"
    rag_data_dir: str = "brain/knowledge/data"

    # 场景配置
    scenario_instruction: str = "拿那个蓝色盒子给我"

    class Config:
        env_prefix = ""  # 不使用前缀
        case_sensitive = False
        env_file = ".env"

# 全局单例
settings = BrainSettings()
```

**使用示例**:
```python
# brain/app/run_sim.py
from brain.config.settings import settings

# ✅ 类型安全,默认值明确
if settings.obs_http_enable:
    start_observability_server_in_thread(
        event_log=event_log,
        host=settings.obs_http_host,
        port=settings.obs_http_port
    )
```

---

## 4. 性能优化

### 4.1 RAG查询缓存

#### 4.1.1 问题: 相同query重复查询

**示例**:
```python
# 每次fetch_object都查询SOP RAG
hits = sop_rag.query("fetch_object")  # 重复查询相同内容
```

**重构方案**:
```python
# brain/knowledge/cached_rag.py
from functools import lru_cache
from typing import List
from .rag_ports import RagPort, RagHit

class CachedRagPort(RagPort):
    """带LRU缓存的RAG Wrapper"""

    def __init__(self, delegate: RagPort, cache_size: int = 128):
        self._delegate = delegate
        self._cache_size = cache_size

    @lru_cache(maxsize=128)
    def _cached_query(self, query_key: str, top_k: int) -> tuple:
        """缓存查询结果(tuple可哈希)"""
        hits = self._delegate.query(query_key, top_k)
        return tuple((h.doc_id, h.content, h.score, h.metadata) for h in hits)

    def query(self, query_text: str, top_k: int = 3) -> List[RagHit]:
        """查询(自动缓存)"""
        cached_tuple = self._cached_query(query_text, top_k)
        # 转回RagHit对象
        return [RagHit(doc_id=t[0], content=t[1], score=t[2], metadata=t[3])
                for t in cached_tuple]
```

**使用示例**:
```python
# brain/app/run_sim.py
from brain.knowledge.cached_rag import CachedRagPort

base_rag = FileBasedSopRag()
cached_rag = CachedRagPort(base_rag, cache_size=128)

shared["ports"]["sop_rag"] = cached_rag
```

**效果预估**:
- 缓存命中率: ~80% (重复intent_type多)
- 延迟降低: ~10ms → ~0.1ms (100倍)

### 4.2 异步IO优化

#### 4.2.1 问题: LLM调用阻塞主流程

**当前代码**:
```python
# IntentRefinerNode.exec() (同步)
res = llm.chat([...])  # 阻塞500ms+
```

**重构方案**:
```python
# brain/nodes/l1/async_intent_refiner.py
from pocketflow import AsyncNode
from brain.llm.ports import LlmPort

class AsyncLlmIntentRefinerNode(AsyncNode):
    """异步LLM意图精炼节点"""

    async def prep_async(self, shared):
        instruction = shared.get("current_instruction")
        entities = shared.get("Session_Context", {}).get("current_entities", {})
        llm = shared.get("ports", {}).get("llm")
        return instruction, entities, llm

    async def exec_async(self, inputs):
        instruction, entities, llm = inputs

        # 异步LLM调用
        if isinstance(llm, AsyncLlmPort):
            result = await llm.chat_async(messages=[...])
        else:
            # 降级: 同步调用(但在线程池中)
            result = await asyncio.to_thread(llm.chat, messages=[...])

        return Intent.model_validate_json(result.content)

    async def post_async(self, shared, prep_res, exec_res):
        shared["current_intent"] = exec_res
        return "default"
```

**LlmPort异步接口**:
```python
# brain/llm/ports.py
class AsyncLlmPort(ABC):
    @abstractmethod
    async def chat_async(self, messages: List[ChatMessage]) -> ChatResponse:
        pass
```

**效果**:
- 主流程不阻塞
- LLM调用并发执行(如多个澄清问题)

### 4.3 EventLog批量写入

#### 4.3.1 问题: 每个事件单独append

**当前代码**:
```python
# brain/observability/event_log.py
def append(self, event):
    with self._lock:
        self._events.append(event)
        if self._persist_path:
            self._persist(event)  # 每次都写文件
```

**重构方案**:
```python
# brain/observability/batched_event_log.py
import time
import threading
from typing import List

class BatchedEventLog:
    """批量写入的EventLog"""

    def __init__(self, delegate, batch_size: int = 10, flush_interval: float = 1.0):
        self._delegate = delegate
        self._batch_size = batch_size
        self._flush_interval = flush_interval

        self._buffer = []
        self._lock = threading.Lock()

        # 启动定时flush线程
        self._flush_thread = threading.Thread(target=self._periodic_flush, daemon=True)
        self._flush_thread.start()

    def append(self, event):
        """追加事件到缓冲区"""
        with self._lock:
            self._buffer.append(event)
            if len(self._buffer) >= self._batch_size:
                self._flush()

    def _flush(self):
        """批量写入"""
        if not self._buffer:
            return

        events = self._buffer[:]
        self._buffer.clear()

        # 批量写入delegate
        for event in events:
            self._delegate.append(event)

    def _periodic_flush(self):
        """定时flush"""
        while True:
            time.sleep(self._flush_interval)
            with self._lock:
                self._flush()
```

**效果预估**:
- IO次数降低: 10x
- 写入延迟: 稍有增加(最多1s),但总吞吐提升

---

## 5. 测试覆盖改进

### 5.1 单元测试补充清单

#### L1层

```python
# tests/test_entity_linker.py
import pytest
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.schemas.instruction import Instruction

def test_entity_linker_color_object():
    """测试: 识别颜色+物体"""
    node = EntityLinkerNode()
    shared = {"current_instruction": Instruction(
        type="text",
        content="拿那个红色盒子",
        timestamp=0.0,
        session_id="test"
    )}

    node.run(shared)

    entities = shared["Session_Context"]["current_entities"]
    assert entities["target"] == "红色_盒子"

def test_entity_linker_no_color():
    """测试: 仅物体无颜色"""
    ...

def test_entity_linker_with_location():
    """测试: 物体+位置"""
    ...
```

#### L2层

```python
# tests/test_conflict_analyzer.py
import pytest
from brain.nodes.l2.conflict_analyzer import ConflictAnalyzerNode
from brain.schemas.instruction import Intent
from brain.schemas.state import BrainState, BrainStatus

def test_conflict_analyzer_override_during_execution():
    """测试: 执行中收到新指令→override"""
    node = ConflictAnalyzerNode()
    shared = {
        "current_intent": Intent(intent_type="fetch_object", slots={}),
        "Global_State": {"brain_state": BrainState(status=BrainStatus.EXECUTING)}
    }

    route = node.run(shared)

    assert route == "override"
    assert shared["Global_State"]["interrupt_flag"] == True

def test_conflict_analyzer_clarify_unknown():
    """测试: 未知意图→clarify"""
    ...

def test_conflict_analyzer_idle_to_execute():
    """测试: IDLE状态正常流程→default"""
    ...
```

### 5.2 集成测试场景

```python
# tests/integration/test_interrupt_scenario.py
import pytest
from brain.app.run_sim import run_basic_scenario

def test_interrupt_and_replan():
    """
    集成测试: 打断与重规划完整流程

    场景:
    1. 开始执行"拿红色盒子"
    2. 执行到50%时发送"停下,去开门"
    3. 系统暂停,生成新序列
    4. 完成"开门"任务
    """
    # 启动系统
    shared = setup_test_shared()

    # 发送初始指令
    send_instruction(shared, "拿红色盒子")

    # 等待执行到50%
    wait_for_progress(shared, task_id="task_001", progress=0.5)

    # 发送打断指令
    send_instruction(shared, "停下,去开门")

    # 断言: 系统进入PAUSED
    assert get_brain_state(shared).status == BrainStatus.PAUSED

    # 断言: 生成新ActionSequence
    new_action_seq = shared["current_action_sequence"]
    assert new_action_seq.task_id != "task_001"

    # 等待完成
    wait_for_completion(shared)

    # 断言: 最终状态为IDLE
    assert get_brain_state(shared).status == BrainStatus.IDLE
```

### 5.3 测试工具建设

```python
# tests/fixtures/shared_factory.py
from brain.schemas.instruction import Instruction
from brain.schemas.state import BrainState
from tests.mocks import MockControllerPort, MockSafetyRag

def create_test_shared(
    instruction: Instruction = None,
    brain_state: BrainState = None,
    with_mocks: bool = True
) -> dict:
    """创建测试用SharedStore"""

    shared = {
        "Global_State": {
            "brain_state": brain_state or BrainState()
        },
        "Session_Context": {},
        "ports": {}
    }

    if instruction:
        shared["current_instruction"] = instruction

    if with_mocks:
        shared["ports"]["controller"] = MockControllerPort()
        shared["ports"]["safety_rag"] = MockSafetyRag()
        shared["ports"]["sop_rag"] = MockSopRag()

    return shared
```

```python
# tests/mocks.py
from brain.interfaces.controller_ports import ControllerPort
from brain.knowledge.rag_ports import SafetyRagPort, RagHit

class MockControllerPort(ControllerPort):
    """Mock控制器端口"""

    def __init__(self):
        self.sent_sequences = []

    def send_action_sequence(self, seq):
        self.sent_sequences.append(seq)
        return f"mock_goal_{len(self.sent_sequences)}"

    def cancel(self, task_id):
        pass

class MockSafetyRag(SafetyRagPort):
    """Mock安全RAG"""

    def __init__(self, rules: list = None):
        self.rules = rules or []

    def query(self, query_text, top_k=3):
        return [RagHit(
            doc_id=f"rule_{i}",
            content=rule,
            score=1.0,
            metadata={}
        ) for i, rule in enumerate(self.rules[:top_k])]
```

---

## 6. 文档与注释改进

### 6.1 节点文档模板

```python
class ExampleNode(Node):
    """
    [简短描述] 一句话说明节点职责

    职责:
    - 具体职责1 (如"从指令中提取实体")
    - 具体职责2 (如"查询RAG语义库对齐实体ID")

    输入依赖 (从shared读取):
    - current_instruction: Instruction, 当前用户指令
    - Session_Context.current_entities: dict, 已识别的实体

    输出影响 (写入shared):
    - Session_Context.current_entities: dict, 更新后的实体字典

    路由输出:
    - "default": 默认路径,进入下一节点

    示例:
        >>> shared = {"current_instruction": Instruction(...)}
        >>> node = ExampleNode()
        >>> route = node.run(shared)
        >>> assert route == "default"
        >>> assert "target" in shared["Session_Context"]["current_entities"]

    依赖:
    - brain.knowledge.rag_ports.SemanticRagPort (可选,用于实体对齐)

    异常:
    - 不抛出异常,失败时返回空dict

    性能:
    - 典型延迟: ~5ms (regex匹配)
    - RAG查询时: ~20ms
    """

    def prep(self, shared):
        ...
```

### 6.2 Flow文档模板

```python
def create_example_flow() -> Flow:
    """
    [Flow名称] Flow用途简述

    触发条件:
    - 条件1 (如"用户指令意图不明")
    - 条件2 (如"L2层返回'clarify'路由标签")

    节点序列:
        GenerateQuestionNode → TtsNode → WaitInputNode

    预期输出:
    - shared["clarification_result"]: str, 用户澄清后的回答
    - 返回路由标签: "continue" | "cancel"

    相关文档:
    - 设计文档: docs/plans/2026-01-23-l1-intent-routing-design.md
    - 需求: PRD-2026-01-22-002 REQ-005 (主动澄清流程)

    示例:
        >>> flow = create_clarification_flow()
        >>> shared = setup_test_shared(intent=Intent(needs_clarification=True))
        >>> flow.run(shared)
        >>> assert "clarification_result" in shared
    """
    ...
```

---

## 7. 重构实施路线图

### Phase 1: 稳定核心 (Week 1-2)

**目标**: 解除阻塞,建立测试基础

| 任务 | 优先级 | 工作量 | 验收标准 |
|------|-------|-------|---------|
| 补充L1/L2/L3单元测试 | P0 | 5天 | 覆盖率>60% |
| SharedStore版本控制 | P1 | 2天 | 竞态测试通过 |
| 错误处理规范化 | P2 | 2天 | 所有异常有明确类型 |

**Week 1**:
- [ ] Day 1-2: 编写测试工具库(fixtures/mocks)
- [ ] Day 3-5: 补充L1/L2/L3单元测试

**Week 2**:
- [ ] Day 1-2: 实现VersionedDict
- [ ] Day 3-4: 迁移关键路径到版本控制
- [ ] Day 5: 定义异常类型+错误处理重构

### Phase 2: 补全功能 (Week 3-5)

**目标**: RAG/L4/LLM完整集成

| 任务 | 优先级 | 工作量 | 验收标准 |
|------|-------|-------|---------|
| FileRAG实现+数据准备 | P0 | 3天 | 10条SOP+20条规则 |
| L4 Replan Flow集成 | P0 | 5天 | 打断场景端到端可演示 |
| LLM调用点补全 | P1 | 3天 | Stitcher/ClarifyFlow集成LLM |

**Week 3**:
- [ ] 准备RAG数据集(SOP/Safety JSON)
- [ ] 实现FileBasedRag
- [ ] 集成到SupervisorFSM/SafetyValidator

**Week 4**:
- [ ] 实现VlmSnapshotNode/StitcherNode
- [ ] 串联Replan Flow
- [ ] 集成到Main Flow

**Week 5**:
- [ ] LLM异步化(AsyncLlmIntentRefiner)
- [ ] Stitcher集成LLM
- [ ] ClarifyFlow话术生成集成LLM

### Phase 3: 生产就绪 (Week 6-8)

**目标**: 真实集成,性能优化

| 任务 | 优先级 | 工作量 | 验收标准 |
|------|-------|-------|---------|
| 真实ROS2桥接 | P1 | 5天 | 可连接真实Controller |
| resume_point恢复机制 | P1 | 3天 | 中断后可恢复 |
| 性能优化(缓存/批量) | P2 | 3天 | 延迟降低30%+ |

**Week 6**:
- [ ] 实现Ros2RealControllerPort
- [ ] 定义brain_msgs (ROS2消息定义)
- [ ] 集成测试(仿真vs真实切换)

**Week 7**:
- [ ] resume_point字段设计
- [ ] SupervisorFSM保存恢复点
- [ ] 恢复逻辑实现

**Week 8**:
- [ ] RAG查询缓存
- [ ] EventLog批量写入
- [ ] 压力测试+性能调优

### Phase 4: 优化提升 (Week 9+)

**目标**: 监控,向量RAG,文档完善

| 任务 | 优先级 | 工作量 |
|------|-------|-------|
| 性能监控仪表盘 | P3 | 3天 |
| 向量数据库RAG | P1 | 5天 |
| 配置管理规范化 | P2 | 1天 |
| 文档同步更新 | P3 | 2天 |

---

## 8. 重构检查清单

### 8.1 每次重构前

- [ ] **是否有对应的测试覆盖?**
  - 如无,先补充测试
  - 确保重构不引入回归

- [ ] **是否会破坏现有接口?**
  - 如是,保留旧接口并标记@deprecated
  - 至少保留1个版本过渡期

- [ ] **是否需要数据迁移?**
  - 如SharedStore结构变化
  - 准备迁移脚本

- [ ] **是否通知相关开发者?**
  - 影响多个组件时需同步

### 8.2 重构完成后

- [ ] **所有测试通过?**
  - 单元测试
  - 集成测试
  - 手动场景测试

- [ ] **性能无退化?**
  - 对比重构前后延迟
  - 检查内存/CPU使用

- [ ] **文档已更新?**
  - 架构文档
  - API文档
  - 注释

- [ ] **代码已review?**
  - 至少1人review
  - 确认符合规范

### 8.3 质量门禁

**禁止合并的情况**:
- ❌ 测试覆盖率下降超过5%
- ❌ 关键路径延迟增加超过10%
- ❌ 引入新的TODO/FIXME超过3个
- ❌ 文档未同步更新

**建议延后的情况**:
- ⚠️ 代码复杂度显著增加
- ⚠️ 引入新的外部依赖
- ⚠️ 大规模接口变更(>10个文件)

---

## 9. 总结与建议

### 9.1 关键重构优先级

**立即执行** (Week 1-2):
1. ✅ **补充单元测试** (保护后续重构)
2. ✅ **SharedStore并发控制** (修复竞态风险)
3. ✅ **错误处理规范化** (提升健壮性)

**短期目标** (Week 3-5):
1. ✅ **RAG数据准备+实现** (解除功能阻塞)
2. ✅ **L4完整集成** (实现核心场景)
3. ✅ **LLM调用点补全** (提升智能化)

**中长期目标** (Week 6-8):
1. ✅ **真实ROS2集成** (生产环境就绪)
2. ✅ **性能优化** (缓存/批量/异步)
3. ✅ **恢复机制** (中断续传)

### 9.2 重构原则重申

1. **渐进式优于革命式**: 小步快跑,持续集成
2. **测试先行**: 无测试保护不做重构
3. **接口稳定**: 不轻易破坏调用方
4. **文档同步**: 代码即文档

### 9.3 风险提示

**高风险重构** (需谨慎):
- SharedStore结构变更 (影响所有节点)
- Flow路由逻辑变更 (影响控制流)
- Schema字段删除 (可能破坏序列化)

**建议策略**:
- 先在feature分支验证
- 小范围灰度(仅部分场景)
- 保留回滚方案

---

## 10. 附录

### 10.1 推荐工具

| 工具 | 用途 | 命令 |
|------|------|------|
| **pytest** | 单元测试 | `pytest tests/ -v` |
| **coverage** | 测试覆盖率 | `pytest --cov=brain tests/` |
| **black** | 代码格式化 | `black brain/` |
| **mypy** | 类型检查 | `mypy brain/` |
| **pylint** | 代码质量检查 | `pylint brain/` |

### 10.2 代码规范

**命名规范**:
- 类名: `PascalCase` (如`EntityLinkerNode`)
- 函数/变量: `snake_case` (如`get_brain_state`)
- 常量: `UPPER_SNAKE_CASE` (如`MAX_RETRIES`)
- 私有成员: `_leading_underscore` (如`_cached_query`)

**文件结构**:
```python
# 导入顺序:
# 1. 标准库
import os
import time

# 2. 第三方库
import pydantic
from pocketflow import Node

# 3. 本地模块
from brain.schemas.state import BrainState
from brain.utils.shared_helpers import get_brain_state
```

**函数长度**:
- 函数不超过50行
- 超过则拆分为子函数

**注释规范**:
- 公共API必须有docstring
- 复杂逻辑必须有inline注释
- TODO必须带责任人与日期

---

**文档维护**:
- 随重构进度定期更新
- 新增重构模式补充到本指南
- 定期回顾重构效果

**反馈渠道**:
- 重构建议: 提交Issue with tag "refactoring"
- 重构经验分享: 更新本文档附录

---

**文档结束**
