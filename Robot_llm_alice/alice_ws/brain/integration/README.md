# brain/integration — 端到端集成模块

## 系统完整流程

```
用户指令 (自然语言)
    │
    ▼
┌─────────────────────────────────────────────────────┐
│  阶段一: PocketFlow 规划链路                          │
│                                                     │
│  L0  TaskDAGParser ─── LLM 解析指令为 TaskDAG        │
│       ▼                                             │
│  L0  ResourceConflictDetector ─── 资源冲突检测        │
│       ▼                                             │
│  L0.5 WorldContextInjector ─── RAG + 感知融合         │
│       ▼                                             │
│  L1  EntityLinker ─── 实体链接到世界模型               │
│       ▼                                             │
│  L1  IntentRefiner ─── 意图精炼                      │
│       ▼                                             │
│  L1  SkillDAGBuilder ─── 模板匹配生成 SkillDAG        │
│       ▼                                             │
│  L1  SkillParamBinder ─── 占位符 → 实际参数           │
│       ▼                                             │
│  L2  ConflictAnalyzer ─── 冲突分析                   │
│       ├─ clarify → 澄清流程                          │
│       ├─ override → 重规划流程                        │
│       ▼                                             │
│  L2  SafetyValidator ─── 安全验证                    │
│       ├─ clarify → 澄清流程                          │
│       ├─ invalid → 安全流程                          │
│       ▼                                             │
│  产出: TaskDAG (每个 TaskNode 带完整参数的 SkillDAG)   │
└──────────────────────┬──────────────────────────────┘
                       │
          ┌────────────┴────────────┐
          ▼                         ▼
   ┌─── dry-run ───┐     ┌─── 正常模式 ───────────────┐
   │ JSON 落盘到文件  │     │                           │
   │ 流程结束        │     │  阶段二: HTTP 下发          │
   └───────────────┘     │                           │
                         │  TaskDAG 逐个 TaskNode:    │
                         │   T1 SkillDAG              │
                         │    ├─ build_task_dispatch() │
                         │    │  (SkillDAG → JSON)     │
                         │    ├─ POST /api/dispatch    │
                         │    ├─ 轮询 GET /api/status  │
                         │    └─ completed ✓           │
                         │   T2 SkillDAG              │
                         │    ├─ POST /api/dispatch    │
                         │    ├─ 轮询 GET /api/status  │
                         │    └─ completed ✓           │
                         │                           │
                         │  全部完成 → 输出结果         │
                         └───────────────────────────┘
```

---

## 数据变换链路

```
自然语言
  → L0 TaskDAGParser
    → TaskDAG { T1: DELIVERY, T2: SWITCH_CONTROL }
  → L0 ResourceConflictDetector
    → 资源冲突检测 (GRIPPER/NAVIGATION 互斥)
  → L0.5 WorldContextInjector
    → AlignedTaskDAG (实体坐标、属性融合)
  → L1 EntityLinker
    → current_entities { 杯子: {pos, id}, 张三: {pos, id} }
  → L1 IntentRefiner
    → Intent(fetch_object, slots={...})
  → L1 SkillDAGBuilder
    → T1 SkillDAG: S1(Nav)→S2(Localize)→S3(Grasp)→S4(Nav)→S5(Talk)→S6(Localize)→S7(Release)
    → T2 SkillDAG: S1(TurnOffLight)
  → L1 SkillParamBinder
    → 占位符绑定: $item_area=[1.2,3.4], $recipient_workstation=[5.6,7.8], ...
  → L2 ConflictAnalyzer + SafetyValidator
    → 验证通过
  → build_task_dispatch()
    → TaskDispatch JSON { task_id, skills[], execution_order[], ... }
  → POST /api/dispatch
    → 机器人执行
```

---

## 模块文件说明

```
brain/integration/
├── __init__.py              # 模块导出 (lazy import)
├── ros2_comm_port.py        # Ros2CommControllerPort — ControllerPort 的 HTTP 实现
├── fake_robot_server.py     # FakeRobotServer — 模拟机器人 HTTP server
├── run_real.py              # 端到端运行入口 (规划 + 下发)
├── test_integration.py      # 集成测试 (7 个测试用例)
└── README.md                # 本文档
```

### ros2_comm_port.py

桥接 Brain L3 Executor 与 ros2_comm:
- 实现 `ControllerPort` 抽象接口
- 内部持有 `HttpDispatchClient` 和 `TaskDAG` 引用
- `send_action_sequence()` 时下发 SkillDAG 而非低级 ActionSequence

### fake_robot_server.py

模拟机器人端的两个 HTTP API:
- `POST /api/dispatch` — 接收 TaskDispatch JSON, 返回 `{"accepted": true}`
- `GET /api/status/{task_id}` — 模拟执行进度 (3 次轮询后 completed)

可独立运行, 也可在测试中以后台线程启动。

### run_real.py

两阶段执行:
1. 阶段一: 运行 PocketFlow 规划链路 (L0→L0.5→L1→L2), 产出 TaskDAG
2. 阶段二: 通过 HttpDispatchClient 逐个下发 SkillDAG 给机器人

支持 `--dry-run` 仅规划落盘不下发。

### test_integration.py

7 个测试用例:
- `TestFakeRobotServer` — server 本身的 dispatch + poll
- `TestBuildTaskDispatch` — SkillDAG → TaskDispatch 序列化
- `TestHttpDispatchIntegration` — 完整下发流程 + 回调 + JSON 落盘
- `TestRos2CommControllerPort` — ControllerPort 桥接

---

## 使用方式

### 1. 启动模拟机器人 (终端 A)

```bash
python -m brain.integration.fake_robot_server --port 9090
```

### 2. 端到端运行 (终端 B)

```bash
# 连接模拟机器人
python -m brain.integration.run_real \
    -i "把杯子拿给张三，然后关灯" \
    -u http://127.0.0.1:9090

# 连接真实机器人
python -m brain.integration.run_real \
    -i "把杯子拿给张三" \
    -u http://192.168.1.100:8080

# 仅规划, JSON 落盘不下发
python -m brain.integration.run_real \
    -i "把杯子拿给张三" --dry-run
```

### 3. 运行集成测试

```bash
python -m pytest brain/integration/test_integration.py -v
```

---

## 环境变量

| 变量 | 默认值 | 说明 |
|------|--------|------|
| `ROBOT_URL` | `http://127.0.0.1:9090` | 机器人 HTTP 地址 |
| `DASHSCOPE_API_KEY` | — | Qwen LLM API Key (阶段一需要) |
| `OBS_PERSIST_PATH` | `docs/obs-events.jsonl` | 可观测性事件日志路径 |

---

## 机器人端 API 要求

机器人端需实现以下两个 HTTP 接口:

### POST /api/dispatch

接收 TaskDispatch JSON, 开始执行。

请求体:
```json
{
  "task_id": "T1",
  "task_type": "DELIVERY",
  "raw_text": "把杯子拿给张三",
  "skills": [
    {"step": "S1", "skill_id": 1, "skill_type": "nav", "params": {"target": [1.2, 3.4]}, "dependencies": []},
    {"step": "S2", "skill_id": 2, "skill_type": "localize", "params": {"entity": "cup"}, "dependencies": ["S1"]}
  ],
  "execution_order": ["S1", "S2", "S3", "S4", "S5", "S6", "S7"],
  "dependencies": [["S1", "S2"], ["S2", "S3"]],
  "template_used": "standard_delivery",
  "confidence": 0.9
}
```

响应: `200` + `{"task_id": "T1", "accepted": true}`

### GET /api/status/{task_id}

返回执行状态。

响应:
```json
{
  "task_id": "T1",
  "status": "running",
  "current_step": "S3",
  "progress": 0.5,
  "error": null
}
```

`status` 取值: `"running"` | `"completed"` | `"failed"`
