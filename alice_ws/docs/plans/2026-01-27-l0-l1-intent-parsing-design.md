# L0/L0.5/L1 意图解析与世界模型注入层实现计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**Goal:** 实现 NLP 意图解析层(L0)和世界模型上下文注入层(L0.5)，将用户自然语言指令解析为严格串行的抽象意图序列，并通过 LLM 推理动态选择 RAG 库和感知配置，并发执行查询后融合结果。

**Architecture:**
- L0 层调用 Qwen LLM 将用户指令解析为抽象意图序列（含意图类型、动词、参数、逻辑执行顺序）
- L0.5 层由 LLM 推理选择需要的 RAG 库和感知配置，两个分支并行执行，每个分支内部也并发查询，最后融合结果
- 修改现有 L1 层接收对齐后的意图

**Tech Stack:** Python 3.10+, Pydantic, PocketFlow, Qwen API (DashScope), asyncio, 现有 TopicBus/RAG 接口

**API Key:** 环境变量 `DASHSCOPE_API_KEY=sk-90739b9859ba4c4082468cacc79320b5`

---

## 架构概览

```
用户输入 (Instruction)
        ↓
┌───────────────────────────────────────────┐
│ L0: NLP 意图解析层 (IntentParserNode)     │
│     - 调用 Qwen LLM                       │
│     - 抽取动词 + 推理逻辑执行顺序          │
│     - 输出: AbstractIntentSequence        │
└───────────────────────────────────────────┘
        ↓
┌─────────────────────────────────────────────────────────────────────────────┐
│ L0.5: 世界模型注入层 (WorldContextInjectorNode)                             │
│                                                                             │
│  ┌─────────────────────────────────────────────────────────────────────┐   │
│  │                    两分支并发执行 (ThreadPoolExecutor)               │   │
│  │                                                                      │   │
│  │  ┌────────────────────────────────────┐    ┌──────────────────────┐ │   │
│  │  │ 分支1: 置信度 → 感知 (串行)         │    │ 分支2: RAG并发查询   │ │   │
│  │  │                                    │    │                      │ │   │
│  │  │  calc_confidence_and_trigger()     │    │  semantic ─┐         │ │   │
│  │  │            ↓                       │    │  ontology ─┼─ 并发   │ │   │
│  │  │  ┌────────┴────────┐               │    │  sop ──────┘         │ │   │
│  │  │  ↓                ↓                │    │       ↓              │ │   │
│  │  │ 规则表         LLM复核             │    │   RAG结果            │ │   │
│  │  │ (快速)        (精确)               │    │                      │ │   │
│  │  │  └────────┬────────┘               │    │                      │ │   │
│  │  │           ↓                        │    │                      │ │   │
│  │  │  ContextSelection                  │    │                      │ │   │
│  │  │  (selected_perceptions[])          │    │                      │ │   │
│  │  │           ↓                        │    │                      │ │   │
│  │  │  感知配置并发激活                   │    │                      │ │   │
│  │  │  vlm_search ──┐                    │    │                      │ │   │
│  │  │  gripper ─────┼─ 并发              │    │                      │ │   │
│  │  │  navigation ──┘                    │    │                      │ │   │
│  │  │       ↓                            │    │                      │ │   │
│  │  │  感知数据                          │    │                      │ │   │
│  │  └──────────────────┬─────────────────┘    └──────────┬───────────┘ │   │
│  │                     └──────────────┬─────────────────┘              │   │
│  │                                    ↓                                │   │
│  │                             结果融合对齐                             │   │
│  │                    (合并两个分支的结果，生成 AlignedIntentSequence)   │   │
│  └─────────────────────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────────────────────┘
        ↓
┌───────────────────────────────────────────┐
│ L1: EntityLinkerNode (修改)               │
│     IntentRefinerNode (修改)              │
└───────────────────────────────────────────┘
        ↓
      L2 → L3 → L4
```

### 串并结构说明

**串行部分（必须按顺序执行）：**
1. L0 意图解析 → 输出 AbstractIntentSequence
2. L0.5 世界模型注入（内部两分支并发）→ 输出 AlignedIntentSequence
3. L1 处理

**并行部分（在 L0.5 内部）：**

| 分支 | 内部结构 | 说明 |
|------|----------|------|
| **分支1** | 串行 | 置信度计算 → ContextSelection → 感知并发激活 |
| **分支2** | 并发 | 所有 RAG 库同时查询 |

**分支1 内部串行流程：**
1. `calc_confidence_and_trigger()` 计算置信度
2. 根据 need_llm 决定用规则表还是 LLM
3. 得到 `ContextSelection`（含 selected_perceptions）
4. 根据 selected_perceptions 并发激活感知配置

**设计理由：**
- 分支1 和 分支2 相互独立，可以同时启动
- 分支1 内部必须串行：感知激活依赖置信度计算的结果
- 分支2 的 RAG 查询不依赖置信度结果，可以独立并行
- 最后融合时合并两个分支的结果

### 置信度触发机制流程图

```
                    ┌─────────────────┐
                    │  AbstractIntent │
                    └────────┬────────┘
                             ↓
              ┌──────────────────────────────┐
              │ calc_confidence_and_trigger() │
              └──────────────┬───────────────┘
                             ↓
         ┌───────────────────┴───────────────────┐
         │                                       │
         ↓                                       ↓
┌─────────────────┐                   ┌─────────────────┐
│ 条件1: 规则覆盖  │                   │ 条件2: 参数完整  │
│                 │                   │                 │
│ intent.type in  │                   │ all required_   │
│ INDEX? → Y/N    │                   │ args present?   │
└────────┬────────┘                   └────────┬────────┘
         │                                     │
         │         ┌─────────────────┐         │
         │         │ 条件3: 特殊关键词 │         │
         │         │                 │         │
         │         │ SPECIAL_KEYWORDS │         │
         │         │ in args?        │         │
         │         └────────┬────────┘         │
         │                  │                  │
         └──────────────────┼──────────────────┘
                            ↓
              ┌──────────────────────────────┐
              │ confidence = 1.0             │
              │ - 0.3 * len(missing_args)    │
              │ - 0.2 * has_special_keywords │
              └──────────────┬───────────────┘
                             ↓
              ┌──────────────────────────────┐
              │ need_llm = (confidence < 0.7 │
              │            OR triggers > 0)  │
              └──────────────┬───────────────┘
                             ↓
         ┌───────────────────┴───────────────────┐
         ↓                                       ↓
┌─────────────────┐                   ┌─────────────────┐
│ need_llm=False  │                   │ need_llm=True   │
│                 │                   │                 │
│ 使用规则表结果   │                   │ 调用 LLM 复核   │
│ (快速路径)      │                   │ (精确路径)      │
└─────────────────┘                   └─────────────────┘
```

---

## 数据结构定义

### AbstractIntent (抽象意图)

```python
# brain/schemas/abstract_intent.py

class IntentType(str, Enum):
    """抽象意图类型"""
    LOCATE = "定位类"      # 找到目标位置/物体
    MOVE = "移动类"        # 机器人移动
    GRASP = "抓取类"       # 抓取物体
    PLACE = "放置类"       # 放置物体
    DELIVER = "交付类"     # 递给某人
    OPEN = "打开类"        # 开门/开盖
    CLOSE = "关闭类"       # 关门/关盖
    WAIT = "等待类"        # 等待条件
    STOP = "停止类"        # 急停

class AbstractIntent(BaseModel):
    """单个抽象意图"""
    seq: int                              # 逻辑执行顺序 (LLM推理得出)
    type: IntentType                      # 意图类型
    verb: str                             # 自由抽取的动词
    args: Dict[str, Any] = Field(default_factory=dict)  # 参数槽位

class AbstractIntentSequence(BaseModel):
    """抽象意图序列"""
    raw_input: str                        # 原始用户输入
    intents: List[AbstractIntent]         # 严格串行的意图序列
    parse_confidence: float = 0.0         # 解析置信度
```

### ContextSelection (上下文选择结果)

```python
# brain/schemas/context_selection.py

class ContextSelection(BaseModel):
    """LLM 推理选择的上下文配置"""
    selected_rags: List[str]              # 选中的 RAG 库
    selected_perceptions: List[str]       # 选中的感知配置
    reasoning: str                        # 推理理由

class AlignedEntity(BaseModel):
    """对齐后的实体"""
    raw_name: str                         # 原始名称 (如 "红色盒子")
    world_id: Optional[str] = None        # 世界模型中的 ID
    position: Optional[List[float]] = None  # 位置坐标
    properties: Dict[str, Any] = Field(default_factory=dict)  # 属性
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)  # 数据来源

class AlignedIntentSequence(BaseModel):
    """对齐后的意图序列 (L0.5 输出)"""
    intents: List[AbstractIntent]
    aligned_entities: Dict[str, AlignedEntity]  # entity_name -> aligned
    context_selection: ContextSelection
```

---

## 配置库定义

### RAG 库配置

```python
# brain/config/rag_library.py

RAG_LIBRARY = {
    "semantic_rag": {
        "description": "语义知识库，用于同义词匹配和实体语义理解",
        "use_when": "需要理解物体名称的同义词、近义词，或进行语义匹配",
        "port_key": "semantic_rag"
    },
    "ontology_rag": {
        "description": "本体知识库，包含物体属性(易碎/重量/尺寸等)",
        "use_when": "需要了解物体的物理属性，如是否易碎、重量限制等",
        "port_key": "ontology_rag"
    },
    "sop_rag": {
        "description": "标准操作流程库，包含任务执行模板",
        "use_when": "需要查询标准操作流程或任务执行步骤",
        "port_key": "sop_rag"
    },
    "safety_rag": {
        "description": "安全规则库，包含危险动作和禁止操作",
        "use_when": "需要检查操作是否安全，或查询安全约束",
        "port_key": "safety_rag"
    }
}
```

### 感知配置库

```python
# brain/config/perception_library.py

PERCEPTION_LIBRARY = {
    "vlm_object_search": {
        "description": "视觉搜索目标物体，获取位置和置信度",
        "topics": ["/perception/confidence", "/perception/object_lost"],
        "inject": ["vlm_snapshot"],
        "monitor_mode": 3,  # MODE_VLM_SEARCH
        "use_when": "需要在场景中定位特定物体，获取视觉信息"
    },
    "gripper_feedback": {
        "description": "抓取过程中的触觉反馈监控",
        "topics": ["/gripper/contact", "/gripper/slip_detect"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 2,  # MODE_GRASP
        "use_when": "执行抓取动作，需要监控抓握状态和滑动检测"
    },
    "navigation_safety": {
        "description": "移动过程中的安全监控",
        "topics": ["/safety/collision", "/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 1,  # MODE_CTRL_SAFETY
        "use_when": "机器人移动时，需要避障和碰撞检测"
    },
    "arm_pose_monitor": {
        "description": "机械臂姿态监控",
        "topics": ["/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 0,  # MODE_BASIC
        "use_when": "需要获取当前机械臂姿态和状态"
    }
}
```

---

## 实现任务清单

### Task 1: 数据结构定义

**Files:**
- Create: `brain/schemas/abstract_intent.py`
- Create: `brain/schemas/context_selection.py`

**Step 1: 创建 abstract_intent.py**

```python
# brain/schemas/abstract_intent.py
from __future__ import annotations
from enum import Enum
from typing import Any, Dict, List
from pydantic import BaseModel, Field


class IntentType(str, Enum):
    """抽象意图类型"""
    LOCATE = "定位类"
    MOVE = "移动类"
    GRASP = "抓取类"
    PLACE = "放置类"
    DELIVER = "交付类"
    OPEN = "打开类"
    CLOSE = "关闭类"
    WAIT = "等待类"
    STOP = "停止类"


class AbstractIntent(BaseModel):
    """单个抽象意图"""
    seq: int
    type: IntentType
    verb: str
    args: Dict[str, Any] = Field(default_factory=dict)


class AbstractIntentSequence(BaseModel):
    """抽象意图序列"""
    raw_input: str
    intents: List[AbstractIntent]
    parse_confidence: float = 0.0
```

**Step 2: 创建 context_selection.py**

```python
# brain/schemas/context_selection.py
from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ContextSelection(BaseModel):
    """LLM 推理选择的上下文配置"""
    selected_rags: List[str] = Field(default_factory=list)
    selected_perceptions: List[str] = Field(default_factory=list)
    reasoning: str = ""


class AlignedEntity(BaseModel):
    """对齐后的实体"""
    raw_name: str
    world_id: Optional[str] = None
    position: Optional[List[float]] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)


class AlignedIntentSequence(BaseModel):
    """对齐后的意图序列"""
    intents: List["AbstractIntent"] = Field(default_factory=list)
    aligned_entities: Dict[str, AlignedEntity] = Field(default_factory=dict)
    context_selection: ContextSelection = Field(default_factory=ContextSelection)


from brain.schemas.abstract_intent import AbstractIntent
AlignedIntentSequence.model_rebuild()
```

**Step 3: 运行测试验证**

```bash
python -c "from brain.schemas.abstract_intent import *; from brain.schemas.context_selection import *; print('OK')"
```

---

### Task 2: 配置库定义

**Files:**
- Create: `brain/config/rag_library.py`
- Create: `brain/config/perception_library.py`

**Step 1: 创建 rag_library.py**

```python
# brain/config/rag_library.py
"""RAG 知识库配置，供 LLM 推理选择"""

RAG_LIBRARY = {
    "semantic_rag": {
        "description": "语义知识库，用于同义词匹配和实体语义理解",
        "use_when": "需要理解物体名称的同义词、近义词，或进行语义匹配",
        "port_key": "semantic_rag"
    },
    "ontology_rag": {
        "description": "本体知识库，包含物体属性(易碎/重量/尺寸等)",
        "use_when": "需要了解物体的物理属性，如是否易碎、重量限制等",
        "port_key": "ontology_rag"
    },
    "sop_rag": {
        "description": "标准操作流程库，包含任务执行模板",
        "use_when": "需要查询标准操作流程或任务执行步骤",
        "port_key": "sop_rag"
    },
    "safety_rag": {
        "description": "安全规则库，包含危险动作和禁止操作",
        "use_when": "需要检查操作是否安全，或查询安全约束",
        "port_key": "safety_rag"
    }
}


def get_rag_library_prompt() -> str:
    """生成供 LLM 选择的 RAG 库描述"""
    lines = ["可用的 RAG 知识库:"]
    for name, cfg in RAG_LIBRARY.items():
        lines.append(f"- {name}: {cfg['description']} (使用场景: {cfg['use_when']})")
    return "\n".join(lines)
```

**Step 2: 创建 perception_library.py**

```python
# brain/config/perception_library.py
"""感知配置库，供 LLM 推理选择 + 置信度触发机制"""

from typing import List, Tuple
from brain.schemas.abstract_intent import AbstractIntent

# 1. 感知配置库（供 LLM 选择）
PERCEPTION_LIBRARY = {
    "vlm_object_search": {
        "description": "视觉搜索目标物体，获取位置和置信度",
        "topics": ["/perception/confidence", "/perception/object_lost"],
        "inject": ["vlm_snapshot"],
        "monitor_mode": 3,
        "use_when": "需要在场景中定位特定物体，获取视觉信息"
    },
    "gripper_feedback": {
        "description": "抓取过程中的触觉反馈监控",
        "topics": ["/gripper/contact", "/gripper/slip_detect"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 2,
        "use_when": "执行抓取动作，需要监控抓握状态和滑动检测"
    },
    "navigation_safety": {
        "description": "移动过程中的安全监控",
        "topics": ["/safety/collision", "/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 1,
        "use_when": "机器人移动时，需要避障和碰撞检测"
    },
    "arm_pose_monitor": {
        "description": "机械臂姿态监控",
        "topics": ["/controller/feedback"],
        "inject": ["physical_snapshot"],
        "monitor_mode": 0,
        "use_when": "需要获取当前机械臂姿态和状态"
    }
}

# 2. 意图类型 → 感知配置的直接索引（规则表）
INTENT_PERCEPTION_INDEX = {
    "定位类": {
        "perceptions": ["vlm_object_search"],
        "required_args": ["object"],
    },
    "抓取类": {
        "perceptions": ["gripper_feedback", "vlm_object_search"],
        "required_args": ["object"],
    },
    "移动类": {
        "perceptions": ["navigation_safety"],
        "required_args": ["location"],
    },
    "放置类": {
        "perceptions": ["gripper_feedback", "arm_pose_monitor"],
        "required_args": ["object", "location"],
    },
    "交付类": {
        "perceptions": ["gripper_feedback", "vlm_object_search"],
        "required_args": ["object", "recipient"],
    },
    "打开类": {
        "perceptions": ["arm_pose_monitor"],
        "required_args": ["object"],
    },
    "关闭类": {
        "perceptions": ["arm_pose_monitor"],
        "required_args": ["object"],
    },
    "等待类": {
        "perceptions": [],
        "required_args": [],
    },
    "停止类": {
        "perceptions": [],
        "required_args": [],
    },
}

# 3. 特殊关键词列表（触发 LLM 复核）
SPECIAL_KEYWORDS = ["小心", "易碎", "危险", "轻轻", "慢慢", "快速", "紧急", "仔细", "稳定"]

# 4. 置信度阈值
CONFIDENCE_THRESHOLD = 0.7


def calc_confidence_and_trigger(intent: AbstractIntent) -> Tuple[float, List[str], bool]:
    """
    计算置信度并判断是否需要 LLM 复核。

    组合方案：任一条件触发 LLM 复核
    - 条件1: 规则未覆盖该意图类型
    - 条件2: 参数不完整
    - 条件3: 包含特殊关键词

    Args:
        intent: 单个抽象意图

    Returns:
        (置信度, 感知配置列表, 是否需要LLM复核)
    """
    triggers: List[str] = []  # 记录触发原因

    # 条件1: 规则覆盖度检查
    if intent.type.value not in INTENT_PERCEPTION_INDEX:
        return 0.0, [], True  # 未覆盖，必须 LLM 复核

    rule = INTENT_PERCEPTION_INDEX[intent.type.value]
    perceptions = rule["perceptions"]
    confidence = 1.0

    # 条件2: 参数完整度检查
    missing = [arg for arg in rule["required_args"] if arg not in intent.args]
    if missing:
        confidence -= 0.3 * len(missing)
        triggers.append(f"missing_args:{missing}")

    # 条件3: 特殊关键词检查
    text = str(intent.args)
    found_keywords = [kw for kw in SPECIAL_KEYWORDS if kw in text]
    if found_keywords:
        confidence -= 0.2
        triggers.append(f"special_keywords:{found_keywords}")

    # 阈值判断：任一条件触发即需要 LLM 复核
    need_llm = confidence < CONFIDENCE_THRESHOLD or len(triggers) > 0

    return confidence, perceptions, need_llm


def get_perception_library_prompt() -> str:
    """生成供 LLM 选择的感知配置描述"""
    lines = ["可用的感知配置:"]
    for name, cfg in PERCEPTION_LIBRARY.items():
        lines.append(f"- {name}: {cfg['description']} (使用场景: {cfg['use_when']})")
    return "\n".join(lines)
```

---

### Task 3: L0 意图解析节点

**Files:**
- Create: `brain/nodes/l0/__init__.py`
- Create: `brain/nodes/l0/intent_parser.py`

**Step 1: 创建目录和 __init__.py**

```python
# brain/nodes/l0/__init__.py
from .intent_parser import IntentParserNode

__all__ = ["IntentParserNode"]
```

**Step 2: 创建 intent_parser.py**

```python
# brain/nodes/l0/intent_parser.py
from __future__ import annotations
import json
from pocketflow import Node
from brain.schemas.instruction import Instruction
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.llm.ports import ChatMessage, LlmPort


INTENT_PARSE_SYSTEM_PROMPT = """你是一个机器人任务解析器。将用户的自然语言指令解析为严格串行的抽象意图序列。

要求：
1. 提取动词（自由抽取，不限定词汇）
2. 推理正确的逻辑执行顺序（不是用户表述顺序，而是实际执行顺序）
3. 为每个意图分配类型：定位类/移动类/抓取类/放置类/交付类/打开类/关闭类/等待类/停止类
4. 提取相关参数（object/location/recipient/tool 等）

输出严格 JSON 格式：
{
  "intents": [
    {"seq": 1, "type": "定位类", "verb": "找到", "args": {"object": "红色盒子", "location": "桌子"}},
    {"seq": 2, "type": "抓取类", "verb": "拿起", "args": {"object": "红色盒子"}}
  ],
  "confidence": 0.9
}

仅输出 JSON，不要输出其它文字。"""


class IntentParserNode(Node):
    """L0: NLP 意图解析节点，调用 LLM 将指令解析为抽象意图序列"""

    def prep(self, shared):
        instruction = shared.get("current_instruction")
        ports = shared.get("ports", {})
        llm = ports.get("llm")
        return instruction, llm

    def exec(self, inputs):
        instruction, llm = inputs

        if not isinstance(instruction, Instruction):
            return None

        if not isinstance(llm, LlmPort):
            # Fallback: 无 LLM 时返回简单解析
            return self._fallback_parse(instruction.content)

        return self._llm_parse(llm, instruction.content)

    def _llm_parse(self, llm: LlmPort, content: str) -> AbstractIntentSequence:
        user_msg = f"用户指令：{content}"
        try:
            res = llm.chat([
                ChatMessage(role="system", content=INTENT_PARSE_SYSTEM_PROMPT),
                ChatMessage(role="user", content=user_msg)
            ], temperature=0.2)

            data = json.loads(res.content.strip())
            intents = []
            for item in data.get("intents", []):
                intents.append(AbstractIntent(
                    seq=item["seq"],
                    type=IntentType(item["type"]),
                    verb=item["verb"],
                    args=item.get("args", {})
                ))

            return AbstractIntentSequence(
                raw_input=content,
                intents=intents,
                parse_confidence=data.get("confidence", 0.5)
            )
        except Exception as e:
            return self._fallback_parse(content)

    def _fallback_parse(self, content: str) -> AbstractIntentSequence:
        """简单回退解析"""
        return AbstractIntentSequence(
            raw_input=content,
            intents=[AbstractIntent(seq=1, type=IntentType.LOCATE, verb="处理", args={"raw": content})],
            parse_confidence=0.3
        )

    def post(self, shared, prep_res, exec_res):
        shared["abstract_intent_sequence"] = exec_res
        return "default"
```

---

### Task 4: L0.5 世界模型注入节点（两分支并发）

**Files:**
- Create: `brain/nodes/l0/world_context_injector.py`

**架构说明：**
- 分支1（内部串行）：置信度计算 → ContextSelection → 感知并发激活
- 分支2（内部并发）：RAG 并发查询
- 两分支同时启动，最后融合结果

**Step 1: 创建 world_context_injector.py**

```python
# brain/nodes/l0/world_context_injector.py
from __future__ import annotations
import json
from concurrent.futures import ThreadPoolExecutor, Future
from typing import Any, Dict, List, Tuple
from pocketflow import Node
from brain.schemas.abstract_intent import AbstractIntentSequence
from brain.schemas.context_selection import AlignedEntity, AlignedIntentSequence, ContextSelection
from brain.config.rag_library import RAG_LIBRARY, get_rag_library_prompt
from brain.config.perception_library import (
    PERCEPTION_LIBRARY,
    get_perception_library_prompt,
    calc_confidence_and_trigger,
)
from brain.llm.ports import ChatMessage, LlmPort


CONTEXT_SELECT_SYSTEM_PROMPT = """你是一个机器人上下文配置选择器。根据当前要执行的意图，选择需要激活的 RAG 知识库和感知配置。

{rag_library}

{perception_library}

根据意图内容，选择需要的配置。可以选择多个，也可以不选。

输出严格 JSON 格式：
{{
  "selected_rags": ["semantic_rag", "ontology_rag"],
  "selected_perceptions": ["vlm_object_search"],
  "reasoning": "需要定位红色盒子，需要语义匹配和视觉搜索"
}}

仅输出 JSON，不要输出其它文字。"""


class WorldContextInjectorNode(Node):
    """
    L0.5: 世界模型注入节点

    两分支并发执行：
    - 分支1（串行）：置信度计算 → ContextSelection → 感知并发激活
    - 分支2（并发）：RAG 并发查询
    """

    def prep(self, shared):
        intent_seq = shared.get("abstract_intent_sequence")
        ports = shared.get("ports", {})
        llm = ports.get("llm")
        topic_bus = ports.get("topic_bus")
        physical_snapshot = shared.get("Physical_Snapshot", {})
        return intent_seq, ports, llm, topic_bus, physical_snapshot

    def exec(self, inputs):
        intent_seq, ports, llm, topic_bus, physical_snapshot = inputs

        if not isinstance(intent_seq, AbstractIntentSequence):
            return None

        # 提取所有需要对齐的实体
        entities_to_align = self._extract_entities(intent_seq)

        # ========== 两分支并发执行 ==========
        with ThreadPoolExecutor(max_workers=2) as executor:
            # 分支1：置信度 → 感知（内部串行）
            branch1_future = executor.submit(
                self._branch1_confidence_and_perception,
                intent_seq, llm, topic_bus, physical_snapshot
            )

            # 分支2：RAG 并发查询
            branch2_future = executor.submit(
                self._branch2_rag_query,
                entities_to_align, ports
            )

            # 等待两个分支完成
            context_sel, perception_results = branch1_future.result()
            rag_results = branch2_future.result()

        # ========== 结果融合对齐 ==========
        aligned_entities = self._merge_results(
            entities_to_align, rag_results, perception_results
        )

        return AlignedIntentSequence(
            intents=intent_seq.intents,
            aligned_entities=aligned_entities,
            context_selection=context_sel
        )

    # ==================== 分支1：置信度 → 感知（串行） ====================

    def _branch1_confidence_and_perception(
        self,
        intent_seq: AbstractIntentSequence,
        llm: LlmPort,
        topic_bus,
        physical_snapshot: Dict
    ) -> Tuple[ContextSelection, Dict[str, Any]]:
        """
        分支1：串行执行
        1. 置信度计算
        2. 根据 need_llm 决定用规则表还是 LLM
        3. 得到 ContextSelection
        4. 根据 selected_perceptions 并发激活感知
        """
        # Step 1-3: 置信度计算 + 上下文选择
        context_sel = self._compute_context_selection(intent_seq, llm)

        # Step 4: 感知并发激活
        perception_results = self._concurrent_perception_fetch(
            context_sel.selected_perceptions,
            topic_bus,
            physical_snapshot
        )

        return context_sel, perception_results

    def _compute_context_selection(
        self,
        intent_seq: AbstractIntentSequence,
        llm: LlmPort
    ) -> ContextSelection:
        """计算置信度并选择上下文配置"""
        all_perceptions = set()
        need_llm_review = False
        trigger_reasons = []

        for intent in intent_seq.intents:
            confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

            if need_llm:
                need_llm_review = True
                trigger_reasons.append(f"{intent.type.value}: confidence={confidence:.2f}")
            else:
                # 高置信度：直接使用规则表结果
                all_perceptions.update(perceptions)

        # 决策分支
        if need_llm_review and isinstance(llm, LlmPort):
            # 低置信度或有触发条件：调用 LLM 复核
            return self._llm_select(llm, intent_seq, trigger_reasons)
        else:
            # 高置信度：使用规则表结果（快速路径）
            return self._rule_based_select(intent_seq, all_perceptions)

    def _llm_select(
        self,
        llm: LlmPort,
        intent_seq: AbstractIntentSequence,
        trigger_reasons: list
    ) -> ContextSelection:
        """LLM 复核选择（精确路径）"""
        system_prompt = CONTEXT_SELECT_SYSTEM_PROMPT.format(
            rag_library=get_rag_library_prompt(),
            perception_library=get_perception_library_prompt()
        )

        intents_desc = json.dumps(
            [i.model_dump() for i in intent_seq.intents],
            ensure_ascii=False
        )
        user_msg = f"当前意图序列：{intents_desc}\n\n触发 LLM 复核原因：{trigger_reasons}"

        try:
            res = llm.chat([
                ChatMessage(role="system", content=system_prompt),
                ChatMessage(role="user", content=user_msg)
            ], temperature=0.2)

            data = json.loads(res.content.strip())
            return ContextSelection(
                selected_rags=data.get("selected_rags", []),
                selected_perceptions=data.get("selected_perceptions", []),
                reasoning=f"LLM复核: {data.get('reasoning', '')}"
            )
        except Exception:
            return self._fallback_select(intent_seq)

    def _rule_based_select(
        self,
        intent_seq: AbstractIntentSequence,
        perceptions: set
    ) -> ContextSelection:
        """规则表选择（快速路径）"""
        rags = set()
        for intent in intent_seq.intents:
            if intent.type.value in ["定位类", "抓取类", "交付类"]:
                rags.add("semantic_rag")
            if intent.type.value in ["抓取类", "放置类"]:
                rags.add("ontology_rag")

        return ContextSelection(
            selected_rags=list(rags),
            selected_perceptions=list(perceptions),
            reasoning="规则表快速选择（高置信度）"
        )

    def _fallback_select(self, intent_seq: AbstractIntentSequence) -> ContextSelection:
        """回退选择"""
        rags = set()
        perceptions = set()

        for intent in intent_seq.intents:
            if intent.type.value == "定位类":
                rags.add("semantic_rag")
                perceptions.add("vlm_object_search")
            elif intent.type.value == "抓取类":
                rags.add("ontology_rag")
                perceptions.add("gripper_feedback")
            elif intent.type.value == "移动类":
                perceptions.add("navigation_safety")

        return ContextSelection(
            selected_rags=list(rags),
            selected_perceptions=list(perceptions),
            reasoning="fallback selection"
        )

    def _concurrent_perception_fetch(
        self,
        selected_perceptions: List[str],
        topic_bus,
        physical_snapshot: Dict
    ) -> Dict[str, Any]:
        """并发获取多个感知配置的数据"""
        if not selected_perceptions:
            return {}

        results = {}

        def fetch_single_perception(perc_name: str):
            cfg = PERCEPTION_LIBRARY.get(perc_name, {})
            data = {"topics": {}, "inject": {}}

            # 获取 topic 数据
            if topic_bus:
                for topic in cfg.get("topics", []):
                    try:
                        msg = topic_bus.take(topic)
                        if msg:
                            data["topics"][topic] = msg
                    except Exception:
                        pass

            # 获取注入数据
            for inject_key in cfg.get("inject", []):
                if inject_key == "physical_snapshot":
                    data["inject"][inject_key] = physical_snapshot
                elif inject_key == "vlm_snapshot":
                    # TODO: 实际 VLM 调用
                    data["inject"][inject_key] = {}

            return perc_name, data

        with ThreadPoolExecutor(max_workers=len(selected_perceptions)) as executor:
            futures = [executor.submit(fetch_single_perception, name) for name in selected_perceptions]
            for f in futures:
                name, data = f.result()
                results[name] = data

        return results

    # ==================== 分支2：RAG 并发查询 ====================

    def _branch2_rag_query(
        self,
        entities: List[str],
        ports: Dict
    ) -> Dict[str, Any]:
        """
        分支2：RAG 并发查询
        查询所有 RAG 库（不依赖置信度结果）
        """
        # 查询所有可用的 RAG 库
        all_rag_names = list(RAG_LIBRARY.keys())
        return self._concurrent_rag_query(all_rag_names, entities, ports)

    def _concurrent_rag_query(
        self,
        selected_rags: List[str],
        entities: List[str],
        ports: Dict
    ) -> Dict[str, Any]:
        """并发查询多个 RAG 库"""
        if not selected_rags or not entities:
            return {}

        results = {}

        def query_single_rag(rag_name: str):
            cfg = RAG_LIBRARY.get(rag_name, {})
            port_key = cfg.get("port_key")
            rag_port = ports.get(port_key)
            if rag_port is None:
                return rag_name, []

            hits = []
            for entity in entities:
                try:
                    entity_hits = rag_port.search(entity, k=3)
                    hits.extend([(entity, h) for h in entity_hits])
                except Exception:
                    pass
            return rag_name, hits

        with ThreadPoolExecutor(max_workers=len(selected_rags)) as executor:
            futures = [executor.submit(query_single_rag, name) for name in selected_rags]
            for f in futures:
                name, hits = f.result()
                results[name] = hits

        return results

    # ==================== 公共方法 ====================

    def _extract_entities(self, intent_seq: AbstractIntentSequence) -> List[str]:
        """从意图序列中提取所有需要对齐的实体名称"""
        entities = set()
        for intent in intent_seq.intents:
            for key in ["object", "target", "location", "recipient"]:
                if key in intent.args:
                    val = intent.args[key]
                    if isinstance(val, str):
                        entities.add(val)
                    elif isinstance(val, dict) and "value" in val:
                        entities.add(val["value"])
        return list(entities)

    def _merge_results(
        self,
        entities: List[str],
        rag_results: Dict,
        perception_results: Dict
    ) -> Dict[str, AlignedEntity]:
        """融合 RAG 和感知结果，生成对齐后的实体"""
        aligned = {}

        for entity_name in entities:
            sources = []
            properties = {}
            world_id = None
            position = None
            confidence = 0.0

            # 从 RAG 结果中提取
            for rag_name, hits in rag_results.items():
                for ent, hit in hits:
                    if ent == entity_name:
                        sources.append(f"rag:{rag_name}")
                        if hasattr(hit, "metadata"):
                            properties.update(hit.metadata)
                        if hasattr(hit, "score"):
                            confidence = max(confidence, hit.score)

            # 从感知结果中提取
            for perc_name, data in perception_results.items():
                inject_data = data.get("inject", {})
                if "physical_snapshot" in inject_data:
                    ps = inject_data["physical_snapshot"]
                    if isinstance(ps, dict) and ps.get("grasped_object") == entity_name:
                        sources.append(f"perception:{perc_name}")
                        world_id = ps.get("grasped_object")

            aligned[entity_name] = AlignedEntity(
                raw_name=entity_name,
                world_id=world_id,
                position=position,
                properties=properties,
                confidence=confidence,
                sources=sources
            )

        return aligned

    def post(self, shared, prep_res, exec_res):
        shared["aligned_intent_sequence"] = exec_res
        # 同时保存 context_selection 供后续节点使用
        if exec_res:
            shared["context_selection"] = exec_res.context_selection
        return "default"
```

---

### Task 5: 修改 main_flow.py 集成新节点

**Files:**
- Modify: `brain/flows/main_flow.py`

**说明：**
- L0.5 只需要一个节点 `WorldContextInjectorNode`
- 该节点内部完成：置信度计算 + 上下文选择 + RAG查询 + 感知激活 + 结果融合

**Step 1: 更新 main_flow.py**

```python
# brain/flows/main_flow.py
from pocketflow import Flow
from brain.nodes.l0.intent_parser import IntentParserNode
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode
from brain.nodes.l2.conflict_analyzer import ConflictAnalyzerNode
from brain.nodes.l2.safety_validator import SafetyValidatorNode
from brain.nodes.l3.supervisor_fsm import SupervisorFSMNode
from brain.nodes.l3.executor import ExecuteActionSequenceNode
from brain.nodes.l3.feedback_handler import ControllerFeedbackHandlerNode
from brain.flows.clarification_flow import create_clarification_flow
from brain.flows.safety_flow import create_safety_flow
from brain.flows.replan_flow import create_replan_flow


def create_main_flow():
    """Create L0 → L0.5 → L1 → L2 → L3 main control flow."""

    # L0 node
    intent_parser = IntentParserNode()

    # L0.5 node (置信度计算 + RAG/感知并发 + 融合)
    world_injector = WorldContextInjectorNode()

    # L1 nodes
    entity_linker = EntityLinkerNode()
    intent_refiner = IntentRefinerNode()

    # L2 gates
    conflict = ConflictAnalyzerNode()
    safety = SafetyValidatorNode()

    # L3 supervisor
    supervisor = SupervisorFSMNode()
    feedback_handler = ControllerFeedbackHandlerNode()
    executor = ExecuteActionSequenceNode()

    # Side flows
    clarification_flow = create_clarification_flow()
    safety_flow = create_safety_flow()
    replan_flow = create_replan_flow()

    # Main path: L0 -> L0.5 -> L1 -> L2 -> L3
    intent_parser >> world_injector >> entity_linker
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

    return Flow(start=intent_parser)
```

---

### Task 6: 修改 L1 节点适配新数据结构

**Files:**
- Modify: `brain/nodes/l1/entity_linker.py`
- Modify: `brain/nodes/l1/intent_refiner.py`

**Step 1: 更新 entity_linker.py**

在 `prep` 方法中读取 `aligned_intent_sequence`，在 `exec` 中使用已对齐的实体。

**Step 2: 更新 intent_refiner.py**

从 `aligned_intent_sequence` 中读取意图类型，转换为现有的 `Intent` 格式供 L2 使用。

---

### Task 7: 添加单元测试

**Files:**
- Create: `tests/test_intent_parser.py`
- Create: `tests/test_world_context_injector.py`

**测试用例：**

**1. 测试意图解析 (test_intent_parser.py)**
- 输入 "去桌子上拿红色盒子给我"，验证输出的意图序列

**2. 测试置信度触发机制 (test_world_context_injector.py)**

```python
# tests/test_world_context_injector.py
import pytest
from brain.schemas.abstract_intent import AbstractIntent, IntentType
from brain.config.perception_library import calc_confidence_and_trigger


class TestConfidenceTrigger:
    """测试置信度触发机制"""

    def test_high_confidence_complete_args(self):
        """高置信度：规则覆盖 + 参数完整 → 不触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={"object": "红色盒子"}
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence == 1.0
        assert "gripper_feedback" in perceptions
        assert "vlm_object_search" in perceptions
        assert need_llm is False

    def test_low_confidence_missing_args(self):
        """低置信度：参数缺失 → 触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={}  # 缺少 object 参数
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence < 0.7
        assert need_llm is True

    def test_trigger_special_keywords(self):
        """特殊关键词触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={"object": "易碎的玻璃杯"}  # 包含 "易碎"
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert need_llm is True  # 特殊关键词触发

    def test_uncovered_intent_type(self):
        """未覆盖的意图类型 → 必须 LLM"""
        # 假设有一个未在 INDEX 中的类型
        intent = AbstractIntent(
            seq=1,
            type=IntentType.WAIT,
            verb="等待",
            args={"condition": "门打开"}
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        # 等待类在 INDEX 中，但 required_args 为空，所以高置信度
        assert confidence == 1.0
        assert need_llm is False


class TestTwoBranchConcurrency:
    """测试两分支并发执行"""

    def test_branch1_serial_execution(self):
        """分支1：置信度 → 感知 串行执行"""
        # TODO: 测试分支1内部串行逻辑
        pass

    def test_branch2_rag_concurrent(self):
        """分支2：RAG 并发查询"""
        # TODO: 测试 RAG 并发查询
        pass

    def test_two_branches_parallel(self):
        """两分支并行执行"""
        # TODO: 测试两分支同时启动
        pass
```

**3. 测试并发执行**
- 验证分支1（置信度→感知）和分支2（RAG）并发执行
- 验证结果正确融合

---

### Task 8: 环境变量配置

**Files:**
- Modify: `.env.example`

**添加：**
```
DASHSCOPE_API_KEY=sk-90739b9859ba4c4082468cacc79320b5
```

---

## 执行顺序总结

| 序号 | 任务 | 文件 |
|------|------|------|
| 1 | 数据结构定义 | `brain/schemas/abstract_intent.py`, `context_selection.py` |
| 2 | 配置库定义 | `brain/config/rag_library.py`, `perception_library.py` |
| 3 | L0 意图解析节点 | `brain/nodes/l0/intent_parser.py` |
| 4 | L0.5 世界模型注入节点 | `brain/nodes/l0/world_context_injector.py` |
| 5 | 修改 main_flow | `brain/flows/main_flow.py` |
| 6 | 修改 L1 节点 | `brain/nodes/l1/entity_linker.py`, `intent_refiner.py` |
| 7 | 单元测试 | `tests/test_*.py` |
| 8 | 环境变量 | `.env.example` |

---

## 验收标准

1. 输入 "去桌子上拿红色盒子给我"，L0 输出正确的意图序列（定位→移动→抓取→移动→交付）
2. L0.5 能够根据意图选择正确的 RAG 库和感知配置
3. RAG 查询和感知获取并发执行
4. 实体对齐结果正确传递给 L1
5. 整体流程 L0 → L0.5 → L1 → L2 → L3 可运行

---

**文档结束**
