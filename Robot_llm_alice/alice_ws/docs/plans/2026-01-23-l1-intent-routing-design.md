# L1 意图路由层设计方案

## 一、设计决策汇总

| 决策项 | 选择 |
|--------|------|
| 意图识别目标 | 任务路由（非动作拆分） |
| SVO 解析方式 | HanLP 2.x 依存分析 + LLM 歧义消解 |
| RAG 路由策略 | 组合路由（每种意图对应固定 RAG 组合） |
| 多意图排序 | 安全优先 > 依赖优先 > 语序优先 |
| 多意图执行 | 串行为主 + 可选并行 |
| 意图依赖传递 | 显式引用 + 简化语法（^ 符号） |
| SOP 存储结构 | 结构化 DAG（节点+边） |
| DAG 判定节点 | 混合模式（规则 + LLM） |
| 规则表达式 | 带函数调用（方案2） |
| Slot 模板语法 | 混合模式（! 必填，\| 默认值） |
| SOP 版本管理 | 任务隔离（绑定启动时版本） |
| 异常恢复 | 智能恢复（感知 + LLM 决策） |
| 未来优化 | 可加 BGE3 做 Fast Path |

---

## 二、整体架构

```
用户指令
    │
    ▼
┌──────────────────────────────────────────────────────────┐
│                     L1 意图路由层                         │
│                                                          │
│  ┌─────────────┐   ┌─────────────┐   ┌───────────────┐  │
│  │ SVO 解析器  │ → │ 意图分类器  │ → │ 多意图排序器  │  │
│  │  (HanLP)    │   │ (规则+LLM)  │   │               │  │
│  └─────────────┘   └─────────────┘   └───────┬───────┘  │
│                                              │          │
│                                              ▼          │
│                                      ┌─────────────┐    │
│                                      │ RAG 路由器  │    │
│                                      └──────┬──────┘    │
└─────────────────────────────────────────────┼───────────┘
                                              │
                    ┌─────────────────────────┼─────────────────────────┐
                    ▼                         ▼                         ▼
             ┌───────────┐             ┌───────────┐             ┌───────────┐
             │  SopRag   │             │ SafetyRag │             │OntologyRag│
             │  (DAG)    │             │           │             │           │
             └───────────┘             └───────────┘             └───────────┘
```

---

## 三、核心数据结构

### 3.1 SVO 解析结果

```python
@dataclass
class SvoUnit:
    """SVO 原子单元"""
    predicate: str              # 谓语动词
    agent: Optional[str]        # 施事（主语）
    theme: Optional[str]        # 受事（宾语）
    goal: Optional[str]         # 目标/终点
    source: Optional[str]       # 起点
    instrument: Optional[str]   # 工具
    raw_span: str               # 原始文本片段
```

### 3.2 路由后的意图

```python
@dataclass
class RoutedIntent:
    """路由后的意图"""
    id: str                     # 意图ID，用于依赖引用
    intent_type: str            # fetch_object, open_door, etc.
    slots: Dict[str, Any]       # 从 SVO 提取的槽位
    confidence: float           # 置信度
    priority: int               # 执行优先级 (0=最高)
    rag_targets: List[str]      # 要查询的 RAG 类型
    svo_source: SvoUnit         # 来源 SVO
    execution_mode: str = "serial"  # "serial" | "parallel"
    depends_on: Optional[str] = None  # 依赖的前置意图ID
```

### 3.3 L1 输出

```python
@dataclass
class IntentRoutingResult:
    """L1 输出"""
    intents: List[RoutedIntent] # 排序后的意图列表
    needs_clarification: bool   # 是否需要澄清
    clarification_reason: Optional[str]
```

---

## 四、SOP DAG 结构

### 4.1 节点类型

```python
class NodeType(str, Enum):
    ACTION = "action"           # 动作节点
    DECISION = "decision"       # 判定节点
    SUBFLOW = "subflow"         # 子流程引用
    END = "end"                 # 结束节点
```

### 4.2 判定条件类型

```python
class ConditionType(str, Enum):
    RULE = "rule"               # 规则表达式
    LLM_EVAL = "llm_eval"       # LLM 动态判定
```

### 4.3 DAG 节点

```python
@dataclass
class SopNode:
    id: str
    type: NodeType
    description: str            # 节点描述

    # ACTION 节点
    action_type: Optional[str]  # 对应的 action 类型
    params: Optional[Dict]      # 动作参数（支持模板语法）
    next: Optional[str]         # 下一节点 ID

    # DECISION 节点
    condition: Optional[str]    # 条件表达式或自然语言描述
    condition_type: Optional[ConditionType]
    if_true: Optional[str]      # 条件为真时的下一节点
    if_false: Optional[str]     # 条件为假时的下一节点

    # SUBFLOW 节点
    subflow_id: Optional[str]   # 引用的子流程 ID
```

### 4.4 SOP DAG

```python
@dataclass
class SopDag:
    id: str
    name: str
    intent_type: str            # 对应的意图类型
    version: str                # 版本号
    entry_node: str             # 入口节点 ID
    nodes: Dict[str, SopNode]   # 节点映射
    metadata: Dict[str, Any]    # 元数据（作者、创建时间等）
```

---

## 五、模板语法规范

### 5.1 Slot 取值语法

```python
# 基础取值
"${slots.theme}"                    # 从当前意图 slots 取值

# 嵌套取值
"${slots.location.room}"            # 支持嵌套

# 数组索引
"${slots.targets[0]}"               # 支持数组

# 必填标记（缺失时触发澄清）
"${slots.theme!}"                   # ! 表示必填

# 默认值（缺失时使用默认）
"${slots.speed | 'normal'}"         # | 后是默认值

# 组合使用
"${slots.hand | 'auto'}"            # 可选，有默认值
```

### 5.2 意图依赖引用语法

```python
# 从直接前置意图继承
"^theme"                            # 继承前置意图的 theme

# 从指定意图继承
"^i1.theme"                         # 从意图 i1 继承 theme
"^i2.result.grasped_object"         # 从意图 i2 的执行结果继承
```

---

## 六、规则表达式语法

### 6.1 支持的运算符

```python
# 比较运算符
<, >, ==, !=, <=, >=

# 逻辑运算符
AND, OR, NOT

# 成员运算符
IN
```

### 6.2 支持的函数

```python
# 距离计算
distance_to(point_a, point_b) -> float

# 列表操作
contains(list, item) -> bool
count(list) -> int

# 状态检查
is_empty(value) -> bool
exists(path) -> bool
```

### 6.3 变量来源

```python
# 从 shared 状态树点号取值
object.distance              # shared["object"]["distance"]
gripper.free                 # shared["gripper"]["free"]
slots.theme                  # 当前意图的 slots["theme"]
```

### 6.4 示例

```python
# 简单比较
"object.distance < 1.0"

# 逻辑组合
"gripper.free == True AND object.reachable == True"

# 函数调用
"distance_to(robot.position, object.position) < arm.max_reach"

# 列表检查
"contains(detected_objects, slots.theme)"
```

---

## 七、配置表

### 7.1 RAG 路由映射

```python
INTENT_RAG_ROUTING = {
    # 物体操作类
    "fetch_object":    ["sop", "safety", "ontology"],
    "release_object":  ["sop", "safety"],
    "move_object":     ["sop", "safety", "ontology"],

    # 导航类
    "navigate":        ["sop", "semantic"],
    "follow":          ["sop", "safety"],

    # 交互类
    "open_door":       ["sop", "safety"],
    "close_door":      ["sop", "safety"],

    # 紧急类
    "stop":            ["safety"],
    "emergency":       ["safety"],

    # 查询类
    "query":           ["semantic", "ontology"],

    # 兜底
    "unknown":         ["semantic"],
}
```

### 7.2 谓语动词映射

```python
PREDICATE_INTENT_MAP = {
    # fetch_object
    "拿": "fetch_object",
    "取": "fetch_object",
    "递": "fetch_object",
    "拿来": "fetch_object",
    "拿过来": "fetch_object",
    "给我": "fetch_object",

    # release_object
    "放": "release_object",
    "放下": "release_object",
    "扔": "release_object",
    "丢": "release_object",

    # navigate
    "去": "navigate",
    "走": "navigate",
    "到": "navigate",
    "过来": "navigate",

    # open_door / close_door
    "开": "open_door",
    "打开": "open_door",
    "关": "close_door",
    "关闭": "close_door",

    # stop
    "停": "stop",
    "别动": "stop",
    "急停": "stop",
    "停止": "stop",
}
```

### 7.3 意图优先级

```python
INTENT_PRIORITY = {
    # 紧急类 - 最高优先级
    "emergency": 0,
    "stop": 0,

    # 安全相关
    "release_object": 1,  # 可能涉及危险物品

    # 常规操作
    "fetch_object": 2,
    "open_door": 2,
    "close_door": 2,
    "navigate": 2,

    # 查询类 - 最低优先级
    "query": 3,
    "unknown": 3,
}
```

---

## 八、多意图排序规则

### 8.1 排序优先级

1. **安全优先** — `emergency`、`stop` 等意图始终排在最前
2. **依赖优先** — 有依赖关系的意图按依赖顺序排列
3. **语序优先** — 无依赖时保持用户表达的顺序

### 8.2 执行模式判定

```python
def determine_execution_mode(intent, prev_intents):
    # 检查是否有资源依赖
    if intent.depends_on:
        return "serial"

    # 检查是否有物理资源冲突
    if has_resource_conflict(intent, prev_intents):
        return "serial"

    # 无冲突可并行
    return "parallel"
```

---

## 九、任务执行与恢复

### 9.1 任务检查点

```python
@dataclass
class TaskCheckpoint:
    task_id: str
    sop_id: str
    sop_version: str                # 绑定的 SOP 版本
    current_node: str
    slots: Dict[str, Any]
    node_results: Dict[str, Any]    # 已完成节点的输出
    physical_state_snapshot: Dict   # 中断时的物理状态快照
    timestamp: float
```

### 9.2 智能恢复流程

```
重启
  │
  ▼
┌─────────────────┐
│ 1. 加载检查点   │
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ 2. 快速状态检查 │ ← 规则判定：关键状态是否一致
└────────┬────────┘
         │
    一致? ──是──▶ 断点恢复（从 current_node 继续）
         │
        否
         ▼
┌─────────────────┐
│ 3. 环境感知     │ ← 传感器扫描当前状态
└────────┬────────┘
         │
         ▼
┌─────────────────┐
│ 4. LLM 决策     │ ← 判断从哪个节点继续 / 是否从头
└────────┬────────┘
         │
         ▼
    恢复执行 或 从头开始
```

---

## 十、SOP DAG 示例

### fetch_object（取物标准流程）

```python
fetch_object_sop = SopDag(
    id="sop_fetch_object_v1",
    name="取物标准流程",
    intent_type="fetch_object",
    version="1.0.0",
    entry_node="locate",
    nodes={
        "locate": SopNode(
            id="locate",
            type=NodeType.ACTION,
            description="定位目标物体",
            action_type="perception.locate_object",
            params={"target": "${slots.theme!}"},
            next="check_reachable"
        ),
        "check_reachable": SopNode(
            id="check_reachable",
            type=NodeType.DECISION,
            description="判断物体是否可达",
            condition="distance_to(robot.position, object.position) < arm.max_reach AND NOT obstacle.blocking",
            condition_type=ConditionType.RULE,
            if_true="approach",
            if_false="plan_detour"
        ),
        "plan_detour": SopNode(
            id="plan_detour",
            type=NodeType.ACTION,
            description="规划绕行路径",
            action_type="navigation.plan_path",
            params={"avoid_obstacles": True},
            next="approach"
        ),
        "approach": SopNode(
            id="approach",
            type=NodeType.ACTION,
            description="接近目标物体",
            action_type="navigation.move_to",
            params={"target": "${object.position}"},
            next="grasp"
        ),
        "grasp": SopNode(
            id="grasp",
            type=NodeType.ACTION,
            description="执行抓取",
            action_type="manipulation.grasp",
            params={
                "target": "${slots.theme!}",
                "hand": "${slots.instrument | 'auto'}",
                "speed": "${slots.speed | 'normal'}"
            },
            next="check_grasp"
        ),
        "check_grasp": SopNode(
            id="check_grasp",
            type=NodeType.DECISION,
            description="判断抓取是否成功",
            condition="gripper.holding_object == True",
            condition_type=ConditionType.RULE,
            if_true="complete",
            if_false="retry_or_report"
        ),
        "retry_or_report": SopNode(
            id="retry_or_report",
            type=NodeType.DECISION,
            description="判断是否应该重试",
            condition="重试次数是否已超过3次，物体状态是否发生变化，是否有其他阻碍因素",
            condition_type=ConditionType.LLM_EVAL,
            if_true="grasp",
            if_false="report_failure"
        ),
        "report_failure": SopNode(
            id="report_failure",
            type=NodeType.ACTION,
            description="上报抓取失败",
            action_type="system.report_failure",
            params={"reason": "grasp_failed", "task": "${slots.theme}"},
            next="end_fail"
        ),
        "complete": SopNode(
            id="complete",
            type=NodeType.END,
            description="任务完成"
        ),
        "end_fail": SopNode(
            id="end_fail",
            type=NodeType.END,
            description="任务失败"
        ),
    },
    metadata={
        "author": "system",
        "created_at": "2026-01-23",
        "description": "机器人取物的标准操作流程"
    }
)
```

---

## 十一、文件结构

```
brain/
├── nodes/l1/
│   ├── __init__.py
│   ├── entity_linker.py       # 现有：实体链接
│   ├── intent_refiner.py      # 重构 → 意图路由主节点
│   ├── svo_parser.py          # 新增：HanLP SVO 解析
│   ├── intent_classifier.py   # 新增：规则+LLM 意图分类
│   └── intent_sorter.py       # 新增：多意图排序
├── schemas/
│   ├── state.py               # 现有
│   ├── instruction.py         # 现有
│   ├── svo.py                 # 新增：SVO 数据结构
│   ├── intent_routing.py      # 新增：路由结果数据结构
│   └── sop_dag.py             # 新增：SOP DAG 数据结构
├── knowledge/
│   ├── rag_ports.py           # 现有
│   ├── rag_stub.py            # 现有
│   └── sop_store.py           # 新增：SOP DAG 存储/检索
├── execution/
│   ├── dag_executor.py        # 新增：DAG 执行引擎
│   ├── rule_evaluator.py      # 新增：规则表达式求值器
│   ├── template_resolver.py   # 新增：模板语法解析器
│   └── checkpoint_manager.py  # 新增：检查点管理
└── config/
    ├── intent_routing.py      # 新增：意图→RAG映射配置
    └── predicate_map.py       # 新增：谓语→意图映射表
```

---

## 十二、依赖项

```
# requirements.txt 新增
hanlp>=2.1.0                   # 中文 NLP（SVO 解析）
```

---

## 十三、后续优化路径

1. **Fast Path 优化** — 加入 BGE3 做语义向量路由，减少 HanLP 调用
2. **规则表达式扩展** — 支持更多函数、算术运算
3. **SOP 可视化编辑器** — 提供 DAG 图形化编辑界面
4. **多版本 A/B 测试** — 支持同一意图的多个 SOP 版本并行测试
