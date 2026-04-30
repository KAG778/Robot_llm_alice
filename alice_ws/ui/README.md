# Workflow Viz (React)

连接 `alice_ws` 的本地观测服务（SSE），把 workflow 图和事件流可视化。

## 前置

- Node.js 18+（建议 20+）
- `brain/app/run_sim.py` 里开启 `OBS_HTTP_ENABLE=1`

## 运行

在仓库根目录：

```bash
# 1) 启动后端模拟 + SSE
OBS_HTTP_ENABLE=1 OBS_BLOCK=1 python -m brain.app.run_sim

# 2) 启动前端
cd ui
npm i
npm run dev
```

默认 SSE 地址：`http://127.0.0.1:8000/events/stream`

前端默认会连接同源的 `/events/stream`（由 Vite 代理到后端 `http://127.0.0.1:8000`）。如需改后端地址可设置：

```bash
OBS_TARGET=http://127.0.0.1:8010 npm run dev
```

## 如果后端无法监听端口

某些环境下 Python 进程可能无法 bind 端口（会提示 `PermissionError: Operation not permitted`）。此时：

- 后端仍会把事件持久化到 `docs/obs-events.jsonl`，并写入 `docs/workflow_snapshot.json`
- 前端在右侧面板把“模式”切到“文件轮询（Vite 5173）”，它会通过 Vite 中间件读取 `docs/` 下的文件来展示 workflow
