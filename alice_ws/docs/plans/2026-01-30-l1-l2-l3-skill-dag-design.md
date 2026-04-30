# L1-L2-L3 层系统架构文档 —— Skill DAG 构建与执行

> **状态**: 📝 设计中
> **日期**: 2026-01-30
> **依赖**: L0 层 Task DAG 设计

---

## 概述

L1-L3 层负责将 L0 输出的 **Task DAG** 转换为 **Skill DAG** 并执行。

### 层级定位

```
用户指令 ──▶ [L0: Task DAG + 资源冲突检测] ──▶ [L1: Skill DAG 构建] ──▶ [L2: 静态验证] ──▶ [L3: 执行]
                      │                              │                       │              │
                      ▼                              ▼                       ▼              ▼
               Task 间资源冲突              模板匹配 + LLM 调整        参数/安全检查    运行时检查
               影响 DAG 依赖                                                           + 执行调度
                                                     │
                                                     ▼
                                              Controller (系统外)
```

### 核心设计决策

| 设计点 | 决策 |
|--------|------|
| Skill 库 | 预定义库 + 可扩展 (配置文件) |
| Task → Skill 映射 | 模板 + LLM 调整 |
| LLM 调用策略 | 按需调用 (置信度低时才调，0-1 次) |
| 多 Task 的 Skill DAG 组织 | 层级嵌套 (Task 内部包含 Skill DAG) |
| Replan 策略 | 两层：先 Skill 层重试，超限后上报 Task 层 |
| 系统边界 | Brain 止步于 Skill DAG，Controller 处理 Action |
| **资源冲突检测** | **L0 层负责** (Task 间冲突影响 DAG 依赖) |
| **静态验证** | **L2 层负责** (参数完整性、安全约束) |
| **动态前置条件** | **L3 层负责** (运行时状态检查) |

---

## 整体架构图

```
用户指令: "先拿红色盒子给小明，然后整理货架"
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ L0: Task DAG 构建 (1 次 LLM)                                     │
│   TaskDAG:                                                       │
│     T1 (DELIVERY: 拿红色盒子给小明) ──→ T2 (ARRANGE: 整理货架)    │
│                                                                  │
│   + ResourceConflictDetector (0 次 LLM)                          │
│     检测 Task 间资源冲突，调整 DAG 依赖                           │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ L1: Skill DAG 构建 (0-1 次 LLM)                                  │
│                                                                  │
│   T1.skill_dag:                                                  │
│     [LOCATE] → [NAVIGATE] → [PICK] → [NAVIGATE] → [HANDOVER]     │
│                                                                  │
│   T2.skill_dag:                                                  │
│     [SCAN] → [ARRANGE] → [VERIFY]                                │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ L2: Skill DAG 静态验证 (0 次 LLM)                                │
│   • DAG 结构验证                                                 │
│   • 参数完整性检查                                               │
│   • 静态安全约束验证                                             │
│   (注: 运行时前置条件由 L3 检查)                                 │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ L3: Skill DAG 执行 (0 次 LLM)                                    │
│   • 运行时前置条件检查 (gripper_empty 等)                        │
│   • 状态机管理                                                    │
│   • Skill 调度与 Controller 调用                                  │
│   • 反馈处理                                                      │
│   • Skill 级 Replan (失败重试)                                    │
└─────────────────────────────────────────────────────────────────┘
    │
    ▼
┌─────────────────────────────────────────────────────────────────┐
│ Controller (Brain 系统外)                                        │
│   接收 Skill 调用: navigate_to(), pick(), handover()...          │
└─────────────────────────────────────────────────────────────────┘
```

---

## Skill 定义与库

### SkillType 枚举 (预定义)

基于实际机器人能力定义的 Skill 类型：

| 类别 | Skill | 复用性 | 核心技术 | 说明 |
|------|-------|--------|----------|------|
| 移动类 | NAV | 高度复用 | SLAM | 基于知识库的二维坐标导航 |
| 感知类 | LOCALIZE | 高度复用 | VLM + Prompt | 精确定位物体 (x,y,z) |
| 操作类 | GRASP | 高度复用 | 强化学习 + VLM BBox | 抓取物体 |
| 操作类 | RELEASE | 高度复用 | 强化学习 + VLM BBox | 放置物体 |
| 交互类 | TALK | 高度复用 | TTS + LLM QA | 人机语音交互 |
| 流程化 | TURN_OFF_LIGHT | 流程化 | 蚂蚁规划 + TCP | 关灯流程 |
| 流程化 | RETURN_CHARGE | 流程化 | 导航 | 回充电桩 |

```python
class SkillType(str, Enum):
    """预定义的 Skill 类型 (基于实际机器人能力)"""

    # ═══════════════════════════════════════════════════════════════
    # 高度复用 Skills (通用原子能力)
    # ═══════════════════════════════════════════════════════════════

    # 移动类
    NAV = "nav"                 # 基于知识库二维坐标导航 (SLAM)
                               # 输入: 位置知识库中的 2D 坐标 (x, y)
                               # 注: 人的定位基于工位

    # 感知类
    LOCALIZE = "localize"      # VLM 精确定位物体 (x, y, z)
                               # 输入: 实体语义参数, RAG 物体高度, VLM 配置
                               # 技术: VLM + Prompt 推理定位

    # 操作类
    GRASP = "grasp"            # 基于 VLM BBox 抓取物体
                               # 输入: VLM BBox 坐标, 物体 policy 配置
                               # 技术: 强化学习

    RELEASE = "release"        # 放置物体 (稳稳放下)
                               # 输入: VLM BBox 目标位置
                               # 技术: 强化学习
                               # 注: 当前不具备直接交到人手上的能力

    # 交互类
    TALK = "talk"              # 人机语音交互
                               # 输入: 固定任务语言模板序号 / 动态实时语言模板
                               # 技术: TTS + LLM QA

    # ═══════════════════════════════════════════════════════════════
    # 流程化 Skills (特定场景固定流程)
    # ═══════════════════════════════════════════════════════════════

    TURN_OFF_LIGHT = "turn_off_light"  # 关灯流程
                                        # 技术: 蚂蚁规划 + BBox + TCP

    RETURN_CHARGE = "return_charge"    # 回充电桩
                                        # 技术: 导航

    # ═══════════════════════════════════════════════════════════════
    # 扩展 Skills (未来能力)
    # ═══════════════════════════════════════════════════════════════

    SCAN = "scan"              # 扫描区域 (可由 LOCALIZE 扩展)
    WAIT = "wait"              # 等待
    VERIFY = "verify"          # 验证/确认
```

### Skill 参数配置详情

```python
# 各 Skill 的输入参数配置

SKILL_PARAMS_CONFIG = {
    SkillType.NAV: {
        "ros_params": {
            "target_position": "(x, y)",  # 来自位置知识库的 2D 坐标
        },
        "source": "位置知识库",
    },

    SkillType.LOCALIZE: {
        "upper_params": {  # 上层配置输入 (Brain → ROS)
            "entity_semantic": "str",     # 实体识别语义参数 "xx"
            "object_height": "float",     # RAG 物体高度
            "vlm_config": "dict",         # VLM 配置文件内容
        },
        "prompt_config": "基于意图'主谓宾'层次分割配置 prompt",
    },

    SkillType.GRASP: {
        "upper_params": {
            "object_policy": "str",       # 不同物体配置不同的 policy
        },
        "lower_params": {  # 下层配置输入 (ROS 内部)
            "bbox_coords": "(x, y, z)",   # 来自 VLM BBox 坐标
        },
    },

    SkillType.RELEASE: {
        "lower_params": {
            "bbox_coords": "(x, y, z)",   # 基于 VLM 的 BBox 目标位置
        },
    },

    SkillType.TALK: {
        "upper_params": {
            "template_id": "int",         # 固定任务的语言模板序号
            "dynamic_template": "str",    # 动态任务的实时语言模板 (流式传输)
        },
    },

    SkillType.TURN_OFF_LIGHT: {
        "lower_params": {
            "bbox": "dict",               # 开关位置 BBox
            "tcp_config": "dict",         # TCP 控制配置
        },
    },
}
```

### SkillNode 数据结构

```python
class SkillStatus(str, Enum):
    """Skill 执行状态"""
    PENDING = "pending"
    READY = "ready"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRYING = "retrying"       # Skill 级重试中


class SkillNode(BaseModel):
    """Skill DAG 中的单个节点"""
    skill_id: str                           # 唯一标识 (如 "S1", "S2")
    skill_type: SkillType                   # Skill 类型

    # 参数
    params: Dict[str, Any] = {}             # Skill 参数 (如 target_id, position)

    # DAG 依赖
    dependencies: List[str] = []            # 前置 Skill ID 列表

    # 执行状态
    status: SkillStatus = SkillStatus.PENDING
    retry_count: int = 0                    # 当前重试次数
    max_retries: int = 2                    # 最大重试次数
    error_msg: Optional[str] = None
    result: Optional[Dict[str, Any]] = None

    # 元信息
    estimated_duration: Optional[float] = None  # 预估执行时间 (秒)
    preconditions: List[str] = []               # 前置条件描述
```

### SkillDAG 数据结构

```python
class SkillDAG(BaseModel):
    """Skill 级别的有向无环图"""
    task_id: str                            # 所属 Task ID
    nodes: Dict[str, SkillNode] = {}        # {skill_id: SkillNode}
    edges: List[Tuple[str, str]] = []       # [(from_id, to_id)]

    # 构建信息
    template_used: Optional[str] = None     # 使用的模板名称
    llm_adjusted: bool = False              # 是否经过 LLM 调整
    confidence: float = 0.0                 # 构建置信度

    # 方法 (类似 TaskDAG)
    def get_ready_skills(self) -> List[str]: ...
    def mark_running(self, skill_id: str) -> bool: ...
    def mark_completed(self, skill_id: str, result: Dict) -> bool: ...
    def mark_failed(self, skill_id: str, error_msg: str) -> bool: ...
    def is_completed(self) -> bool: ...
    def get_progress(self) -> Dict[str, int]: ...
```

---

## Task 与 Skill DAG 的层级关系

### 扩展 TaskNode

```python
class TaskNode(BaseModel):
    """Task DAG 中的单个任务节点 (扩展)"""
    task_id: str
    task_type: TaskType
    # ... 原有字段 ...

    # 新增: 内嵌的 Skill DAG
    skill_dag: Optional[SkillDAG] = None    # L1 构建后填充
```

### 层级嵌套示意 (基于实际 Skills)

```
TaskDAG
├── T1 (DELIVERY: 把红色盒子拿给小明)
│   └── skill_dag:
│       ├── S1 (NAV: 导航到物体附近)
│       │     └── params: {target: 位置知识库坐标}
│       │
│       ├── S2 (LOCALIZE: 精确定位物体)
│       │     └── params: {entity: "红色盒子", vlm_config: {...}}
│       │
│       ├── S3 (GRASP: 抓取物体)
│       │     └── params: {object_policy: "box", bbox: from_S2}
│       │
│       ├── S4 (NAV: 导航到人附近)
│       │     └── params: {target: 小明工位坐标}
│       │
│       ├── S5 (TALK: 通知交付)
│       │     └── params: {template_id: 1}  # "请接收物品"
│       │
│       └── S6 (RELEASE: 放置物体)
│             └── params: {bbox: 放置位置}
│
│   依赖链: S1 → S2 → S3 → S4 → S5 → S6
│
└── T2 (TURN_OFF_LIGHT: 关灯)
    └── skill_dag:
        └── S1 (TURN_OFF_LIGHT: 执行关灯流程)
              └── params: {bbox: 开关位置, tcp_config: {...}}
```

> **注意**: 当前 RELEASE 是"放置"而非"交付到手"，因为机器人暂不具备直接交到人手上的能力。

---

## L1 层：Skill DAG 构建

### 职责

将 Task 分解为 Skill DAG，采用 **模板 + 按需 LLM** 策略。

### 核心组件

| 组件 | 文件 | 功能 |
|------|------|------|
| SkillTemplateLibrary | `brain/config/skill_templates.py` | 预定义的 Task → Skill 模板 |
| SkillDAGBuilderNode | `brain/nodes/l1/skill_dag_builder.py` | 模板匹配 + 按需 LLM 调整 |
| SkillParamBinderNode | `brain/nodes/l1/skill_param_binder.py` | 绑定实体参数到 Skill |

### Skill 模板库设计 (基于实际 Skills)

```python
# brain/config/skill_templates.py

SKILL_TEMPLATES: Dict[TaskType, List[SkillTemplate]] = {
    # ═══════════════════════════════════════════════════════════════
    # DELIVERY: 把物品拿给某人
    # ═══════════════════════════════════════════════════════════════
    TaskType.DELIVERY: [
        SkillTemplate(
            name="standard_delivery",
            skills=[
                {"type": SkillType.NAV, "params": {"target": "$item_area"}},
                {"type": SkillType.LOCALIZE, "params": {"entity": "$item", "vlm_config": "$vlm_config"}},
                {"type": SkillType.GRASP, "params": {"object_policy": "$item_policy"}},
                {"type": SkillType.NAV, "params": {"target": "$recipient_workstation"}},
                {"type": SkillType.TALK, "params": {"template_id": 1}},  # "请接收物品"
                {"type": SkillType.RELEASE, "params": {}},
            ],
            dependencies=["S1→S2", "S2→S3", "S3→S4", "S4→S5", "S5→S6"],
            confidence=0.9,
            conditions=[]
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # TRANSPORT: 把物品搬运到某位置
    # ═══════════════════════════════════════════════════════════════
    TaskType.TRANSPORT: [
        SkillTemplate(
            name="standard_transport",
            skills=[
                {"type": SkillType.NAV, "params": {"target": "$item_area"}},
                {"type": SkillType.LOCALIZE, "params": {"entity": "$item"}},
                {"type": SkillType.GRASP, "params": {"object_policy": "$item_policy"}},
                {"type": SkillType.NAV, "params": {"target": "$destination"}},
                {"type": SkillType.RELEASE, "params": {}},
            ],
            dependencies=["S1→S2", "S2→S3", "S3→S4", "S4→S5"],
            confidence=0.9,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # SWITCH_CONTROL: 开关控制 (关灯等)
    # ═══════════════════════════════════════════════════════════════
    TaskType.SWITCH_CONTROL: [
        SkillTemplate(
            name="turn_off_light",
            skills=[
                {"type": SkillType.TURN_OFF_LIGHT, "params": {"switch_id": "$switch"}},
            ],
            dependencies=[],
            confidence=0.95,
            conditions=["action == '关灯'"]
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # CHARGE: 回充电桩
    # ═══════════════════════════════════════════════════════════════
    TaskType.CHARGE: [
        SkillTemplate(
            name="return_to_charge",
            skills=[
                {"type": SkillType.RETURN_CHARGE, "params": {}},
            ],
            dependencies=[],
            confidence=0.95,
        ),
    ],

    # ═══════════════════════════════════════════════════════════════
    # NOTIFY: 通知/告知某人
    # ═══════════════════════════════════════════════════════════════
    TaskType.NOTIFY: [
        SkillTemplate(
            name="notify_person",
            skills=[
                {"type": SkillType.NAV, "params": {"target": "$person_workstation"}},
                {"type": SkillType.TALK, "params": {"dynamic_template": "$message"}},
            ],
            dependencies=["S1→S2"],
            confidence=0.9,
        ),
    ],
}
```

### SkillDAGBuilderNode 流程

```
┌─────────────────────────────────────────────────────────────────┐
│ SkillDAGBuilderNode                                              │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  输入: TaskNode (含 task_type, objects, aligned_entities)        │
│                                                                  │
│  Step 1: 模板匹配                                                │
│    ├── 根据 task_type 查找模板                                   │
│    ├── 计算匹配置信度                                            │
│    └── 生成初版 Skill DAG                                        │
│                                                                  │
│  Step 2: 置信度判断                                              │
│    ├── confidence >= 0.7 → 直接使用 (0 次 LLM)                   │
│    └── confidence < 0.7  → 调用 LLM 调整 (1 次 LLM)              │
│                                                                  │
│  Step 3: 参数绑定                                                │
│    └── 将 $item, $recipient 等占位符替换为实际实体               │
│                                                                  │
│  输出: SkillDAG                                                  │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 触发 LLM 的条件

```python
def should_use_llm(task: TaskNode, template_confidence: float) -> bool:
    """判断是否需要 LLM 调整"""
    # 1. 模板置信度低
    if template_confidence < 0.7:
        return True

    # 2. Task 包含特殊修饰词
    special_modifiers = ["小心", "快速", "轻轻", "慢慢", "仔细"]
    if any(m in task.raw_text for m in special_modifiers):
        return True

    # 3. 实体对齐失败
    if any(e.world_id is None for e in task.aligned_entities.values()):
        return True

    # 4. 没有匹配的模板
    if template_confidence == 0:
        return True

    return False
```

### LLM 调整 Prompt

```python
LLM_ADJUST_PROMPT = """
你是一个机器人任务规划器。根据以下信息调整 Skill 序列。

Task: {task_type} - {task_description}
当前 Skill 序列: {current_skills}
实体信息: {entities}
特殊要求: {modifiers}

请输出调整后的 Skill 序列 (JSON):
{
  "skills": [
    {"skill_id": "S1", "type": "...", "params": {...}, "dependencies": []},
    ...
  ],
  "adjustments": "调整说明"
}

注意:
- 只输出 JSON，不要其他文字
- Skill 类型必须是: NAV, LOCALIZE, GRASP, RELEASE, TALK, TURN_OFF_LIGHT, RETURN_CHARGE
- 保持序列简洁，不要添加不必要的 Skill
"""
```

---

## L2 层：Skill DAG 验证

### 职责

验证 Skill DAG 的可执行性，**不调用 LLM**。

> **注意**: 资源冲突检测已移至 L0 层（Task 级别），L2 层专注于 Skill 级别的**静态验证**。
> 运行时前置条件（如 `gripper_empty`）由 L3 层在执行前动态检查。

### 验证类型划分

| 验证类型 | 负责层级 | 说明 |
|----------|----------|------|
| Task 间资源冲突 | **L0** | 影响 Task DAG 依赖关系 |
| Skill DAG 静态验证 | **L2** | 参数完整性、安全约束、DAG 结构 |
| 运行时前置条件 | **L3** | 依赖运行时状态（如夹爪是否为空） |

### 核心组件

| 组件 | 文件 | 功能 |
|------|------|------|
| SkillDAGValidatorNode | `brain/nodes/l2/skill_dag_validator.py` | DAG 结构与参数验证 |
| SafetyValidatorNode | `brain/nodes/l2/safety_validator.py` | 静态安全约束验证 |

### 验证规则 (基于实际 Skills)

```python
class SkillValidationRules:
    """Skill 验证规则 (基于实际机器人能力)"""

    # ═══════════════════════════════════════════════════════════════
    # L2 静态验证规则 (不依赖运行时状态)
    # ═══════════════════════════════════════════════════════════════

    # 参数完整性检查
    REQUIRED_PARAMS = {
        SkillType.NAV: ["target"],              # 2D 坐标 (x, y)
        SkillType.LOCALIZE: ["entity"],         # 实体语义参数
        SkillType.GRASP: [],                    # bbox 由 LOCALIZE 传递
        SkillType.RELEASE: [],                  # bbox 由上下文传递
        SkillType.TALK: ["template_id", "dynamic_template"],  # 至少一个
        SkillType.TURN_OFF_LIGHT: [],           # 流程化，无必需参数
        SkillType.RETURN_CHARGE: [],            # 流程化，无必需参数
    }

    # 可选参数
    OPTIONAL_PARAMS = {
        SkillType.NAV: [],
        SkillType.LOCALIZE: ["vlm_config", "object_height"],
        SkillType.GRASP: ["object_policy"],
        SkillType.RELEASE: ["bbox"],
        SkillType.TALK: [],
    }

    # 静态安全约束 (不依赖运行时状态)
    STATIC_SAFETY_CONSTRAINTS = {
        SkillType.GRASP: [
            "object_weight_limit",     # 物体重量限制 (从世界模型获取)
            "object_graspable",        # 物体可抓取性
        ],
        SkillType.NAV: [
            "destination_valid",       # 目标位置在知识库中有效
        ],
    }

    # ═══════════════════════════════════════════════════════════════
    # L3 动态验证规则 (依赖运行时状态，执行前检查)
    # ═══════════════════════════════════════════════════════════════

    RUNTIME_PRECONDITIONS = {
        SkillType.GRASP: [
            "gripper_empty",           # 夹爪必须为空 → 运行时检查
            "object_reachable",        # 物体可达 → 运行时检查
            "bbox_available",          # LOCALIZE 结果可用
        ],
        SkillType.RELEASE: [
            "gripper_holding",         # 夹爪必须持有物体 → 运行时检查
            "destination_clear",       # 目标位置无障碍 → 运行时检查
        ],
        SkillType.NAV: [
            "path_exists",             # 路径可达 → 运行时检查 (动态障碍物)
        ],
        SkillType.LOCALIZE: [
            "robot_at_target_area",    # 机器人已到达目标区域
        ],
    }
```

### 验证流程

```
┌─────────────────────────────────────────────────────────────────┐
│ L2 静态验证流程 (构建后、执行前)                                  │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  输入: SkillDAG                                                  │
│                                                                  │
│  Step 1: DAG 结构验证                                            │
│    ├── 检查 DAG 是否有环                                         │
│    ├── 检查所有依赖是否存在                                       │
│    └── 失败 → 返回 "invalid_structure"                           │
│                                                                  │
│  Step 2: 参数完整性检查                                          │
│    ├── 遍历每个 Skill                                            │
│    ├── 检查 REQUIRED_PARAMS 是否齐全                             │
│    └── 失败 → 返回 "missing_params"                              │
│                                                                  │
│  Step 3: 静态安全约束验证                                        │
│    ├── 检查 STATIC_SAFETY_CONSTRAINTS 规则                       │
│    ├── 查询世界模型获取物体属性                                   │
│    └── 失败 → 返回 "safety_violation"                            │
│                                                                  │
│  输出: "valid" | "invalid_structure" | "missing_params" |        │
│        "safety_violation"                                        │
│                                                                  │
│  注意: 运行时前置条件 (gripper_empty 等) 由 L3 层执行前检查       │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### 验证失败处理

```
L2 验证失败
    │
    ├── invalid_structure → 返回 L1 重新构建 Skill DAG
    │
    ├── missing_params → 尝试从世界模型补全，失败则返回 L1
    │
    └── safety_violation → 记录原因，上报用户或触发 Replan
```

---

## L3 层：Skill DAG 执行

### 职责

执行 Skill DAG，管理状态机，处理反馈和 Replan。

### 核心组件

| 组件 | 文件 | 功能 |
|------|------|------|
| SkillSchedulerNode | `brain/nodes/l3/skill_scheduler.py` | Skill 调度器 |
| SkillExecutorNode | `brain/nodes/l3/skill_executor.py` | 调用 Controller 执行 Skill |
| SkillFeedbackHandler | `brain/nodes/l3/skill_feedback_handler.py` | 处理执行反馈 |
| SkillReplannerNode | `brain/nodes/l3/skill_replanner.py` | Skill 级 Replan |

### SkillStatus 状态机

```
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
              │COMPLETED │                  │ RETRYING │ ← retry_count < max
              │    ✓     │                  │    ↻     │
              └──────────┘                  └────┬─────┘
                                                 │ 重试失败
                                                 ▼
                                           ┌──────────┐
                                           │  FAILED  │
                                           │    ✗     │
                                           └────┬─────┘
                                                │ 传播到下游
                                                ▼
                                           ┌──────────┐
                                           │ SKIPPED  │
                                           │    ⊘     │
                                           └──────────┘
```

### 执行流程

```
┌─────────────────────────────────────────────────────────────────┐
│ L3 执行流程                                                      │
├─────────────────────────────────────────────────────────────────┤
│                                                                  │
│  输入: TaskDAG (每个 Task 含 SkillDAG)                           │
│                                                                  │
│  主循环:                                                         │
│    while not task_dag.is_completed():                           │
│      │                                                           │
│      ├── 1. 获取当前可执行的 Task                                │
│      │      ready_tasks = task_dag.get_ready_tasks()            │
│      │                                                           │
│      ├── 2. 对每个 ready Task，执行其 SkillDAG                   │
│      │      for task in ready_tasks:                            │
│      │        │                                                  │
│      │        ├── 获取可执行 Skill                               │
│      │        │   ready_skills = task.skill_dag.get_ready()     │
│      │        │                                                  │
│      │        ├── 调用 Controller 执行                           │
│      │        │   for skill in ready_skills:                    │
│      │        │     controller.execute(skill)                   │
│      │        │                                                  │
│      │        ├── 处理反馈                                       │
│      │        │   if feedback.success:                          │
│      │        │     skill_dag.mark_completed(skill_id)          │
│      │        │   else:                                          │
│      │        │     handle_failure(skill)                       │
│      │        │                                                  │
│      │        └── SkillDAG 完成 → Task 完成                      │
│      │            if task.skill_dag.is_completed():             │
│      │              task_dag.mark_completed(task_id)            │
│      │                                                           │
│      └── 3. 检查是否需要 Task 级 Replan                          │
│             if task_failed and escalate_to_l0:                  │
│               trigger_task_replan()                             │
│                                                                  │
└─────────────────────────────────────────────────────────────────┘
```

### Skill 级 Replan 策略

```python
class SkillReplanStrategy:
    """Skill 级 Replan 策略"""

    def handle_skill_failure(self, skill: SkillNode, error: str) -> ReplanAction:
        """处理 Skill 失败"""

        # 1. 检查是否可重试
        if skill.retry_count < skill.max_retries:
            return ReplanAction.RETRY

        # 2. 检查是否有替代 Skill
        alternative = self.find_alternative_skill(skill, error)
        if alternative:
            return ReplanAction.SUBSTITUTE(alternative)

        # 3. 检查是否可跳过
        if self.can_skip(skill):
            return ReplanAction.SKIP

        # 4. 上报 Task 层
        return ReplanAction.ESCALATE_TO_TASK


class ReplanAction(Enum):
    RETRY = "retry"                 # 重试当前 Skill
    SUBSTITUTE = "substitute"       # 替换为其他 Skill
    SKIP = "skip"                   # 跳过 (如果允许)
    ESCALATE_TO_TASK = "escalate"   # 上报 Task 层 Replan
```

### 失败上报机制

```
Skill 失败
    │
    ▼
┌─────────────────────────────────────────┐
│ retry_count < max_retries?              │
│   Yes → 重试 (RETRYING 状态)            │
│   No  → 继续判断                        │
└─────────────────────────────────────────┘
    │ No
    ▼
┌─────────────────────────────────────────┐
│ 有替代 Skill?                           │
│   Yes → 替换执行                        │
│   No  → 继续判断                        │
└─────────────────────────────────────────┘
    │ No
    ▼
┌─────────────────────────────────────────┐
│ 可跳过?                                 │
│   Yes → 跳过，继续执行                  │
│   No  → 上报 Task 层                    │
└─────────────────────────────────────────┘
    │ No
    ▼
┌─────────────────────────────────────────┐
│ 上报 Task 层 (L0 Replan)                │
│   • Task 标记为 FAILED                  │
│   • 触发 TaskDAG.replan_failed_subgraph │
└─────────────────────────────────────────┘
```

---

## LLM 调用统计

| 层级 | LLM 调用 | 条件 |
|------|---------|------|
| L0 | 1 次 | Task DAG 解析 |
| L1 | 0-1 次 | 模板置信度 < 0.7 时调用 |
| L2 | 0 次 | 纯规则验证 |
| L3 | 0 次 | 执行调度 |
| **总计** | **1-2 次** | |

---

## 与现有代码的对照

### 需要保留的设计

| 现有组件 | 保留/修改 | 说明 |
|----------|----------|------|
| EntityLinkerNode | 合并到 L1 | 实体绑定逻辑保留，合并到 SkillParamBinder |
| IntentRefinerNode | 废弃 | 被 SkillDAGBuilder 替代 |
| ConflictAnalyzerNode | 移至 L0 | Task 级资源冲突检测，重命名为 ResourceConflictDetector |
| SafetyValidatorNode | 保留 | 扩展为静态安全约束验证 |
| SupervisorFSMNode | 重构 | 改为 SkillScheduler |
| ExecuteActionSequenceNode | 重构 | 改为 SkillExecutor |
| ControllerFeedbackHandlerNode | 保留 | 扩展为 SkillFeedbackHandler |

### 需要新增的组件

| 新组件 | 层级 | 功能 |
|--------|------|------|
| ResourceConflictDetector | **L0** | Task 间资源冲突检测 |
| SkillTemplateLibrary | L1 | Skill 模板库 |
| SkillDAGBuilderNode | L1 | Skill DAG 构建 |
| SkillParamBinderNode | L1 | 参数绑定 |
| SkillDAGValidatorNode | L2 | DAG 结构与参数验证 |
| RuntimePreconditionChecker | L3 | 运行时前置条件检查 |
| SkillSchedulerNode | L3 | Skill 调度 |
| SkillExecutorNode | L3 | Skill 执行 |
| SkillReplannerNode | L3 | Skill 级 Replan |

---

## 实现路线图

```
Phase 0: L0 层资源冲突检测 (P0) 【新增】
├── [ ] 实现 ResourceConflictDetector
├── [ ] 定义互斥资源类型
├── [ ] 实现冲突检测逻辑
├── [ ] 实现 DAG 依赖调整
└── [ ] 集成到 L0 流程

Phase 1: 数据结构 (P0)
├── [ ] 定义 SkillType 枚举
├── [ ] 定义 SkillNode, SkillDAG 数据结构
├── [ ] 扩展 TaskNode 支持内嵌 SkillDAG
└── [ ] 编写单元测试

Phase 2: L1 Skill DAG 构建 (P0)
├── [ ] 实现 SkillTemplateLibrary
├── [ ] 实现 SkillDAGBuilderNode (模板匹配)
├── [ ] 实现按需 LLM 调整逻辑
├── [ ] 实现 SkillParamBinderNode
└── [ ] 集成测试

Phase 3: L2 静态验证 (P1)
├── [ ] 实现 SkillDAGValidatorNode (结构+参数)
├── [ ] 扩展 SafetyValidatorNode (静态安全约束)
├── [ ] 实现验证失败处理流程
└── [ ] 集成测试

Phase 4: L3 执行 (P1)
├── [ ] 实现 RuntimePreconditionChecker (动态前置条件)
├── [ ] 实现 SkillSchedulerNode
├── [ ] 实现 SkillExecutorNode
├── [ ] 实现 SkillFeedbackHandler
├── [ ] 实现 SkillReplannerNode
└── [ ] 端到端测试

Phase 5: 集成与优化 (P2)
├── [ ] 重构 main_flow.py
├── [ ] 与 L0 层集成
├── [ ] 性能优化
└── [ ] 文档完善
```

---

## 附录：完整示例

### 示例：DELIVERY Task 的完整流程

```
用户指令: "把红色盒子拿给小明"

═══════════════════════════════════════════════════════════════════
L0: Task DAG 构建 (1 次 LLM)
═══════════════════════════════════════════════════════════════════

TaskDAG:
  └── T1 (DELIVERY)
        task_type: DELIVERY
        verb: "拿给"
        objects: {item: "红色盒子", recipient: "小明"}
        aligned_entities:
          "红色盒子": {world_id: "box_001", position: [1.2, 0.5, 0.8]}
          "小明": {world_id: "person_007", position: [3.0, 2.0, 0.0]}

═══════════════════════════════════════════════════════════════════
L1: Skill DAG 构建 (0 次 LLM - 模板置信度 0.9)
═══════════════════════════════════════════════════════════════════

模板匹配: DELIVERY → standard_delivery (confidence: 0.9)
置信度 >= 0.7 → 不调用 LLM

T1.skill_dag:
  ├── S1 (LOCATE)
  │     params: {target: "box_001"}
  │     dependencies: []
  │
  ├── S2 (NAVIGATE)
  │     params: {target: [1.2, 0.5, 0.8]}
  │     dependencies: [S1]
  │
  ├── S3 (PICK)
  │     params: {object: "box_001"}
  │     dependencies: [S2]
  │
  ├── S4 (NAVIGATE)
  │     params: {target: [3.0, 2.0, 0.0]}
  │     dependencies: [S3]
  │
  └── S5 (HANDOVER)
        params: {recipient: "person_007"}
        dependencies: [S4]

═══════════════════════════════════════════════════════════════════
L2: 验证 (0 次 LLM)
═══════════════════════════════════════════════════════════════════

前置条件检查:
  ✓ S1 (LOCATE): 无特殊前置条件
  ✓ S2 (NAVIGATE): path_exists → 通过
  ✓ S3 (PICK): gripper_empty → 通过, object_reachable → 通过
  ✓ S4 (NAVIGATE): path_exists → 通过
  ✓ S5 (HANDOVER): gripper_holding → 通过 (S3 后), recipient_present → 通过

安全约束:
  ✓ S3 (PICK): object_weight_limit → 通过

结果: "valid"

═══════════════════════════════════════════════════════════════════
L3: 执行 (0 次 LLM)
═══════════════════════════════════════════════════════════════════

执行序列:
  1. S1 (LOCATE) → RUNNING → COMPLETED
  2. S2 (NAVIGATE) → RUNNING → COMPLETED
  3. S3 (PICK) → RUNNING → COMPLETED
  4. S4 (NAVIGATE) → RUNNING → COMPLETED
  5. S5 (HANDOVER) → RUNNING → COMPLETED

T1.skill_dag.is_completed() → True
T1.status → COMPLETED
TaskDAG.is_completed() → True

═══════════════════════════════════════════════════════════════════
总 LLM 调用: 1 次 (L0)
═══════════════════════════════════════════════════════════════════
```
