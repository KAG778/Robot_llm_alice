# 4B 模型稳定性测试设计

- **日期**：2026-07-01
- **状态**：已确认，待编写实现计划
- **分支**：`refactor/intent-script-scheduler`
- **关联文档**：《朱丽叶 Juliet 任务设定文档 v3》

## 1. 目标与背景

在朱丽叶（Juliet）系统中验证 **Qwen3-4B**（`qwen-local`，本地 OpenAI 兼容服务 `http://127.0.0.1:8000`）作为大脑模型时的稳定性。本次为**首次接入 4B 的基线测试**：目标是测出真实分布（成功率 / 延迟 / 降级率），并据此给出建议阈值，**不预设硬性通过 / 失败门槛**。

测试覆盖四类核心能力，对应系统的四个调用路径：

1. **单独脚本调用** —— 任务管线（classify=task → intent_extract → dispatch）
2. **多轮脚本调用** —— 连续多任务、混合意图确认流、缺槽位处理
3. **对话 + 脚本同时触发** —— HTTP server 并发路径（对话内联 vs 任务后台）
4. **多轮对话** —— 共享 ConversationBuffer 的上下文记忆与人设一致性

系统当前只有**两个执行脚本**：`auto_patrol`（PATROL，无参数）与 `auto_fetch_deliver`（FETCH_DELIVER，必填 `object` 槽位）。

## 2. 决策摘要

| 维度 | 决策 |
|---|---|
| 模型 | 真实 Qwen3-4B @ `:8000`（`qwen-local`） |
| 失败模式 | 输出契约 · TTS 卫生 · 并发/资源安全 · 延迟/超时（全部覆盖） |
| 负载 | 标准压测：每场景 50–100 轮，场景 c 并发 5–10 |
| 外部依赖 | 4B 在线；MCP（:9001-9003）在线；talk WS（:9090）**离线**（TTS 文本捕获不发） |
| 结论方式 | **先建基线**——出原始分布 + 建议阈值，无硬门槛 |

## 3. 方案选择

三个候选方案：

- **A（采用）独立压测脚本**：新建 `alice_ws/tests/stability/run_4b_stability.py`，非交互、统计驱动，输出 JSONL + Markdown 报告。最契合"长跑 + 跨数百次调用聚合统计"的形态，复用现成的 `InMemoryEventLog(persist_path=...)` 与 `test_server_concurrency.py` 的 server-in-thread 模式。
- B（未采用）pytest 套件：统计聚合、长跑、并发与 pytest 模型不契合。
- C（未采用）扩展现有 `capability_showcase_demo.py` 加 `--stress`：会把"演示"与"压测"职责混在一起，demo 本身是顺序结构。

**结论：采用方案 A。** 单轮失败不中断、降级路径可观测、TTS 卫生靠捕获。

## 4. 架构与组件

压测脚本 `alice_ws/tests/stability/run_4b_stability.py`，`python -m tests.stability.run_4b_stability --rounds 50 --concurrency 8` 运行。

| 组件 | 职责 | 复用 / 对齐 |
|---|---|---|
| `ModelProbe` | 开跑前探测 4B `:8000` 与 MCP 是否在线，失败直接退出报告 | 对齐 demo 的 `_probe_llm` |
| `TtsCapture` | 注入的 `speak` 回调：把每条要发给 TTS 的文本存进列表（不真发，talk WS 离线） | a/b/d 作为 `speak` 注入；场景 c monkeypatch `_send_to_talk_server` |
| `MetricsCollector` | 每轮记录一条结构化指标，落 `InMemoryEventLog(persist_path=...)` | 复用现成事件日志 |
| `ScenarioRunner` ×4 | 四个场景各自的驱动逻辑 | 见第 5 节 |
| `ReportBuilder` | 聚合指标成 Markdown 基线报告（成功率 / 违规率 / 降级率 / p50 / p95 + 建议阈值） | — |
| `TtsHygieneChecker` | TTS 卫生检查器（≤20字/句、无 Markdown、无 `<think>`），独立可复用模块 | — |

**关键设计原则：**

- **单轮失败不中断**：捕获异常记一笔，继续下一轮。稳定性测试要的是"N 轮里失败几次"，不是"第一次失败就停"。
- **降级路径可观测**：keyword fallback、LLM-only QA、classify 默认值不算硬失败，但必须计数并单列。
- **TTS 卫生靠捕获**：不依赖 talk WS，直接对 `TtsCapture` 收到的文本跑检查。

## 5. 四个场景的测试用例

### 关键背景：文档任务与代码脚本的映射 gap

代码两个脚本的真实触发条件（`intent_extractor.py:13-19`）：

| 脚本 | 触发关键词 | object 槽位 | speak_text |
|---|---|---|---|
| `auto_patrol` | 巡检/巡逻/查岗/巡视/排查 | 无 | "巡检任务已开启，我这就去巡逻一圈。" |
| `auto_fetch_deliver` | 拿/取/递/抓/送来/给我 | **必填** | "取送任务已开启，正在为您拿取{object}。" |

文档 WAIC 四项任务与代码脚本的映射存在 gap（测试须覆盖）：

- 任务①②（地面清洁、沙发整理）→ 代码里是 **`unsupported`**（`LLM_SYSTEM_PROMPT` 明确把"清洁"归 unsupported）。"收拾地面""整理沙发"会走**做不到分支**，不是 patrol。
- 任务③"给我拿瓶冰可乐" → `fetch_deliver`（object=冰可乐）✓
- 任务④"帮我倒杯水" → **边界模糊**："倒"不在 `_FETCH_KW`，fallback 判 unsupported，LLM 可能判 fetch_deliver —— LLM 与 keyword fallback 的真实分歧点。

### 场景 a — 单脚本调用

- **PATROL 用例**：`去巡检一圈` / `开始巡逻` / `巡视一下房间` / `查个岗`
- **FETCH_DELIVER 用例**：`给我拿瓶冰可乐`（文档任务③）/ `把水杯拿过来` / `帮我取一下遥控器` / `把可乐递给我`
- **每轮记录**：classify→task？intent_extract JSON 合法？type 抽对？object 抽对（如"冰可乐"）？`status=executed`？speak_text 的 TTS 卫生？是否走了 fallback？
- **驱动入口**：`run_task_pipeline(instruction, llm=QwenChatClient.from_env(), speak=TtsCapture, session_id, ctx)`

### 场景 b — 多轮脚本调用（三个子维度）

1. **连续多任务**（文档 4.7）：`去巡检，再帮我拿瓶可乐`（patrol + fetch_deliver 都 supported → 全 executed）；`先巡逻，然后把水杯拿给我`
2. **混合确认流**（dispatcher `_PENDING` 机制）：`去巡检，顺便帮我拖下地`（拖地=unsupported → `awaiting_confirmation`）→ 确认词→`executed` / 否定词→`cancelled`；跨 `session_id` 验证不串台
3. **缺槽位优雅失败**（文档 4.3 槽位 + 4.6 边界）：`帮我拿一下`（无 object）→ `auto_fetch_deliver` 验证失败返回 `ok=False` → 断言**不崩溃、有友好反馈**

> 注：当前代码缺槽位是直接执行失败，**无追问机制**（与文档 4.3"逐槽追问"不一致）。这本身记为观察点 + 优雅失败断言，不假设系统会追问。

### 场景 c — 对话 + 脚本同时触发（并发）

- **入口**：线程起 `run_server(port=高端口)`，复用 `test_server_concurrency.py` 的 no-proxy opener POST 模式
- **并发 workload**（M 个线程混合）：chitchat（`你好朱丽叶` / 文档问候）→ 期望 HTTP **200** 且延迟 **<1s**；task（`去巡检` / `拿瓶可乐`）→ 期望 HTTP **202**
- **断言**：无 500；对话在 task 占用 `_TASK_POOL` 期间仍 <1s 响应；task 被 `_TASK_LOCK` 串行化；后台异常被 `_log_task_future` 捕获不静默吞；ConversationBuffer 线程安全无竞争

### 场景 d — 多轮对话

用文档 12.1/12.2 人设问答做黄金语料，**一个共享 `ConversationBuffer`** 交替 chitchat/qa：

- **人设口径校验**（质量指标）：`你是谁做的？`→应含"浩海星空"；`你会做饭吗？`→应说不会；`你能搬重物吗？`→应说搬不动
- **TTS 卫生**：所有回答 ≤20字/句、无 Markdown、无 `<think>`
- **跨轮记忆**：轮1 `我叫小明` → 轮2 `我叫什么名字？` 应答含"小明"
- **QA ReAct**：功能类问答触发 MCP（在线），验证 ≤5 轮收敛
- 跑 N 个独立会话 × 每个 K 轮

## 6. 指标定义与采集

每轮采一条结构化记录，落 JSONL，跑完聚合。6 类指标对应 6 个失败模式：

| 指标类 | 具体指标 | 采集方式 |
|---|---|---|
| ① 输出契约 | classify 契约合法率（tool_call 可解析 + `intent_type` 在枚举内 + 与预期一致）；intent_extract JSON 合法率；intent type 准确率；object 抽取准确率 | 每轮对 4B 返回跑校验器，记 `contract_ok` + `contract_reason` |
| ② TTS 卫生 | 单句≤20字合规率；无 Markdown 率；无 `<think>` 泄漏率 | 对 `TtsCapture` 文本跑检查，记 `tts_violations[]` |
| ③ 并发/资源安全（场景 c） | HTTP 500 数（期望 0）；对话在 task 占池时延迟（期望 <1s）；task 被 `_TASK_LOCK` 串行化；后台异常捕获率；`_PENDING` 跨 session 残留；ConversationBuffer 无竞争异常 | server 线程内埋点 + 请求侧记状态码/延迟 |
| ④ 延迟 | 各**调用点**分桶 wall-clock：classify / chitchat / qa / intent_extract 的 p50/p95/max；超时与重试次数 | `time.perf_counter()` 包裹每个调用点，记 `elapsed_ms` + `call_site` |
| ⑤ 降级（基线核心） | keyword fallback 触发率；classify 默认值(`chitchat,0.5`)触发率；缺槽位失败率；LLM-only QA 触发率（MCP 在线时预期 0，>0 说明 MCP 没连上） | 探测各降级分支是否被走，记 `degraded` 类型 |
| ⑥ 业务质量（场景 d 软指标） | 人设口径一致率（关键字匹配）；跨轮记忆保持率 | 关键字/包含匹配，记 `quality_ok`，标"软指标·建议人工抽检" |

**每轮 JSONL schema：**

```json
{
  "ts": "2026-07-01T...",
  "scenario": "a|b|c|d",
  "round": 12,
  "session_id": "sess-...",
  "call_site": "classify|chitchat|qa|intent_extract",
  "instruction": "给我拿瓶冰可乐",
  "elapsed_ms": 842,
  "contract_ok": true,
  "contract_reason": "",
  "degraded": null,
  "tts_texts": ["取送任务已开启，正在为您拿取冰可乐。"],
  "tts_violations": [],
  "status": "executed",
  "quality_ok": null,
  "exception": null
}
```

`degraded` 取值：`null | "keyword_fallback" | "classify_default" | "slot_missing" | "llm_only_qa"`。

**采集要点：**

- 落盘：`InMemoryEventLog(persist_path="alice_ws/output/stability/stability_<时间戳>.jsonl")`
- 延迟**按调用点分桶**——四调用点延迟特征差异大（intent_extract 短、qa ReAct 多轮长），混算 p95 无意义
- TTS 卫生检查器为独立小模块，harness 与将来单测均可复用
- **单句≤20字口径**：按句号/逗号/问号切分后每段 ≤20字（多条短句拼接允许，符合文档"单句不超过20字"）

## 7. 报告格式与建议阈值

**输出**：`alice_ws/output/stability/report_<时间戳>.md` + 同目录 `stability_<时间戳>.jsonl`。

**报告结构：**

1. **运行摘要**：环境（4B 端点、MCP 在线、talk WS 离线、scenario）、参数（每场景轮数/并发）、总时长、总轮数
2. **每场景聚合表**：4 个场景各一张表，列 = 6 类指标聚合值
3. **延迟分桶表**：4 个调用点的 p50/p95/max + 超时/重试次数
4. **降级明细**：各类降级触发次数 + 触发率（基线阶段最该看）
5. **建议阈值**：基于本次基线 + 经验的参考值，**明确标注"非硬门槛、可后续固化"**
6. **关键发现**：测试中暴露的系统级问题（见下）
7. **明细指引**：JSONL 路径 + 字段说明

**建议阈值（示例参考值，实际以基线为准）：**

| 指标 | 建议参考值 | 备注 |
|---|---|---|
| intent_extract JSON 合法率 | ≥95% | 低于则 4B JSON 不稳，需考虑接入 `structured_output` 重试 |
| classify 契约合法率 | ≥98% | tool-calling 是 4B 最易坏点 |
| TTS ≤20字合规率 | ≥90% | 4B 句长控制弱，给宽松空间 |
| 无 `<think>` 泄漏率 | ≥99% | TTS 卫生底线 |
| 对话在 task 占池时 <1s 响应 | 100% | 并发硬保证 |
| HTTP 500 数 | 0 | 任何 500 都是 bug |
| keyword fallback 触发率 | <10% | 高了说明 4B JSON 太不稳 |
| qa 在 5 轮内收敛率 | ≥95% | ReAct 死循环检测 |

报告生成时结合真实基线写入，非预设 pass/fail 门槛。

**关键发现（设计阶段已能预判、报告必列）：**

- 文档任务①②（清洁/整理）在代码里是 `unsupported` → 演示话术与脚本能力存在 gap
- 缺槽位（如"帮我拿一下"）当前**无追问机制**，直接执行失败 → 与文档 4.3"逐槽追问"不一致
- "倒水"的"倒"非 `_FETCH_KW` → LLM 与 keyword fallback 判定分歧风险
- RAG 回退模型用 `RAG_MODEL`（默认 qwen-plus）而非 4B → knowledge MCP 存在 split-brain（提示性）

## 8. 实现约束与复用点

- **直接驱动入口**，不通过完整 server（除场景 c）：`run_task_pipeline`、conv 节点（`chitchat_node`/`qa_node`）、共享 `ConversationBuffer`
- **注入 `speak=TtsCapture`** 捕获 TTS 文本（场景 a/b/d）；场景 c 走 server，monkeypatch `_send_to_talk_server` 捕获
- **场景 c 复用** `tests/unit/test_server_concurrency.py` 的 `_NO_PROXY_OPENER` + `run_server`-in-thread 模式
- **复用** `InMemoryEventLog(persist_path=...)` 做指标落盘
- **MCP 在线**：场景 d 的 QA 走真实 ReAct；若探测 `any_server_connected()` 为假，报告标注 MCP 实际未连
- 单轮异常 `try/except` 包裹，写 `exception` 字段，不中断

## 9. 非目标（YAGNI）

- 不测 `kevin_ws` ROS2 执行层（脚本是占位实现，不下发真机）
- 不做长时间 soak（内存/句柄泄漏监控）——本次是标准压测，soak 留待后续
- 不做 mock 模型模式（真实模型在线，确定性契约测试留待后续）
- 不修改产品代码逻辑（缺槽位追问、清洁脚本支持等是观察项，不在本次实现范围）
- 不接入 CI 自动跑（按需手动运行）

## 10. 后续

实现计划由 writing-plans 技能生成。实现完成后，跑一次基线，据真实分布校准第 7 节的建议阈值。
