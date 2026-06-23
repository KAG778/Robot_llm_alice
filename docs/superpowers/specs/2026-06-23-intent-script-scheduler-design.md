# 上层调度重构：意图抽取 → 排序 → 映射固定脚本

日期：2026-06-23
范围：仅 `alice_ws/` 上层调度（不动 `kevin_ws/`）

## 1. 背景与目标

现状：`alice_ws` 采用 L0–L4 多层流水线，把指令拆成 TaskDAG → SkillDAG →
绑定参数 → 冲突/安全校验 → 调度执行循环，再把 SkillDAG 通过 HTTP 下发给
`kevin_ws` 逐技能执行。

变化：底层能力已变成「一个脚本直接完成一整类任务」（自动巡检、自动抓物递送…）。
因此上层**不再需要多层动作拆分**。新职责简化为三步：

1. **意图抽取**：把用户指令解析成「有序意图列表」（意图，而非动作）。
2. **意图排序**：按优先级配置表稳定排序。
3. **意图映射固定脚本**：每个意图查映射表 → 调用对应固定脚本。

目前固定脚本两个：
- `auto_patrol` 自动巡检（无参数）
- `auto_fetch_deliver` 自动抓物递送（参数：要抓取的物体名称）

## 2. 关键决策（已确认）

| 决策点 | 选择 |
|---|---|
| 固定脚本执行方式 | 独立占位脚本：先打印/日志模拟，预留真实下发接口（`# TODO: dispatch to kevin_ws`） |
| 与现有入口衔接 | 保留 ClassifyNode 三分类，仅替换 `task` 分支 |
| 排序策略 | 优先级配置表 + 稳定排序（同级保持用户语序） |
| 旧 L0–L4 节点 | 删除废弃节点与规划 flow |
| 未映射意图（全部不可执行） | 语音告知「无法实现」，结束 |
| 混合意图（部分可执行 + 部分不可） | **二次沟通**：语音告知可做/不可做项，请用户确认是否只执行可执行部分；暂存待确认计划，下一轮输入据此决定执行或取消 |

## 3. 架构

```
用户输入
   ↓
ClassifyNode (保留)  ──chitchat / qa──▶ 对话回复 (保留, 不动)
   │ task
   ▼
┌──────────── 新上层调度 brain/scheduler/ ────────────┐
│  IntentExtractor   LLM → 有序意图列表 (IntentPlan)   │
│  IntentRanker      按 script_priority.yaml 稳定排序   │
│  ScriptDispatcher  逐意图查 registry → 调用固定脚本   │
│     ├─ 全部可映射 → 按序执行脚本                       │
│     ├─ 全部不可映射 → 语音「无法实现」→ 结束           │
│     └─ 混合 → 二次沟通（语音确认）→ 暂存待确认计划     │
└───────────────────────────────────────────────────────┘
       │ 执行脚本
       ▼
auto_patrol(ctx)              （占位：打印 + 预留下发钩子）
auto_fetch_deliver(obj, ctx)  （占位：打印 + 预留下发钩子）
```

不再有 TaskDAG / SkillDAG / 参数绑定 / 冲突安全校验 / 调度执行循环。

## 4. 组件设计（新增 `alice_ws/brain/scheduler/`）

### 4.1 `intent_schema.py`
- `ScriptIntentType(str, Enum)`：`PATROL` / `FETCH_DELIVER` / `UNSUPPORTED`
- `ScriptIntent(BaseModel)`：`seq:int`, `type:ScriptIntentType`, `args:Dict[str,Any]`,
  `raw:str`（原文片段，用于二次沟通话术）
  - `FETCH_DELIVER` 要求 `args = {"object": "<物体名>"}`
- `IntentPlan(BaseModel)`：`raw_input:str`, `intents:List[ScriptIntent]`

### 4.2 `intent_extractor.py`
- `extract_intents(instruction:str, llm) -> IntentPlan`
- LLM 提示：把指令拆成**意图序列**（不是动作序列），每个意图归为
  `PATROL` / `FETCH_DELIVER` / `UNSUPPORTED` 之一；`FETCH_DELIVER` 必须给出 `object`；
  无法归入前两类的动作（导航、开关门、放置等）一律标 `UNSUPPORTED` 并保留 `raw`。
- Fallback（无 LLM 时）：关键词匹配——「巡检/巡逻/查岗」→ PATROL；
  「拿/取/递/抓/送来/拿来」+ 宾语 → FETCH_DELIVER；其余 → UNSUPPORTED。

### 4.3 `intent_ranker.py`
- `rank(plan:IntentPlan, priority:dict) -> IntentPlan`
- 读 `config/intents/script_priority.yaml`（数值越小越先；默认 patrol=10、
  fetch_deliver=10、unsupported=99）。**稳定排序**：同优先级保持原 `seq` 顺序。

### 4.4 `scripts/`（固定脚本，占位实现）
- `result.py`：`ScriptResult(BaseModel)`：`ok:bool`, `name:str`, `detail:str`
- `auto_patrol.py`：`auto_patrol(ctx) -> ScriptResult`
  - 打印「🚓 [脚本] 自动巡检 启动…」；`# TODO: 通过 ros2_comm 下发给 kevin_ws`
- `auto_fetch_deliver.py`：`auto_fetch_deliver(object_name:str, ctx) -> ScriptResult`
  - 打印「🦾 [脚本] 自动抓取『{object_name}』并递送回来…」；同样预留下发钩子
  - `object_name` 为空 → `ok=False`（缺参数）
- `registry.py`：
  - `SCRIPT_REGISTRY = {PATROL: ScriptSpec(fn=auto_patrol, required_args=[]),
    FETCH_DELIVER: ScriptSpec(fn=auto_fetch_deliver, required_args=["object"])}`
  - `ScriptSpec` 描述脚本可调用对象与所需参数，便于扩展新脚本。

### 4.5 `dispatcher.py`（编排入口）
- `run_task_pipeline(shared) -> PipelineResult`
  1. 取指令与 llm → `extract_intents` → `rank`
  2. 按 `UNSUPPORTED` 拆分 supported / unsupported
  3. 分支：
     - 全 supported → 依次执行脚本，收集 `ScriptResult`
     - 全 unsupported → `speak("抱歉，这些动作我暂时无法完成：…")` → 结束
     - 混合 → `speak("我可以为你做：…；但这些暂时做不了：…。需要我先完成可执行的部分吗？")`
       → 把 supported 子计划暂存到会话状态（`shared`/`conv_buffer`）→ 返回
       `status="awaiting_confirmation"`
  4. 待确认续接：下一轮输入若存在暂存计划，轻量判断确认/取消
     （肯定词执行暂存 supported 计划；否定词清除并回应取消）。
- `PipelineResult(BaseModel)`：`status`, `executed:List[ScriptResult]`,
  `unsupported:List[ScriptIntent]`, `message:str`
- 语音输出复用 `run_real.py` 既有的 `_send_to_talk_server`（通过注入的 `speak`
  回调传入，保持 dispatcher 对 IO 解耦、可单测）。

### 4.6 配置
- 新增 `config/intents/script_priority.yaml`
- 改写 `config/intents/intent_mapping.yaml`：旧的 predicate→intent / RAG 路由不再使用，
  保留为历史或精简为新两类（实现阶段决定，倾向精简）。

## 5. 集成点 `brain/integration/run_real.py`
- task 分支（约 837–end 的「Step 2 PocketFlow 规划 + HTTP 下发」整段）替换为
  `from brain.scheduler.dispatcher import run_task_pipeline` 并调用
  `run_task_pipeline(shared)`，把 `_send_to_talk_server` 作为 `speak` 注入。
- chitchat/qa 分支、classify、conv_buffer、`_send_to_talk_server` 全部保留。

## 6. 删除范围
- 目录：`brain/nodes/l0/`、`l1/`、`l2/`、`l3/`、`l4/`
- 文件：`brain/flows/main_flow.py`、`safety_flow.py`、`replan_flow.py`、
  `clarification_flow.py`
- `brain/app/run_sim.py`：当前依赖 `create_main_flow` 与 L0–L3 可视化，改为驱动新
  pipeline 的最小演示，或移除其图可视化逻辑。
- **保留**：`nodes/conv/`、`schemas/`、`llm/`、`knowledge/`、`interfaces/`、
  `mcp/`、`observability/`、`config/`、`mcp_servers/`。
- 删除后全局 grep 确认无悬挂 import（`monitor_flow`、`integration/*`、tests 等）。

## 7. 测试
- `intent_extractor`：fallback 路径单测（巡检 / 抓物带宾语 / 不支持动作 / 混合）。
- `intent_ranker`：同级稳定性、跨级排序。
- `dispatcher`：全可执行 / 全不可执行 / 混合三分支；用假的 `speak` 与假脚本断言调用。
- 冒烟：`run_real.py --dry-run`（或等价）跑「去巡检」「帮我把水杯拿过来」「先巡检再开灯」。

## 8. 非目标 (YAGNI)
- 不实现真实机器人下发（占位 + 预留钩子）。
- 不做多脚本并行、复杂依赖编排。
- 不引入新的对话状态机框架；二次沟通复用现有 conv_buffer 会话状态。
