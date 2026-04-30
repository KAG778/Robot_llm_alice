# Skill 系统文档

## 概述

Skill 是 Task 的细粒度分解单元。每个 Task 包含一个 SkillDAG（有向无环图），
描述机器人完成该任务所需的全部原子操作及其执行顺序。

**核心流程**:
```
TaskNode → SkillDAGBuilder (模板匹配) → SkillDAG (占位符) → SkillParamBinder (参数绑定) → SkillDAG (实际值)
```

---

## 相关文件

```
brain/
├── schemas/skill_dag.py              # SkillDAG / SkillNode / SkillType 数据结构
├── config/skill_templates.py         # Skill 元数据 + 模板库
├── nodes/l1/skill_dag_builder.py     # L1 节点: 模板 → SkillDAG
└── nodes/l1/skill_param_binder.py    # L1 节点: 占位符 → 实际参数
```

---

## 1. SkillType — 技能类型枚举

定义在 `brain/schemas/skill_dag.py`。

### 高度复用 Skills (通用原子能力)

| ID | 枚举值 | 名称 | 说明 | 核心技术 |
|----|--------|------|------|----------|
| 1 | `nav` | 导航 | 基于知识库 2D 坐标导航 | SLAM |
| 2 | `localize` | 精确定位 | VLM 定位物体 (x,y,z)，边定位边调整位姿 | VLM + Prompt |
| 3 | `grasp` | 抓取 | 基于 VLM BBox 坐标抓取 | 强化学习 |
| 4 | `talk` | 语音交互 | 人机语音交互 (固定模板/动态模板) | TTS + LLM QA |
| 5 | `release` | 放置 | 稳稳放置物体 (不能交到人手上) | 强化学习 |

### 流程化 Skills (特定场景固定流程)

| ID | 枚举值 | 名称 | 说明 | 核心技术 |
|----|--------|------|------|----------|
| 6 | `turn_off_light` | 关灯 | 关灯流程 | 蚂蚁规划 + BBox + TCP |
| 7 | `return_charge` | 回充电桩 | 回充电桩流程 | 导航 + 对接 |

### 扩展 Skills (未来能力)

| ID | 枚举值 | 名称 | 说明 |
|----|--------|------|------|
| 8 | `scan` | 扫描 | 扫描区域，可由 LOCALIZE 扩展 |
| 9 | `wait` | 等待 | 等待指定时间或条件 |
| 10 | `verify` | 验证 | 验证/确认目标状态 |

---

## 2. SkillNode — 技能节点

定义在 `brain/schemas/skill_dag.py`。

```python
class SkillNode(BaseModel):
    skill_id: str                    # 唯一标识 ("S1", "S2", ...)
    skill_type: SkillType            # 技能类型
    params: Dict[str, Any]           # 参数 (绑定前为占位符 $xxx，绑定后为实际值)
    dependencies: List[str]          # 前置 Skill ID 列表
    status: SkillStatus              # 执行状态
    retry_count: int                 # 当前重试次数
    max_retries: int = 2             # 最大重试次数
```

### SkillStatus 状态机

```
PENDING → READY → RUNNING → COMPLETED
                     ↓
                   FAILED → RETRYING → RUNNING
                     ↓
                   SKIPPED (依赖失败传播)
```

---

## 3. SkillDAG — 技能有向无环图

定义在 `brain/schemas/skill_dag.py`。

```python
class SkillDAG(BaseModel):
    task_id: str                              # 所属 Task ID
    nodes: Dict[str, SkillNode]               # {skill_id: SkillNode}
    edges: List[Tuple[str, str]]              # [(from_id, to_id)]
    template_used: Optional[str]              # 使用的模板名称
    llm_adjusted: bool                        # 是否经过 LLM 调整
    confidence: float                         # 构建置信度
```

### 核心方法

| 方法 | 说明 |
|------|------|
| `validate_structure()` | 验证 DAG 合法性 (依赖存在、无环、边一致) |
| `get_ready_skills()` | 获取所有可执行的 Skill (依赖已完成) |
| `mark_running/completed/failed()` | 状态追踪 |
| `is_completed()` | 检查 DAG 是否全部完成 |
| `get_progress()` | 获取执行进度统计 |
| `to_ascii()` | ASCII 可视化 |

---

## 4. Skill 模板库

定义在 `brain/config/skill_templates.py`。

### SkillMetadata — 技能元数据

每个 SkillType 对应一个 `SkillMetadata`，包含:

| 字段 | 用途 |
|------|------|
| `skill_id` | ROS 层识别用的技能序号 (1-10) |
| `ros_config_params` | 发送给 ROS 的配置参数说明 |
| `preconditions` | 前置条件 (LLM 编排参考) |
| `postconditions` | 后置效果 (LLM 编排参考) |
| `typical_predecessors/successors` | 典型前后置 Skill |
| `mutually_exclusive` | 互斥 Skill |
| `llm_hints` | LLM 编排提示 |

### 预定义模板 (SKILL_TEMPLATES)

每个 TaskType 对应一组 SkillTemplate，定义标准执行流程:

| TaskType | 模板名 | 流程 |
|----------|--------|------|
| DELIVERY | `standard_delivery` | Nav→Localize→Grasp→Nav→Talk→Localize→Release (7步) |
| TRANSPORT | `standard_transport` | Nav→Localize→Grasp→Nav→Localize→Release (6步) |
| SWITCH_CONTROL | `turn_off_light` | TurnOffLight (1步) |
| CHARGE | `return_to_charge` | ReturnCharge (1步) |
| NOTIFY | `notify_person` | Nav→Talk (2步) |
| STANDBY | `standard_standby` | Nav→Wait (2步) |
| INVENTORY | `standard_inventory` | Nav→Localize (2步) |
| GUIDE | `standard_guide` | Nav→Talk→Nav→Talk (4步) |
| PATROL | `standard_patrol` | Nav→Scan (2步) |

模板中参数使用占位符 (`$item`, `$recipient`, `$destination` 等)，
由 SkillParamBinder 绑定实际值。

---

## 5. SkillDAGBuilder — DAG 构建节点

定义在 `brain/nodes/l1/skill_dag_builder.py`。

### 构建策略: 模板 + 按需 LLM

```
TaskNode
  ↓
模板匹配 (SkillTemplateLibrary.get_best_template)
  ↓
计算置信度 (基础置信度 × 解析置信度 × 参数覆盖率)
  ↓
置信度 >= 0.7 → 直接使用模板 (0 次 LLM)
置信度 <  0.7 → 调用 LLM 调整 (1 次 LLM)
  ↓
生成 SkillDAG (占位符参数)
```

### 置信度计算

```
final_confidence = template.confidence
                 × (0.5 + 0.5 × task_node.confidence)
                 × (0.7 + 0.3 × param_coverage)
```

- `template.confidence`: 模板基础置信度 (0.85~0.95)
- `task_node.confidence`: L0 意图解析置信度
- `param_coverage`: 模板所需参数的覆盖率

### LLM 触发条件

1. 模板置信度 < 0.7
2. 指令包含特殊修饰词 ("小心", "快速", "轻轻" 等)

---

## 6. SkillParamBinder — 参数绑定节点

定义在 `brain/nodes/l1/skill_param_binder.py`。

### 三阶段绑定

```
阶段1: 基础参数
  TaskNode.objects → $item, $recipient, $destination ...
  aligned_entities → $xxx_location (坐标)
  current_entities → EntityLinker 输出

阶段2: 知识库派生参数
  $item → 查询位置知识库 → $item_area (坐标)
  $item → 查询物体知识库 → $item_height (高度)
  $item → 查询策略知识库 → $item_policy (抓取策略)
  $item → 构建 VLM 配置 → $vlm_config
  $recipient → 查询位置知识库 → $recipient_workstation (工位坐标)

阶段3: 知识库补充 (SKILL_PARAM_KNOWLEDGE_MAP)
  处理阶段2未覆盖的剩余占位符
  按 SkillType 查询对应知识库域
```

### 参数映射关系 (SKILL_PARAM_KNOWLEDGE_MAP)

| SkillType | 参数 | 知识库域 | 字段 |
|-----------|------|----------|------|
| nav | target | LOCATION | position |
| localize | object_height | OBJECT | height |
| localize | vlm_config | VLM | - |
| grasp | object_policy | GRASP_POLICY | policy_id |
| talk | template_id | SPEECH | text |
| turn_off_light | switch_id | SWITCH | position |

---

## 7. Skill 间数据流

```
                    ┌─────────────────────────────────────────┐
                    │           DELIVERY 示例                  │
                    └─────────────────────────────────────────┘

S1 Nav(target=$item_area)
 ↓  机器人到达物品区域
S2 Localize(entity=$item, successor_context="grasp")
 ↓  输出 BBox 坐标
S3 Grasp(object_policy=$item_policy)
 ↓  夹爪持有物体
S4 Nav(target=$recipient_workstation)
 ↓  机器人到达接收者工位
S5 Talk(template_id="1")  → "请接收物品"
 ↓
S6 Localize(entity="桌面空白区域", successor_context="release")
 ↓  扫描可放置区域
S7 Release()
    物品放置完成
```

### 约束与安全

定义在 `brain/schemas/skill_dag.py`:

- `SKILL_REQUIRED_PARAMS`: 各 Skill 必需参数
- `SKILL_OPTIONAL_PARAMS`: 各 Skill 可选参数
- `SKILL_STATIC_CONSTRAINTS`: L2 静态安全约束 (不依赖运行时)
- `SKILL_RUNTIME_PRECONDITIONS`: L3 运行时前置条件 (执行前检查)
