# HHS Brain - 具身人形机器人任务规划系统

## 📋 项目概述

HHS Brain 是一个面向具身人形机器人的**双层任务规划与执行系统**，采用分层自治架构实现从高层任务理解到底层技能执行的完整链路。

---

## 🏗️ 系统架构

### 双层架构

```
┌─────────────────────────────────────────────────────────┐
│                  alice_ws (大脑层)                       │
│  任务分类 → L0 解析 → L1 语义 → L2 校验 → L3 调度       │
│                      ↓ HTTP 三端口                       │
└─────────────────────────────────────────────────────────┘
                       ↓
┌─────────────────────────────────────────────────────────┐
│                  kevin_ws (执行层)                       │
│  Skill Manager → Skill Servers → VLM → TTS/ASR         │
└─────────────────────────────────────────────────────────┘
```

---

## 🆕 新版本改进

### 1. 新增任务分类节点 (ClassifyNode)

**功能**: 动态判断用户输入类型，智能路由到不同处理流程

- **chitchat**: 闲聊对话 → ChitchatNode
- **qa**: 知识问答 → QANode (触发 MCP 工具调用)
- **task**: 可执行任务 → 任务规划流程

**实现**: 使用 LLM Function Calling 进行三分类，支持中英文混合输入

**位置**: `alice_ws/brain/nodes/conv/classify_node.py`

### 2. 新增 MCP 工具集成

**功能**: 扩展 LLM 能力，支持实时信息检索

- **WebSearch**: Bing 网页搜索 (无需 API Key，HTML 抓取)
- **WebFetch**: 网页内容抓取
- **RAG**: 知识库检索

**实现**: QANode 使用 ReAct 循环调用 MCP 工具，最多 5 轮工具调用

**位置**: 
- `alice_ws/mcp_servers/search_server.py`
- `alice_ws/mcp_servers/web_fetch_server.py`
- `alice_ws/mcp_servers/rag_server.py`
- `alice_ws/brain/nodes/conv/qa_node.py`

### 3. 执行层 TalkSkill 集成

**功能**: WebSocket TTS 服务，支持语音播报

- WebSocket 服务 (端口 9090)
- 火山引擎 BigTTS HTTP API
- PCM 音频流发布到 `/tts/audio_stream`
- 支持唤醒打断

**位置**: `kevin_ws/src/skill_servers/skill_servers/talk_server.py`

---

## 📊 数据链路流向

### 新增：任务分类路由

```
用户输入 (语音/文本)
    ↓
[alice_ws] ClassifyNode: 意图分类
    ↓
    ├─ chitchat → 闲聊对话
    ├─ qa       → QANode + MCP 工具调用
    │              ├─ WebSearch: 搜索实时信息
    │              ├─ WebFetch: 抓取网页内容
    │              └─ RAG: 检索知识库
    │              ↓
    │           综合答案 → TalkServer 播报
    │
    └─ task     → 任务规划流程 (L0→L1→L2→L3)
```

### 原有：任务执行流程

```
[alice_ws] L0 解析 → L1 语义精炼 → L2 冲突/安全校验 → L3 技能调度
    ↓
[HTTP 端口 2] Brain → Kevin: 下发 SkillDAG
    ↓
[kevin_ws] Skill Manager → Skill Servers 执行
    ↓
[HTTP 端口 3] Kevin → Brain: 执行反馈
```

### 原有：分层错误处理

```
技能执行失败
    ↓
[kevin_ws] Skill Manager: Skill 级重试
    ↓
失败 → [alice_ws] 根据 severity 分层处理:
    ├─ minor    → L3 重规划当前 Skill
    ├─ major    → L4 重规划当前 Task
    └─ critical → L0 废弃整个 TaskDAG
```

---

## 🚀 后续改进计划

### 1. 任务分类节点优化
- **改进**: 使用小模型 (DistilBERT/TinyBERT) 进行快速分类
 

### 2. TalkSkill 性能优化
- TTS 合成延迟优化
- WebSocket 传输优化
- 音频流分块优化


---

## 📁 核心目录结构

```
hhs_brain_gitlab/
├── alice_ws/
│   ├── brain/nodes/conv/          # 新增：对话节点
│   │   ├── classify_node.py      # 任务分类
│   │   ├── chitchat_node.py      # 闲聊
│   │   └── qa_node.py            # 知识问答
│   ├── mcp_servers/               # 新增：MCP 工具
│   │   ├── search_server.py
│   │   ├── web_fetch_server.py
│   │   └── rag_server.py
│   └── brain/nodes/l0-l4/         # 原有：任务规划
│
└── kevin_ws/src/
    ├── skill_manager/             # 原有：技能管理
    └── skill_servers/
        └── talk_server.py         # 新增：TalkSkill
```

---

## 朱丽叶语音升级

### 人设管理

单一真相源为 `alice_ws/brain/conversation/persona.py`。修改人设时仅需编辑该文件，确保单句不超过20字、语气温柔可靠。

### 知识库

**本地知识库**: `alice_ws/brain/knowledge/juliet_kb.yaml` — 修改口径、增加条目只需编辑此文件。

**向量检索**: `alice_ws/brain/knowledge/juliet_vector_kb.py` — 使用本地向量模型 bge-small-zh-v1.5 进行语义相似性检索。当模型缺失时自动降级为关键词匹配。

### 问答接入

MCP 工具 `mcp_servers/rag_server.py` 中的 `knowledge_query` 接口：

1. 先查询本地知识库（YAML 或向量检索）
2. 命中则返回本地答案
3. 未命中时调用 Qwen 模型进行开放式回答

### 场景切换

通过环境变量 `JULIET_SCENARIO` 控制运行场景：

- `home`（默认）：居家场景
- `waic`：世界人工智能大会展会场景，启用展会话术，并放行 waic 标签知识条目

使用示例：

```bash
export JULIET_SCENARIO=waic
```

### 并发与任务处理

Brain HTTP 服务采用 `ThreadingHTTPServer` 实现并发：

- **即时对话**（chitchat/qa）：在请求线程内立即应答，用户感知<100ms 延迟
- **后台任务**（task）：提交后立即返回 HTTP 202，由后台单 worker 串行执行
- **并发特性**：任务执行期间，语音问答仍然即时响应，且不会被对话请求打断

### 部署配置

仅启动链路 B（`asr_bridge_node` + `talk_server`），**不启动**火山引擎 `chat_node`。
