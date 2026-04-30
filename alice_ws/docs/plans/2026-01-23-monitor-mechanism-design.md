# 监听机制设计文档

## 概述

本设计实现一个分层监听机制：
- **下层（Controller）**：维护监听模式映射表，根据 `monitor_mode_id` 激活对应监听，本地处理常规异常
- **上层（Brain/LLM）**：只在下层无法处理时介入，维护滑动窗口记忆提供决策上下文

## 核心设计原则

1. **数字映射**：上下层通过 `monitor_mode_id` 通信，下层查本地表
2. **Step-level 覆盖**：Task 有默认监听模式，单个 step 可覆盖
3. **按需上报**：成功时只上报进度 flag，失败时才汇总上报
4. **滑动窗口记忆**：固定条数 + 关键事件保留，session 绑定

---

## 数据结构定义

### 1. TaskCommand — 上层下发给下层

```python
class TaskCommand(BaseModel):
    task_id: int                                    # 任务类型 ID
    params: Dict[str, Any]                          # 任务参数
    monitor_mode_id: int                            # 默认监听模式 ID
    step_monitor_overrides: Optional[Dict[int, int]] = None  # step_idx → mode_id 覆盖
```

**示例：**
```python
TaskCommand(
    task_id=2,  # PICK_AND_PLACE
    params={"target": "red_cup", "dest": "table_b"},
    monitor_mode_id=1,  # 默认 MODE_CTRL_SAFETY
    step_monitor_overrides={
        2: 2,  # step[2] CLOSE_GRIPPER → MODE_GRASP
        4: 3,  # step[4] SEARCH → MODE_VLM_SEARCH
    }
)
```

---

### 2. MONITOR_MODE_TABLE — 下层监听模式映射表

```python
MONITOR_MODE_TABLE = {
    0: {  # MODE_BASIC
        "name": "basic",
        "watch_topics": ["/controller/status"],
        "thresholds": {},
        "escalation": "log_only"
    },
    1: {  # MODE_CTRL_SAFETY
        "name": "ctrl_safety",
        "watch_topics": [
            "/controller/feedback",
            "/safety/collision",
            "/safety/force_limit"
        ],
        "thresholds": {
            "force_limit": 50.0,
            "collision_dist": 0.05
        },
        "escalation": "pause_and_report"
    },
    2: {  # MODE_GRASP
        "name": "grasp",
        "watch_topics": [
            "/controller/feedback",
            "/safety/collision",
            "/gripper/contact",
            "/gripper/slip_detect"
        ],
        "thresholds": {
            "slip_threshold": 0.1,
            "grip_force_min": 5.0
        },
        "escalation": "retry_or_report"
    },
    3: {  # MODE_VLM_SEARCH
        "name": "vlm_search",
        "watch_topics": [
            "/controller/feedback",
            "/perception/object_lost",
            "/perception/confidence"
        ],
        "thresholds": {
            "confidence_min": 0.7
        },
        "escalation": "vlm_summary_to_llm"
    }
}
```

---

### 3. StepProgress — 下层每步完成后上报

```python
class StepStatus(str, Enum):
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRYING = "retrying"

class StepProgress(BaseModel):
    task_id: int
    step_idx: int
    status: StepStatus
    result_summary: Optional[str] = None  # e.g. "gripper closed at 15N"
    timestamp: float
```

---

### 4. EscalationReport — 下层无法处理时上报

```python
class EscalationReport(BaseModel):
    task_id: int
    step_idx: int
    monitor_mode_id: int
    # VLM 生成的结构化摘要
    summary: str  # e.g. "抓取过程中检测到滑动，重试2次仍失败"
    failure_type: str  # e.g. "SLIP_DETECTED", "OBJECT_LOST", "FORCE_EXCEEDED"
    # 关键事件序列
    event_sequence: List[Dict[str, Any]]  # [{topic, timestamp, value}, ...]
    # 建议动作（可选）
    suggested_action: Optional[str] = None  # e.g. "REGRASP", "REPLAN", "CLARIFY"
    timestamp: float
```

---

### 5. ExecutionMemory — 上层滑动窗口记忆

```python
class MemoryEntryType(str, Enum):
    STEP = "step"
    QA = "qa"
    ESCALATION = "escalation"
    REPLAN = "replan"

class MemoryEntry(BaseModel):
    entry_type: MemoryEntryType
    timestamp: float
    content: Dict[str, Any]
    is_critical: bool = False  # 关键事件标记

class ExecutionMemory(BaseModel):
    session_id: str
    window_size: int = 20
    entries: List[MemoryEntry] = []          # 普通事件，FIFO 滑动
    critical_entries: List[MemoryEntry] = [] # 关键事件，session 内永久保留

    def add(self, entry: MemoryEntry):
        """添加记忆条目"""
        if entry.is_critical:
            self.critical_entries.append(entry)
        else:
            self.entries.append(entry)
            while len(self.entries) > self.window_size:
                self.entries.pop(0)

    def get_context(self) -> List[MemoryEntry]:
        """返回给 LLM 的上下文：关键事件 + 滑动窗口"""
        return self.critical_entries + self.entries

    def clear_session(self):
        """新 session 开始时清空"""
        self.entries.clear()
        self.critical_entries.clear()
```

**关键事件自动标记规则：**
- `step.status == FAILED` → `is_critical = True`
- `entry_type == ESCALATION` → `is_critical = True`
- `entry_type == QA` → `is_critical = True`
- `entry_type == REPLAN` → `is_critical = True`

---

## 数据流

```
┌─────────────────────────────────────────────────────────────────┐
│                         上层 (Brain/LLM)                         │
├─────────────────────────────────────────────────────────────────┤
│  Intent → TaskTemplate → TaskCommand                            │
│                                                                 │
│  TaskCommand {                                                  │
│    task_id: 2,                                                  │
│    params: {...},                                               │
│    monitor_mode_id: 1,                                          │
│    step_monitor_overrides: {2:2, 4:3}                           │
│  }                                                              │
└──────────────────────────┬──────────────────────────────────────┘
                           │ 下发
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      下层 (Controller)                           │
├─────────────────────────────────────────────────────────────────┤
│  1. 接收 TaskCommand                                            │
│  2. 查 MONITOR_MODE_TABLE[monitor_mode_id]                      │
│  3. 执行每个 step 时：                                           │
│     - 检查 step_monitor_overrides[step_idx]                     │
│     - 有则切换监听模式，无则用默认                                │
│  4. 每步完成 → 上报 StepProgress                                 │
│  5. 监听触发时：                                                 │
│     - 先尝试本地处理（重试、微调）                                │
│     - 无法处理 → VLM 汇总 → 上报 EscalationReport               │
└──────────────────────────┬──────────────────────────────────────┘
                           │
          ┌────────────────┴────────────────┐
          │                                 │
          ▼                                 ▼
   StepProgress                      EscalationReport
   (每步完成)                         (仅失败时)
          │                                 │
          └────────────────┬────────────────┘
                           ▼
┌─────────────────────────────────────────────────────────────────┐
│                      上层 (Brain)                                │
├─────────────────────────────────────────────────────────────────┤
│  ExecutionMemory.add(entry)                                     │
│                                                                 │
│  滑动窗口：[step0✓, step1✓, step2✓, ...]  (最近20条)            │
│  关键事件：[step5✗, escalation, qa1, ...]  (session内永久)      │
│                                                                 │
│  收到 EscalationReport → LLM 决策：REPLAN / CLARIFY / ABORT    │
└─────────────────────────────────────────────────────────────────┘
```

---

## Intent → TaskTemplate 映射

确定性规则，不依赖 LLM 生成：

| Intent | task_id | default monitor_mode | step_overrides |
|--------|---------|---------------------|----------------|
| fetch_object | 1 | 1 (CTRL_SAFETY) | CLOSE_GRIPPER→2 |
| pick_and_place | 2 | 1 (CTRL_SAFETY) | CLOSE_GRIPPER→2, SEARCH→3 |
| stop | 0 | 0 (BASIC) | - |
| navigate | 3 | 1 (CTRL_SAFETY) | - |
| search_object | 4 | 3 (VLM_SEARCH) | - |

---

## 下一步

1. 在 `brain/schemas/` 下实现数据结构
2. 在 `brain/config/` 下添加配置文件
3. 修改 executor 支持 TaskCommand 下发
4. 修改 monitor_flow 支持动态监听切换
5. 实现 ExecutionMemory 并集成到 shared store
