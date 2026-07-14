# ros2_comm — Brain → ROS2 通信模块

## 概述

`ros2_comm` 负责将 Brain 层的 SkillDAG 序列化为标准 JSON 格式，
通过 HTTP 协议下发给机器人端 ROS2 控制器，并轮询等待执行完成。

**通信方式**: HTTP (支持跨主机、跨公网部署)
**数据格式**: JSON
**下发粒度**: 一次下发一个完整的 SkillDAG

---

## 模块结构

```
ros2_comm/
├── __init__.py          # 模块导出
├── schemas.py           # JSON 通信协议 (Pydantic 模型)
├── skill_dispatch.py    # SkillDAG → JSON 序列化 + 文件落盘
├── http_client.py       # HTTP 客户端 (顺序下发 + 轮询)
└── README.md            # 本文档
```

---

## 通信协议

### 1. TaskDispatch (Brain → 机器人)

Brain 将一个 TaskNode 的完整 SkillDAG 打包为 `TaskDispatch`，
通过 `POST /api/dispatch` 发送给机器人端。

```json
{
  "task_id": "T1",
  "task_type": "DELIVERY",
  "raw_text": "把快递送到3楼",
  "timestamp": "2026-02-12T10:30:00",
  "skills": [
    {
      "step": "S1",
      "skill_id": 1,
      "skill_name": "导航",
      "skill_type": "nav",
      "params": {"target": "3楼"},
      "dependencies": []
    }
  ],
  "execution_order": ["S1", "S2", "S3"],
  "dependencies": [["S1", "S2"], ["S2", "S3"]],
  "template_used": "standard_delivery",
  "confidence": 0.95
}
```

### 2. TaskFeedback (机器人 → Brain)

机器人端通过 `GET /api/status/{task_id}` 返回执行状态，
Brain 端轮询此接口判断当前 SkillDAG 是否执行完毕。

```json
{
  "task_id": "T1",
  "status": "running",
  "current_step": "S2",
  "progress": 0.5,
  "error": null,
  "result": null
}
```

`status` 取值: `"running"` | `"completed"` | `"failed"`

---

## 核心工作流

```
TaskDAG (多个 TaskNode)
  │
  ├─ T1 (SkillDAG) ──→ POST /api/dispatch ──→ 轮询 GET /api/status/T1
  │                                              ↓ completed
  ├─ T2 (SkillDAG) ──→ POST /api/dispatch ──→ 轮询 GET /api/status/T2
  │                                              ↓ completed
  └─ T3 (SkillDAG) ──→ POST /api/dispatch ──→ 轮询 GET /api/status/T3
```

**顺序执行**: 发送 T1 → 等 T1 完成 → 发送 T2 → 等 T2 完成 → ...
**失败处理**: 默认 `stop_on_failure=True`，某个任务失败后跳过后续任务。

---

## 文件说明

### schemas.py

定义 Brain 与 ROS2 控制器之间的 JSON 通信协议:

| 模型 | 方向 | 说明 |
|------|------|------|
| `SkillCommand` | Brain → 机器人 | 单个 Skill 指令 (step, skill_id, params, dependencies) |
| `TaskDispatch` | Brain → 机器人 | 完整任务下发包 (包含所有 Skill + 拓扑排序) |
| `TaskFeedback` | 机器人 → Brain | 执行状态反馈 (status, progress, error) |

### skill_dispatch.py

SkillDAG → JSON 序列化与文件落盘:

| 函数 | 说明 |
|------|------|
| `skill_node_to_command()` | SkillNode → SkillCommand 转换 |
| `build_task_dispatch()` | TaskNode + SkillDAG → TaskDispatch |
| `dump_task_dispatch()` | TaskDispatch → JSON 文件落盘 |
| `dispatch_from_task_dag()` | 批量处理整个 TaskDAG |

### http_client.py

HTTP 客户端，负责顺序下发和轮询:

| 类/方法 | 说明 |
|---------|------|
| `HttpDispatchClient` | 主客户端类 |
| `.execute_task_dag()` | 顺序执行整个 TaskDAG |
| `.send()` | 只发送不等待 (兼容旧接口) |
| `.on_feedback` | 回调函数，每次轮询收到反馈时触发 |
| `SendResult` | 单次下发结果 |
| `ExecutionResult` | 完整执行结果 (下发 + 反馈) |

---

## 使用示例

### 1. JSON 落盘 (不发送)

```python
from brain.interfaces.ros2_comm import build_task_dispatch, dump_task_dispatch

dispatch = build_task_dispatch(task_node, skill_dag)
filepath = dump_task_dispatch(dispatch, "output/ros2_comm")
```

### 2. HTTP 顺序下发

```python
from brain.interfaces.ros2_comm import HttpDispatchClient

client = HttpDispatchClient(
    base_url="http://192.168.1.100:8080",
    poll_interval=2.0,
    poll_timeout=300.0,
)

# 可选: 注册进度回调
client.on_feedback = lambda fb: print(f"{fb.task_id}: {fb.progress:.0%}")

results = client.execute_task_dag(task_dag)

for r in results:
    print(f"{r.task_id}: {r.feedback.status if r.feedback else 'N/A'}")
```

---

## 机器人端 API 要求

机器人端需实现以下两个 HTTP 接口:

| 接口 | 方法 | 说明 |
|------|------|------|
| `/api/dispatch` | POST | 接收 TaskDispatch JSON，开始执行 |
| `/api/status/{task_id}` | GET | 返回 TaskFeedback JSON |

### POST /api/dispatch

- 请求体: `TaskDispatch` JSON
- 成功响应: `200/201/202`
- 响应体: `{"task_id": "T1", "accepted": true}`

### GET /api/status/{task_id}

- 响应体: `TaskFeedback` JSON
- `status` 为 `"completed"` 或 `"failed"` 时，Brain 停止轮询

---

## 配置参数

| 参数 | 默认值 | 说明 |
|------|--------|------|
| `poll_interval` | 2.0s | 轮询间隔 |
| `poll_timeout` | 300.0s | 单个任务最大等待时间 (0=无限) |
| `timeout` | 10.0s | HTTP 请求超时 |
| `output_dir` | None | 同时落盘 JSON 的目录 |
| `stop_on_failure` | True | 失败时停止后续任务 |
