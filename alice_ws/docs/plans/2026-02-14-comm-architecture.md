# 通讯接口架构文档

> 更新日期: 2026-02-14
> 适用范围: Brain 层全部通讯机制 (ROS2Sim 仿真 + ROS2Comm HTTP 实机)

---

## 1. 系统架构总览

```
┌──────────────────────────────────────────────────────────────────────────────┐
│                              Brain 层                                         │
│                                                                              │
│  ┌──────────┐   ┌──────────┐   ┌──────────┐   ┌──────────────────────┐      │
│  │ L0 解析   │──▶│ L1 规划   │──▶│ L2 校验   │──▶│ L3 执行循环          │      │
│  │TaskDAG   │   │SkillDAG  │   │安全/冲突  │   │ Scheduler→Executor  │      │
│  │Parser    │   │Builder   │   │Validator  │   │ →FeedbackHandler    │      │
│  └──────────┘   └──────────┘   └──────────┘   └────────┬─────────────┘      │
│       ▲                                                  │                    │
│       │                                                  ▼                    │
│  ┌────┴──────────────────────────────────────────────────────────────────┐   │
│  │                    通讯抽象层 (ControllerPort)                          │   │
│  │  ┌─────────────────────────┐  ┌─────────────────────────────────┐    │   │
│  │  │  Ros2SimControllerPort  │  │  Ros2CommControllerPort         │    │   │
│  │  │  (ActionBus + TopicBus) │  │  (HttpClient + HttpServer)      │    │   │
│  │  └────────────┬────────────┘  └───────────────┬─────────────────┘    │   │
│  └───────────────┼───────────────────────────────┼──────────────────────┘   │
│                  │                               │                          │
└──────────────────┼───────────────────────────────┼──────────────────────────┘
                   │                               │
          ─ ─ ─ ─ ┼ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─ ─┼ ─ ─ ─ ─ ─
                   ▼                               ▼
          ┌────────────────┐             ┌──────────────────────────┐
          │  仿真控制器      │             │  实机 机器人本体             │
          │  (FakeController)│             │                          │
          │  内存中模拟       │             │  HTTP Server:            │
          └────────────────┘             │    POST /api/dispatch    │
                                         │  HTTP Client:            │
                                         │    POST → Brain/upstream │
                                         │    POST → Brain/feedback │
                                         └──────────────────────────┘
```

---

## 2. 双模通讯架构

系统支持两种通讯模式，通过 `ControllerPort` 抽象统一接口:

| 模式 | 实现类 | 传输方式 | 适用场景 |
|------|--------|----------|----------|
| ROS2Sim | `Ros2SimControllerPort` | 内存 ActionBus + TopicBus | 开发/测试 |
| ROS2Comm | `Ros2CommControllerPort` | HTTP 三端口 (Client+Server) | 实机部署 |

### 2.1 ROS2Sim 模式 (仿真)

```
Brain                                    仿真控制器
  │                                         │
  │── send_action_sequence(ActionSequence) ─▶│  ActionBus.send_goal()
  │                                         │
  │◀── /controller/feedback ────────────────│  TopicBus.publish()
  │◀── /controller/result ─────────────────│  TopicBus.publish()
  │◀── /controller/skill_dag_complete ─────│  TopicBus.publish()
  │                                         │
```

核心组件:

- `SimClock` — 确定性时钟，支持手动推进
- `SimScheduler` — 优先队列事件调度器，`run_until_idle()` 驱动仿真
- `TopicBus` — 内存 pub/sub 消息总线，支持 `publish()` / `subscribe()` / `take()`
- `ActionBus` — 仿真 ROS2 Action 服务，Goal/Feedback/Result 模式
- `QoSProfile` — 简化 QoS 配置 (队列深度、可靠性、超时)

### 2.2 ROS2Comm 模式 (实机) — 三端口架构

系统采用三端口分离设计，Brain 同时作为 HTTP Client (下发) 和 HTTP Server (接收上行+反馈):

```
┌──────────────────────────────────────┐     ┌──────────────────────────────────┐
│            Brain 层                    │     │          机器人本体                │
│                                      │     │                                  │
│  ┌────────────────────────────────┐  │     │  ┌────────────────────────────┐  │
│  │  Brain HTTP Server (接收端)     │  │     │  │  机器人 HTTP Client (推送端) │  │
│  │                                │  │     │  │                            │  │
│  │  POST /brain/upstream  ◀───────│──│─────│──│── 端口1: 上行数据           │  │
│  │  POST /brain/feedback  ◀───────│──│─────│──│── 端口3: 执行反馈           │  │
│  └────────────────────────────────┘  │     │  └────────────────────────────┘  │
│                                      │     │                                  │
│  ┌────────────────────────────────┐  │     │  ┌────────────────────────────┐  │
│  │  Brain HTTP Client (下发端)     │  │     │  │  机器人 HTTP Server (接收端) │  │
│  │                                │  │     │  │                            │  │
│  │  端口2: 下发 SkillDAG ─────────│──│─────│──│──▶ POST /api/dispatch      │  │
│  └────────────────────────────────┘  │     │  └────────────────────────────┘  │
└──────────────────────────────────────┘     └──────────────────────────────────┘
```

#### 三端口职责总览

| 端口 | 方向 | 路径 | 职责 | 触发方式 |
|------|------|------|------|---------|
| 端口1 上行 | 机器人 → Brain | `POST /brain/upstream` | 当前执行人 + 位置 + 用户问题 | 机器人主动推送 |
| 端口2 下发 | Brain → 机器人 | `POST /api/dispatch` | 下发 SkillDAG | Brain 主动下发 |
| 端口3 反馈 | 机器人 → Brain | `POST /brain/feedback` | 执行结果 (成功/失败+详情) | 机器人执行完毕后推送 |

#### 端口1: 上行端口 — `POST /brain/upstream`

机器人本体主动推送当前状态和用户指令到 Brain:

- `operator_id` + `operator_position` → 更新 WorldState，供 L1 EntityLinker 使用
- `user_query` 非空时 → 作为新的 Instruction 注入 L0 TaskDAGParser，启动新的规划流程
- 支持两种用户问题来源: 机器人语音转发 (`"voice"`) 和 UI 直接发送 (`"ui"`)

#### 端口2: 下发端口 — `POST {robot_url}/api/dispatch`

Brain 将规划好的 SkillDAG 转换为精简格式下发给机器人:

- 保持现有 `RosTaskDispatch` 格式不变
- 每次下发一个 TaskNode 对应的 SkillDAG
- 成功反馈后自动下发下一个顺位的 SkillDAG

#### 端口3: 反馈端口 — `POST /brain/feedback`

机器人执行完 SkillDAG 后推送结果到 Brain:

- `code=1` (成功): Brain 标记当前 Task 完成，调度并下发下一个 TaskNode 的 SkillDAG
- `code=0` (失败): 携带 `severity` + `failed_skill` + `vlm_summary`，进入 Task 级 Replan 流程
- 异常检测 (抓取滑落、定位偏差、路径阻断、目标物消失等) 均在机器人端规则引擎完成，Brain 信任 severity 分级结果

核心组件:

- `BrainHttpServer` — Brain 端 HTTP 服务器 (接收上行数据 + 执行反馈)
- `HttpDispatchClient` — Brain 端 HTTP 下发客户端 (POST 下发 SkillDAG)
- `RosTaskDispatch` — 精简下发格式 `{ID, skills: [...]}`
- `SkillDAGFeedback` — 执行反馈 `{task_id, code, severity, failed_skill, vlm_summary}`
- `UpstreamReport` — 上行数据 `{operator_id, operator_position, user_query}`

---

## 3. Topic 注册表

所有 Topic 集中定义在 `brain/contracts/topics.py`:

```
┌─────────────────────────────────────────────────────────────────┐
│                        Topic 注册表                              │
├─────────────────────────────────┬───────────┬───────────────────┤
│ Topic                           │ 方向       │ 消息类型           │
├─────────────────────────────────┼───────────┼───────────────────┤
│                    输入通道                                       │
├─────────────────────────────────┼───────────┼───────────────────┤
│ /brain/input/instruction        │ User→Brain│ Instruction       │
├─────────────────────────────────┼───────────┼───────────────────┤
│                    控制器通道                                     │
├─────────────────────────────────┼───────────┼───────────────────┤
│ /controller/status              │ Ctrl→Brain│ (未注册)           │
│ /controller/feedback            │ Ctrl→Brain│ ControllerFeedback│
│ /controller/result              │ Ctrl→Brain│ ControllerFeedback│
│ /controller/skill_dag_complete  │ Ctrl→Brain│ SkillDAGCompleteMsg│
├─────────────────────────────────┼───────────┼───────────────────┤
│                    安全通道                                       │
├─────────────────────────────────┼───────────┼───────────────────┤
│ /safety/collision               │ Sensor→Brain│ CollisionMsg    │
│ /safety/force_limit             │ Sensor→Brain│ ForceLimitMsg   │
├─────────────────────────────────┼───────────┼───────────────────┤
│                    夹爪通道                                       │
├─────────────────────────────────┼───────────┼───────────────────┤
│ /gripper/contact                │ Sensor→Brain│ GripperContactMsg│
│ /gripper/slip_detect            │ Sensor→Brain│ SlipDetectMsg   │
├─────────────────────────────────┼───────────┼───────────────────┤
│                    感知通道                                       │
├─────────────────────────────────┼───────────┼───────────────────┤
│ /perception/object_lost         │ Sensor→Brain│ (未注册)         │
│ /perception/confidence          │ Sensor→Brain│ ConfidenceMsg   │
└─────────────────────────────────┴───────────┴───────────────────┘
```

## 4. Action 注册表

所有 Action 集中定义在 `brain/contracts/actions.py`:

```
┌──────────────────────────────────────┬───────────┬──────────────────────────────┐
│ Action                               │ 方向       │ Goal / Result 类型            │
├──────────────────────────────────────┼───────────┼──────────────────────────────┤
│ /controller/execute_action_sequence  │ Brain→Ctrl│ ActionSequence / CtrlFeedback│
│ /navigation/navigate_to             │ Brain→Ctrl│ (未注册)                      │
│ /manipulation/grasp                  │ Brain→Ctrl│ (未注册)                      │
└──────────────────────────────────────┴───────────┴──────────────────────────────┘
```

---

## 5. 消息类型定义

### 5.1 用户输入

```python
class Instruction(BaseModel):
    type: str           # "text" | "voice"
    content: str        # 指令内容
    timestamp: float
    session_id: str
```

### 5.2 动作序列 (Brain → Controller)

```python
class ActionSequence(BaseModel):
    task_id: str
    priority: Priority          # CRITICAL | HIGH | NORMAL | LOW
    primitives: List[ActionPrimitive]

class ActionPrimitive(BaseModel):
    primitive: PrimitiveType    # STOP_MOVE | MOVE_TO | OPEN_GRIPPER
                                # | CLOSE_GRIPPER | ROTATE_ARM
    params: Dict[str, Any]
```

### 5.3 控制器反馈 (Controller → Brain)

```python
class ControllerFeedback(BaseModel):
    task_id: str
    goal_id: str
    status: FeedbackStatus      # SUCCEEDED | FAILED | CANCELED | IN_PROGRESS
    progress: float
    error_message: Optional[str]
    result: Optional[Dict]
```

### 5.4 SkillDAG 完成信号 (Controller → Brain)

```python
class SkillDAGCompleteMsg(BaseModel):
    header: RosHeader           # {stamp: float, frame_id: str}
    task_id: str                # 完成的 TaskNode ID
    status: str                 # "completed" | "failed"
    error: Optional[str]
    result: Optional[Dict]
```

### 5.5 安全/感知消息

```python
class CollisionMsg(BaseModel):       # /safety/collision
    header: RosHeader
    detected: bool
    distance: float
    object_id: Optional[str]

class ForceLimitMsg(BaseModel):      # /safety/force_limit
    header: RosHeader
    exceeded: bool
    current_force: float
    limit: float

class GripperContactMsg(BaseModel):  # /gripper/contact
    header: RosHeader
    in_contact: bool
    contact_force: float

class SlipDetectMsg(BaseModel):      # /gripper/slip_detect
    header: RosHeader
    slip_detected: bool
    slip_value: float               # 0.0 ~ 1.0

class ConfidenceMsg(BaseModel):      # /perception/confidence
    header: RosHeader
    object_id: str
    confidence: float               # 0.0 ~ 1.0
```

### 5.6 HTTP 三端口消息协议

#### 端口1: 上行数据 (机器人 → Brain)

```python
class UpstreamReport(BaseModel):        # POST /brain/upstream
    operator_id: str                     # 当前执行人 ID
    operator_position: Dict[str, float]  # 执行人位置 {x, y, z}
    user_query: Optional[str]            # 用户问题 (语音/UI 转发)
    query_source: Optional[str]          # "voice" | "ui" | None
    timestamp: float
```

#### 端口2: 下发 SkillDAG (Brain → 机器人)

```python
class RosTaskDispatch(BaseModel):        # POST /api/dispatch
    ID: str                              # 操作员 ID
    skills: List[RosSkillItem]           # 按拓扑排序的 skill 列表

class RosSkillItem(BaseModel):
    skill_id: int                        # ROS 层技能序号
    params: Dict[str, Any]
```

#### 端口3: 执行反馈 (机器人 → Brain)

```python
class SkillDAGFeedback(BaseModel):       # POST /brain/feedback
    task_id: str                         # 对应的 TaskNode ID
    code: int                            # 1=成功, 0=失败
    # --- 以下字段仅 code=0 时有值 ---
    severity: Optional[str]              # "minor" | "major" | "critical"
    failed_skill: Optional[str]          # 中断的 skill 名称/ID
    vlm_summary: Optional[str]           # VLM 对下层执行情况的总结
    timestamp: float
```

#### 反馈处理逻辑

| code | severity | Brain 行为 |
|------|----------|-----------|
| 1 | — | 标记当前 Task 完成，下发下一个顺位 TaskNode 的 SkillDAG |
| 0 | `minor` | 回到 L1 重新生成当前 Task 的 SkillDAG，结合 vlm_summary 调整策略后重新下发 |
| 0 | `major` | 回到 L1 重新规划从失败 Task 开始的所有后续 Task，逐个重新生成 SkillDAG 下发 |
| 0 | `critical` | 回到 L0 废弃整个 TaskDAG，重新解析用户指令，全部重新规划 |

> 注: 异常检测 (抓取滑落、定位偏差、路径阻断、目标物消失等) 均在机器人端规则引擎完成，
> Brain 直接信任 severity 分级结果进行路由，不重复判断。

---

## 6. L3 执行循环 — 数据流详解

### 6.1 ROS2Sim 模式 (仿真) — 内存轮询

仿真模式下，L3 通过 TopicBus 轮询获取反馈，Skill 级别逐个调度:

```
                         ┌─────────────────────────────────────────────┐
                         │            L3 执行循环 (仿真模式)              │
                         │                                             │
  L2 SafetyValidator ───▶│  ┌──────────────┐                          │
                         │  │ SkillScheduler│◀─── "continue"/"task_completed"
                         │  │              │◀─── "dag_complete" ──────┐│
                         │  │              │◀─── "skip" ──────────┐  ││
                         │  └──┬───┬───┬───┘                      │  ││
                         │     │   │   │                          │  ││
                         │     │   │   └── "wait" ──────────┐     │  ││
                         │     │   │                        │     │  ││
                         │     │   └── "completed"          │     │  ││
                         │     │       (流程结束)             │     │  ││
                         │     │                            │     │  ││
                         │     ▼ "execute"                  │     │  ││
                         │  ┌──────────────┐                │     │  ││
                         │  │ SkillExecutor │                │     │  ││
                         │  │              │                │     │  ││
                         │  │ Skill→Action │                │     │  ││
                         │  │ 发送到控制器   │                │     │  ││
                         │  └──────┬───────┘                │     │  ││
                         │         │                        │     │  ││
                         │         ▼ "default"              │     │  ││
                         │  ┌──────────────────┐◀───────────┘     │  ││
                         │  │ DAG Completion   │                  │  ││
                         │  │ Listener         │── "timeout" ──▶自身 ││
                         │  │                  │                  │  ││
                         │  │ 轮询 TopicBus:    │                  │  ││
                         │  │ · /ctrl/feedback │                  │  ││
                         │  │ · /ctrl/dag_done │──────────────────┼──┘│
                         │  │ · /ctrl/result   │                  │   │
                         │  └──────┬───────────┘                  │   │
                         │         │ "feedback_received"          │   │
                         │         ▼                              │   │
                         │  ┌──────────────────┐                  │   │
                         │  │ FeedbackHandler  │── "replan" ──┐   │   │
                         │  │                  │              │   │   │
                         │  │ 更新 SkillDAG 状态│── "retry" ──▶Executor
                         │  │ 检查 Task 完成    │              │   │   │
                         │  └──────────────────┘              │   │   │
                         │         │ "continue"/"task_completed"  │   │
                         │         └──────────────────────────────┼───┘
                         │                                    │
                         │  ┌──────────────┐                  │
                         │  │ SkillReplanner│◀────────────────┘
                         │  │              │── "retry"/"substitute" ──▶Executor
                         │  │              │── "skip" ──▶Scheduler
                         │  │              │── "escalate" ──▶ReplanFlow
                         │  └──────────────┘
                         └─────────────────────────────────────────────┘
```

仿真模式执行流程:

```
1. Scheduler 检查 TaskDAG，找到 ready 的 Task 和 Skill
2. Scheduler → "execute" → Executor
3. Executor 将 Skill 转换为 ActionSequence，通过 ControllerPort 发送
4. Executor → "default" → Listener
5. Listener 轮询 TopicBus (每 50ms，最长 30s)
   - 每次轮询前调用 scheduler.run_until_idle() 推进仿真
6. 收到 /controller/feedback → "feedback_received" → FeedbackHandler
7. FeedbackHandler 更新 SkillDAG 状态:
   - SUCCEEDED → 标记完成，检查 SkillDAG 是否全部完成
   - 单个 skill 完成 → "continue" → Scheduler (调度下一个 skill)
   - 整个 task 完成 → "task_completed" → Scheduler (调度下一个 task)
8. 所有 task 完成 → Scheduler 返回 "completed" → 流程结束
```

### 6.2 ROS2Comm 模式 (实机) — HTTP 推送

实机模式下，Brain 整体下发 SkillDAG，机器人执行完毕后主动推送反馈，无需轮询:

```
┌──────────────────────────────────────────────────────────────────────────┐
│                    L3 执行循环 (HTTP 推送模式)                              │
│                                                                          │
│                                                                          │
│  L2 SafetyValidator ───▶ ┌──────────────┐                               │
│                          │ TaskScheduler │◀──── "next_task" ────────┐    │
│                          │              │                          │    │
│                          │ 检查 TaskDAG  │                          │    │
│                          │ 找 ready Task │                          │    │
│                          └──────┬───────┘                          │    │
│                                 │                                  │    │
│                           ┌─────┴─────┐                            │    │
│                           │           │                            │    │
│                      有 ready Task  全部完成                         │    │
│                           │        → 流程结束                       │    │
│                           ▼                                        │    │
│                    ┌──────────────┐                                 │    │
│                    │ SkillDAG     │                                 │    │
│                    │ Dispatcher   │                                 │    │
│                    │              │                                 │    │
│                    │ build_ros_   │                                 │    │
│                    │ dispatch()   │                                 │    │
│                    │ POST /api/   │                                 │    │
│                    │ dispatch     │                                 │    │
│                    └──────┬───────┘                                 │    │
│                           │                                        │    │
│                           ▼ 等待机器人反馈                           │    │
│                    ┌──────────────────┐                             │    │
│                    │ BrainHttpServer  │                             │    │
│                    │                  │                             │    │
│                    │ POST /brain/     │                             │    │
│                    │ feedback 回调    │                             │    │
│                    └──────┬───────────┘                             │    │
│                           │                                        │    │
│                     ┌─────┴─────┐                                  │    │
│                     │           │                                  │    │
│                   code=1     code=0                                │    │
│                   (成功)      (失败)                                │    │
│                     │           │                                  │    │
│                     │           ▼                                  │    │
│                     │    ┌──────────────────┐                      │    │
│                     │    │ TaskReplanner    │                      │    │
│                     │    │                  │                      │    │
│                     │    │ 根据 severity:    │                      │    │
│                     │    │ minor → L1 重规划 │──── 重新下发 ────────┘    │
│                     │    │         当前 Task │                          │
│                     │    │ major → L1 重规划 │──── 重规划后续全部 ──────┘
│                     │    │         后续 Tasks│
│                     │    │ critical → L0    │──── 废弃 TaskDAG 重来
│                     │    └──────────────────┘
│                     │
│                     └──── "next_task" ──────────────────────────────┘
│
└──────────────────────────────────────────────────────────────────────────┘
```

#### 6.2.1 正常执行流程 (HTTP)

```
1. TaskScheduler 检查 TaskDAG，找到下一个 ready 的 TaskNode
2. build_ros_dispatch(skill_dag) 将 SkillDAG 转换为 RosTaskDispatch
3. POST /api/dispatch 下发到机器人
4. Brain 等待机器人推送反馈 (POST /brain/feedback)
5. 收到 code=1 → 标记当前 Task 完成
6. TaskScheduler 调度下一个 TaskNode → 回到步骤 2
7. 所有 Task 完成 → 流程结束
```

#### 6.2.2 完整交互时序

```
机器人                              Brain
  │                                   │
  │── POST /brain/upstream ──────────▶│  更新 WorldState / 触发新任务
  │   {operator, position, query}     │
  │                                   │  L0→L1→L2 规划完成
  │                                   │
  │◀── POST /api/dispatch ───────────│  下发 Task1 的 SkillDAG
  │    {ID, skills: [...]}            │
  │                                   │
  │    ... 机器人执行 Task1 ...        │
  │                                   │
  │── POST /brain/feedback ──────────▶│  code=1 → 成功
  │   {task_id, code: 1}              │
  │                                   │
  │◀── POST /api/dispatch ───────────│  下发 Task2 的 SkillDAG
  │    {ID, skills: [...]}            │
  │                                   │
  │    ... 机器人执行 Task2 失败 ...    │
  │                                   │
  │── POST /brain/feedback ──────────▶│  code=0, severity=minor
  │   {task_id, code: 0,              │  → L1 重新生成 Task2 的 SkillDAG
  │    severity: "minor",             │
  │    failed_skill: "grasp",         │
  │    vlm_summary: "物体滑落..."}     │
  │                                   │
  │◀── POST /api/dispatch ───────────│  重新下发修正后的 Task2 SkillDAG
  │                                   │
  │    ... 执行成功 ...                │
  │                                   │
  │── POST /brain/feedback ──────────▶│  code=1 → 继续 Task3...
  │                                   │
```

### 6.3 失败 Replan 分级策略

实机模式下，异常检测在机器人端规则引擎完成，Brain 根据 severity 路由:

```
                    POST /brain/feedback
                    {code: 0, severity, failed_skill, vlm_summary}
                              │
                              ▼
                    ┌──────────────────┐
                    │ 读取 severity     │
                    └────────┬─────────┘
                             │
              ┌──────────────┼──────────────┐
              │              │              │
           minor          major         critical
              │              │              │
              ▼              ▼              ▼
        ┌──────────┐  ┌──────────┐  ┌──────────────┐
        │ L1 重规划  │  │ L1 重规划  │  │ L0 重新解析   │
        │ 当前 Task │  │ 失败 Task │  │ 废弃 TaskDAG │
        │          │  │ + 后续全部 │  │ 重新规划全部  │
        │ 结合 vlm_ │  │ Task     │  │              │
        │ summary  │  │          │  │ 重新生成      │
        │ 调整策略  │  │ 重新生成   │  │ 全部 SkillDAG│
        └────┬─────┘  │ SkillDAG │  └──────┬───────┘
             │        └────┬─────┘         │
             ▼             ▼               ▼
        重新下发       逐个重新下发      从 Task1 开始
        当前 Task     后续所有 Task    全部重新下发
```

| severity | 回退层级 | Replan 范围 | 典型触发场景 |
|----------|---------|------------|------------|
| `minor` | L1 | 仅当前失败 Task | 抓取滑落、定位偏差 |
| `major` | L1 | 失败 Task + 所有后续 Task | 路径阻断、目标物消失 |
| `critical` | L0 | 废弃整个 TaskDAG，全部重来 | 环境剧变、安全事件 |

---

## 7. 契约验证机制

`ContractValidator` 提供运行时消息类型校验:

```python
validator = ContractValidator(strict=True)

# 验证 Topic 消息
validator.validate_topic_msg("/controller/feedback", msg)

# 验证 Action Goal
validator.validate_action_goal("/controller/execute_action_sequence", goal)

# 验证 Action Result
validator.validate_action_result("/controller/execute_action_sequence", result)
```

`ValidatedBus` 包装 TopicBus/ActionBus，自动在 publish/send_goal 时校验消息格式。

---

## 8. 文件索引

```
brain/
├── contracts/                          # 契约定义层
│   ├── topics.py                       # Topic 枚举 (TopicName)
│   ├── actions.py                      # Action 枚举 (ActionName)
│   ├── messages.py                     # 消息类型 (Pydantic models)
│   └── registry.py                     # 契约注册表 + 验证器
│
├── interfaces/                         # 通讯实现层
│   ├── controller_ports.py             # 抽象接口 + Ros2SimControllerPort
│   │
│   ├── ros2_sim/                       # 仿真通讯
│   │   ├── clock.py                    # SimClock
│   │   ├── scheduler.py               # SimScheduler
│   │   ├── qos.py                      # QoSProfile
│   │   ├── topics.py                   # TopicBus (pub/sub)
│   │   ├── actions.py                  # ActionBus (goal/feedback/result)
│   │   └── validated_bus.py            # 带契约校验的 Bus 包装
│   │
│   └── ros2_comm/                      # 实机 HTTP 通讯
│       ├── schemas.py                  # RosTaskDispatch, SkillDAGFeedback, UpstreamReport
│       ├── skill_dispatch.py           # SkillDAG → ROS 格式转换
│       ├── http_client.py             # HttpDispatchClient (Brain→机器人)
│       └── http_server.py             # BrainHttpServer (机器人→Brain)
│
├── integration/
│   └── ros2_comm_port.py              # Ros2CommControllerPort (HTTP 三端口)
│
├── nodes/l3/                           # L3 执行层节点
│   ├── skill_scheduler.py             # 调度器
│   ├── skill_executor.py              # 执行器 (Skill→ActionSequence)
│   ├── skill_dag_listener.py          # 完成监听器 (仿真模式: 轮询 TopicBus)
│   ├── skill_feedback_handler.py      # 反馈处理器
│   ├── skill_replanner.py            # 重规划器 (仿真模式: Skill 级)
│   └── task_replanner.py             # Task 级重规划器 (实机模式: severity 路由)
│
├── flows/
│   ├── main_flow.py                   # 主流程 (含 L3 执行循环)
│   ├── replan_flow.py                 # Replan 流程 (L1/L0 回退重规划)
│   └── monitor_flow.py               # 异步监控流 (中断检测)
│
└── app/
    └── run_sim.py                     # 仿真入口 (基础设施初始化)
```

