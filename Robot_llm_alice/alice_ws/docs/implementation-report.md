Doc-ID: IMPL-2026-01-22-001
Doc-Type: implementation
Owner: hhs
Date: 2026-01-22
Version: v1.0
Status: draft
Source: 现有系统还没有 WebSocket/SSE/日志管道，需要完善；并用 React 做 workflow 可视化 UI
Activated-Skills: code-agent-core

## Summary
- 增加一个线程安全的 `InMemoryEventLog`，把系统运行态/审计事件变成可消费的事件流（支持 JSONL 持久化）。
- 增加一个轻量 HTTP 服务（轮询 `/events` + SSE `/events/stream`），用于前端实时订阅。
- 将现有 `audit_log` 写入点统一改为 `emit_audit_event`，做到“写审计日志 = 同步发事件”。
- 在 `run_sim` 中注入 `event_log`、可选启动观测服务，并发送一份 workflow snapshot 作为 UI 初始拓扑。
- 新增 `ui/`（Vite + React + ReactFlow）骨架，能连 SSE 显示 workflow 图与最近事件。

## Assumptions
- 你接受 MVP 阶段先用 SSE/轮询作为实时通道（后续可再升级到 WebSocket、消息队列或 OpenTelemetry）。
- 当前 workflow 结构可先用“静态图快照”表达（后续再做动态拓扑/自组织调参事件）。

## Open Questions
- 你的“输入模块自组织”和“执行工作流自组织”的内部状态字段清单是什么（例如：聚类结果、路由权重、策略打分、阈值、约束、回滚点）？
- 需要把事件流对外暴露为：单机内存服务（当前实现）、还是独立进程/消息队列（Kafka/Redis/NATS）？

## Next Steps
- 补齐事件模型：定义 `workflow_adjustment`、`node_state`、`metric` 的字段约定，并在关键节点发射这些事件（不仅是 `audit`）。
- 把 workflow snapshot 从“静态”升级为“从 Flow/Node 自动生成”（避免手写节点/边）。
- UI 增加：时间轴回放、按 `session_id/task_id` 过滤、调整事件的前后对比高亮。
- 增加更稳定的运行模式：`OBS_BLOCK=1` 保持后端常驻；无法 bind 端口时使用 `docs/obs-events.jsonl` + Vite 文件轮询。

## Plan Summary
以最小侵入方式补齐“事件管道 + SSE”，并提供 React 可视化骨架用于实时订阅与渲染。

## Changes (by file/module)
- `brain/observability/event_log.py`：新增事件日志（seq、查询、wait、可选 JSONL 持久化）。
- `brain/observability/http_server.py`：新增 HTTP + SSE 服务：`/health`、`/events`、`/events/stream`（含 CORS）。
- `brain/observability/emit.py`：新增 `emit_audit_event`（桥接 audit_log → event_log）与 `emit_workflow_snapshot`。
- `brain/schemas/state.py`：扩展 `EventType`（新增 WORKFLOW/NODE/METRIC 相关类型，兼容原有值）。
- `brain/app/run_sim.py`：注入 `event_log`；`OBS_HTTP_ENABLE=1` 时启动观测服务；发送 input 事件与 workflow snapshot。
- `brain/flows/clarification_flow.py`、`brain/flows/safety_flow.py`、`brain/nodes/l1/intent_refiner.py`、`brain/nodes/l3/*`：改为统一调用 `emit_audit_event`。
- `ui/*`：新增前端骨架（Vite + React + ReactFlow），通过 `EventSource` 订阅 SSE，渲染 workflow 图与事件列表。

## Tests Run
- `pytest -q tests`

## Risks and Rollback Notes
- 风险：当前 workflow snapshot 为手写静态图；若你改动 Flow 结构，需同步更新或改为自动生成。
- 风险：SSE 服务为单机内存实现，不适合多进程/多实例部署（需外置消息总线/共享存储）。
- 回滚：删除 `brain/observability/` 引入与各节点的 `emit_audit_event` 调用即可恢复到仅写 `audit_log`。
