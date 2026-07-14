# 知识库模块 (Knowledge Module)

## 目录结构

```
brain/knowledge/
├── data/                        # 知识库数据目录 (独立维护)
│   ├── README.md                # 使用说明
│   ├── locations.yaml           # 位置知识库 (NAV target)
│   ├── objects.yaml             # 物体属性知识库 (LOCALIZE object_height)
│   ├── grasp_policies.yaml      # 抓取策略知识库 (GRASP object_policy)
│   ├── speech_templates.yaml    # 语音模板知识库 (TALK template_id)
│   ├── switches.yaml            # 开关知识库 (TURN_OFF_LIGHT switch_id)
│   └── vlm_prompts.yaml         # VLM Prompt 模板库 (LOCALIZE vlm_config)
├── data_loader.py               # 数据加载器 (精确查询)
├── query_port.py                # 统一查询接口定义
├── query_impl.py                # 统一查询接口实现
├── rag_ports.py                 # RAG 接口定义 (模糊查询)
├── rag_stub.py                  # RAG Stub 实现
└── __init__.py
```

## 各知识库用途

| 文件 | Skill | 参数 | 示例 |
|------|-------|------|------|
| `locations.yaml` | NAV | target | "张三" → [10.5, 8.2] |
| `objects.yaml` | LOCALIZE | object_height | "杯子" → 0.12m |
| `grasp_policies.yaml` | GRASP | object_policy | "杯子" → cup_grasp_v1 |
| `speech_templates.yaml` | TALK | template_id | "1" → "您好，您的物品已送达..." |
| `switches.yaml` | TURN_OFF_LIGHT | switch_id | "办公区A灯" → [8.0, 5.0] |
| `vlm_prompts.yaml` | LOCALIZE | vlm_config | "grasp" → locate_for_grasp |

## 查询架构

```
┌─────────────────────────────────────────────────────────────┐
│                    KnowledgeQueryPort                       │
│                    (统一查询入口)                            │
├─────────────────────────────────────────────────────────────┤
│  query_exact(domain, key) → value     精确查询              │
│  query_fuzzy(domain, query, k) → List[RagHit]  模糊查询    │
└──────────────────────┬──────────────────────────────────────┘
                       │
         ┌─────────────┴─────────────┐
         ▼                           ▼
┌─────────────────┐         ┌─────────────────┐
│ KnowledgeLoader │         │    RagPort      │
│   (精确查询)     │         │  (模糊/语义)    │
├─────────────────┤         ├─────────────────┤
│ get_location()  │         │ search(query,k) │
│ get_object_*()  │         │                 │
│ get_grasp_*()   │         │                 │
│ get_speech_*()  │         │                 │
│ get_switch_*()  │         │                 │
│ get_vlm_*()     │         │                 │
└─────────────────┘         └─────────────────┘
         │                           │
         ▼                           ▼
┌─────────────────┐         ┌─────────────────┐
│   data/*.yaml   │         │  向量数据库/     │
│                 │         │  InMemory Stub  │
└─────────────────┘         └─────────────────┘
```

## 查询域 (QueryDomain)

| Domain | 精确查询方法 | 模糊查询用途 |
|--------|-------------|-------------|
| `location` | `get_location(name)` | 位置名称模糊匹配 |
| `object` | `get_object_height(name)` | 物体属性模糊查询 |
| `grasp_policy` | `get_grasp_policy(name)` | 抓取策略推荐 |
| `speech` | `get_speech_template(id)` | 语音模板搜索 |
| `switch` | `get_switch(name)` | 开关名称模糊匹配 |
| `vlm` | `get_vlm_prompt(id)` | VLM prompt 搜索 |

## 使用示例

### 精确查询

```python
from brain.knowledge import query_exact, QueryDomain

# 查询位置坐标
result = query_exact(QueryDomain.LOCATION, "张三")
if result.success:
    position = result.value  # [10.5, 8.2]

# 查询物体高度
result = query_exact(QueryDomain.OBJECT, "杯子", field="height")
if result.success:
    height = result.value  # 0.12

# 查询抓取策略
result = query_exact(QueryDomain.GRASP_POLICY, "杯子")
if result.success:
    policy_id = result.value  # "cup_grasp_v1"
```

### 模糊查询

```python
from brain.knowledge import query_fuzzy, QueryDomain

# 模糊搜索位置
hits = query_fuzzy(QueryDomain.LOCATION, "会议室", k=3)
for hit in hits:
    print(f"{hit.doc_id}: {hit.text} (score={hit.score})")
```

## 模块说明

### data_loader.py
`KnowledgeLoader` 类，负责从 YAML 文件加载知识库数据，提供精确查询方法。

### query_port.py
定义 `KnowledgeQueryPort` 抽象接口，统一精确查询和模糊查询。

### query_impl.py
`KnowledgeQueryService` 实现类，整合 `KnowledgeLoader` 和 `RagPort`。

### rag_ports.py
定义 `RagPort` 抽象接口，用于语义/模糊检索。

### rag_stub.py
`InMemoryRag` 实现，基于字符串匹配的简单 RAG，用于开发和测试。

## 模糊查询的意义

### 1. 用户输入不精确

用户说的话往往不是知识库中的精确键名：

| 用户输入 | 知识库键名 | 查询方式 |
|---------|-----------|---------|
| "小会议室" | "会议室A" | 模糊匹配 |
| "那个杯子" | "玻璃杯" | 语义匹配 |
| "老王那边" | "王明" | 别名/模糊 |

### 2. 实体消歧

当存在多个相似实体时，模糊查询返回候选列表供后续决策：

```python
hits = query_fuzzy(QueryDomain.LOCATION, "会议室", k=3)
# 返回: ["会议室A", "会议室B", "大会议室"]
# 后续可结合上下文选择最合适的
```

### 3. 知识发现

当不确定知识库中有什么时，用于探索：

```python
# 查找所有与"灯"相关的开关
hits = query_fuzzy(QueryDomain.SWITCH, "灯")
```

### 4. 容错处理

精确查询失败时的降级方案：

```python
result = query_exact(QueryDomain.LOCATION, "张三")
if not result.success:
    # 精确查询失败，尝试模糊查询
    hits = query_fuzzy(QueryDomain.LOCATION, "张三", k=1)
    if hits:
        # 使用最相似的结果
        ...
```

## 当前局限与待完善

### InMemoryRag 的局限

当前 `rag_stub.py` 中的 `InMemoryRag` 只是简单的**字符串包含匹配**：

```python
score = 1.0 if query in doc.text else 0.0
```

**无法处理的场景：**
- 同义词匹配："杯子" vs "水杯"
- 拼写容错："会议室" vs "会以室"
- 语义相似："送东西" vs "递送物品"

### 待实现：真正的语义查询

要实现真正的语义/模糊查询，需要：

| 方案 | 说明 | 复杂度 |
|------|------|--------|
| 向量嵌入 + FAISS | 使用 Embedding 模型将文本向量化，FAISS 做相似度检索 | 中 |
| 向量数据库 | 使用 Milvus、Pinecone、Chroma 等专用向量数据库 | 高 |
| LLM 语义判断 | 调用 LLM 判断查询与候选的语义相似度 | 低(但慢) |

### 扩展点

`KnowledgeQueryService` 支持注入自定义 `RagPort` 实现：

```python
from brain.knowledge import KnowledgeQueryService

# 注入自定义的向量检索实现
custom_rag = MyVectorRag(embedding_model, vector_db)
service = KnowledgeQueryService(
    rag_ports={"location": custom_rag}
)
```
