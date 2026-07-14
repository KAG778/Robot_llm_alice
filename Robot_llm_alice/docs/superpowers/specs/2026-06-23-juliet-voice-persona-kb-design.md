# 朱丽叶(Juliet)语音交互升级 · 设计文档

- 日期：2026-06-23
- 适用产品：浩海星空 通用智能体平台 · 朱丽叶（Juliet）
- 参考材料：`hhs_brain/朱丽叶Juliet任务设定文档.docx`（v3 含 WAIC 2026 展会演示设定）

## 1. 目标

在**已有语音交互链路**基础上完成三项升级：

1. **统一人物设定**：把散落在 3 处、且口径互相冲突的人设，收拢为单一真相源，全部对齐设定文档（温柔可靠的女性家庭助手、单句 ≤ 20 字）。
2. **载入 Juliet 背景知识库**，用于口径一致的简单问答。
3. **让语音"审查"通道成为真正独立、常开、不被任务执行阻塞的线程**：任务在后台执行时，语音问答仍能即时应答，且**不终止当前正在执行的任务**。

## 2. 现状（已核实）

### 2.1 人设散落且冲突

| 位置 | 文件 | 现状 |
|---|---|---|
| Brain 闲聊 | `alice_ws/brain/conversation/system_prompt.py` | "Juliet…回答 ≤ 40 字" |
| Brain 问答 | `alice_ws/brain/nodes/conv/qa_node.py` | 英文 "helpful assistant for Juliet" |
| 火山实时对话 | `kevin_ws/src/hhs_chat/hhs_chat/huoshan_chat/config.py` | "朱丽叶…活泼灵动女声，26 岁" |

火山那套人设（活泼开朗）与设定文档（温柔可靠、≤ 20 字）冲突。

### 2.2 两条并行语音链路

- **链路 A（火山实时对话）**：`chat_node` → `DialogSession`，ASR+LLM+TTS 全部由火山云端端到端完成；Brain 接触不到、用不上知识库与任务规划。
- **链路 B（Brain 路由）**：`asr_bridge_node`（BigASR）→ POST 给 Brain → `ClassifyNode` 分流 `ChitchatNode`/`QANode`/任务 → `talk_server` 播 TTS。**唯一能接知识库、分意图、触发任务的链路。**

**本次升级只走链路 B；链路 A 在部署时停用（不启动 `chat_node`）。**

### 2.3 知识库

- `rag_library.py` 的 semantic/ontology/sop/safety 是**任务规划**用的，非问答。
- `mcp_servers/rag_server.py` 的 `knowledge_query` 仅盲转发给 Qwen DashScope，**未载入任何朱丽叶事实**，导致"你是谁家做的""你能搬重物吗"等问题被模型瞎编，口径不可控。

### 2.4 并发：语音问答被任务执行阻塞（核心缺陷）

- 输入/输出层（`asr_bridge_node`、`talk_server`、`chat_node`）已是常驻独立 daemon 线程、非阻塞，唤醒打断（`talk_server._on_wakeup_interrupt` 杀当前 TTS）已具备。**这层满足要求。**
- **决策层不满足**：`run_real.py:1018` 用单线程 `HTTPServer`；`do_POST` 内 `run_pipeline(cfg)`（`run_real.py:975`）同步阻塞直到整条管线完成。任务执行期间（几十到几百秒），新的语音指令连接收都接收不了，在 socket 队列里干等到任务结束。`_CONV_BUFFER`、`dispatcher._PENDING` 全局状态无锁，仅靠单线程串行才未出竞态。

## 3. 设计决策（已与用户确认）

1. **产品定位**：统一人设 + 知识库按场景加载 + 配置开关切换展会模式（`home` / `waic`）。
2. **语音链路**：只走链路 B；停用链路 A。
3. **知识库策略**：混合。高频人设/能力问答进系统提示词（口径固定）；长尾事实进**向量 RAG**。
4. **并发**：`ThreadingHTTPServer` + 对话意图请求线程内立即应答 + 任务意图后台单 worker 执行 + 共享状态加锁。
5. **embedding 后端**：本地 `bge-small-zh-v1.5`（`sentence-transformers`），离线、CPU 友好、KB 启动时一次性编码缓存。

## 4. 详细设计

### 4.1 组件 A：统一人设（单一真相源）

新建 `alice_ws/brain/conversation/persona.py`，把人设拆为**可组合文本块**，全部对齐设定文档第一部分：

- `IDENTITY` — 角色身份（§1）：朱丽叶，浩海星空打造的温柔可靠女性家庭助手。
- `STYLE` — 语气硬约束（§3）：**单句 ≤ 20 字**；纯文本、绝不输出 Markdown/括号注释/URL；口语报时（"晚上八点"非"20:00"）；称呼用"您"；信息多则拆成多句短句。
- `PERSONA_QA` — 人设问答口径（§12.1，身份/性格/情绪/陪伴/拟人五组）。
- `CAPABILITY_QA` — 能力边界（§8）+ 功能问答口径（§12.2）。
- `SAFETY` — 安全须知（§9）。
- `WAIC_BLOCK` — 第三部分展会话术与口径（唤醒应答、四项任务话术、观众互动礼仪、演示异常处理）；**仅展会模式追加**。

组装函数：

```python
def build_chitchat_prompt(scenario: str) -> str:
    blocks = [IDENTITY, STYLE, PERSONA_QA, SAFETY]
    if scenario == "waic": blocks.append(WAIC_BLOCK)
    return "\n\n".join(blocks)

def build_qa_prompt(scenario: str) -> str:
    blocks = [IDENTITY, STYLE, CAPABILITY_QA, SAFETY]
    if scenario == "waic": blocks.append(WAIC_BLOCK)
    return "\n\n".join(blocks)
```

接入：

- `system_prompt.py`：`SYSTEM_PROMPT` 改为从 `persona` 重导出（保持向后兼容的导入路径）。
- `chitchat_node.py`：用 `build_chitchat_prompt(scenario)` 替换硬编码 `SYSTEM_PROMPT`。
- `qa_node.py`：用 `build_qa_prompt(scenario)` 替换现有英文系统提示词。
- 字数约束由 `≤ 40 字` 统一改为文档的 `≤ 20 字`。

### 4.2 组件 B：知识库（混合）

- **高频**（自我介绍 §11、人设问答 §12.1、能力边界 §8、安全 §9）：已在 4.1 的提示词块内，口径固定、零检索误差。
- **长尾**（公司背景 §2、本体硬件 §3、智能大脑/架构 §5、应用场景 §6、家庭任务清单 §7、WAIC 观众常见问答）：新建结构化知识文件 **`alice_ws/brain/knowledge/juliet_kb.yaml`**，条目结构：

```yaml
- id: company_founding
  section: 公司背景
  scenario: all          # all | home | waic
  keywords: [公司, 浩海星空, 哪家, 谁做的, 成立]
  text: "浩海星空机器人有限公司，2025 年 5 月成立，总部上海。"
```

#### 向量检索

新建 `alice_ws/brain/knowledge/juliet_vector_kb.py`：

- 启动时用 `sentence-transformers` 加载 `bge-small-zh-v1.5`，对 KB 每条 `text`（拼接 `keywords`）编码，缓存向量矩阵（`numpy`）。
- `search(query, k=3, scenario)`：编码 query → 余弦相似度 → 过滤 `scenario`（`all` 恒命中；`home`/`waic` 按当前场景）→ 返回 top-k 命中文本。
- 模型缺失或加载失败时**降级为关键词子串匹配**（与现有 `rag_stub` 一致），保证可用性。

#### QANode 接入

改造 **`mcp_servers/rag_server.py`** 的 `knowledge_query`：**先查本地 Juliet 向量 KB**，命中则把检索到的事实作为依据返回（由模型据实改写成 ≤ 20 字），**不再盲转 Qwen 瞎编**；未命中再走原有兜底。QANode 现有 ReAct/MCP 调用路径不变。

### 4.3 组件 C：并发解耦（满足第 3 项目标）

改 `alice_ws/brain/integration/run_real.py`：

1. `HTTPServer` → **`ThreadingHTTPServer`**（每请求独立线程）。
2. `do_POST` 内**先做意图分类**，再分流：
   - `chitchat` / `qa`：在**本请求线程内立即处理并应答**（仅 LLM/KB，快）。
   - `task`：提交到**后台单 worker 队列**（`concurrent.futures.ThreadPoolExecutor(max_workers=1)`），**立即返回**（如 `202`，体内含"已收到/开始执行"回执）；任务在后台跑，进度/反馈走现有 `talk_server`。单 worker 保证机器人动作不并行驱动；第二个任务到来时排队。
3. 线程安全：
   - `ConversationBuffer`（`buffer.py`）内置 `threading.Lock`，保护 `add` / `to_chat_messages` / 摘要触发。
   - `dispatcher._PENDING` 访问加锁（防御性，任务 worker 串行已大幅降低风险）。

**效果**：任务后台执行时，语音问答（chitchat/qa）在独立线程即时应答，**不阻塞、不终止正在执行的任务**。

### 4.4 组件 D：场景切换

环境变量 **`JULIET_SCENARIO`**（`home` 默认 / `waic`），在 `alice_ws/brain/config/env.py` 读取，统一驱动：

- 提示词是否追加 `WAIC_BLOCK`。
- 向量 KB 检索是否放行 `scenario: waic` 条目。

WAIC 临近时改环境变量即可，无需改代码。

## 5. 范围边界（明确不做）

- **不做"任务执行中途被语音改写 / 抢占 / 重规划"**。本次语音问答只是**并发应答**，不会中断正在执行的任务——这正是"不终止手头的活"的要求。任务级打断/改单是独立议题，本次不碰。
- **停用链路 A（火山实时对话）**：部署时不启动 `chat_node`；Brain 侧不依赖它。`config.py` 的火山人设不在本次改动范围（已停用），仅在文档注明。
- **第二个并发任务排队**，不并行驱动真机。

## 6. 涉及文件

| 类型 | 路径 | 说明 |
|---|---|---|
| 新建 | `alice_ws/brain/conversation/persona.py` | 人设单一真相源 + 组装函数 |
| 新建 | `alice_ws/brain/knowledge/juliet_kb.yaml` | 长尾知识库条目 |
| 新建 | `alice_ws/brain/knowledge/juliet_vector_kb.py` | bge 向量检索（含关键词降级） |
| 改 | `alice_ws/brain/conversation/system_prompt.py` | 从 persona 重导出 |
| 改 | `alice_ws/brain/nodes/conv/chitchat_node.py` | 用 `build_chitchat_prompt(scenario)` |
| 改 | `alice_ws/brain/nodes/conv/qa_node.py` | 用 `build_qa_prompt(scenario)`，中文化 |
| 改 | `alice_ws/mcp_servers/rag_server.py` | `knowledge_query` 先查本地向量 KB |
| 改 | `alice_ws/brain/integration/run_real.py` | `ThreadingHTTPServer` + 意图早分流 + 任务后台 worker |
| 改 | `alice_ws/brain/conversation/buffer.py` | `ConversationBuffer` 加锁 |
| 改 | `alice_ws/brain/scheduler/dispatcher.py` | `_PENDING` 加锁（防御） |
| 改 | `alice_ws/brain/config/env.py` | 读取 `JULIET_SCENARIO` |

## 7. 测试

- **人设**：`build_chitchat_prompt` / `build_qa_prompt` 含关键约束（"≤ 20 字"、"朱丽叶"、"温柔"）；`scenario="waic"` 追加、`"home"` 不追加 `WAIC_BLOCK`。
- **知识库**：抽样问句检索命中正确条目——"你是谁家做的" → 浩海星空；"你能搬重物吗" → 太重搬不动；`scenario` 过滤生效（`waic` 条目在 `home` 下不命中）；模型缺失时关键词降级仍可命中。
- **并发（关键）**：后台 worker 跑一个假长任务（sleep/event 阻塞），期间发 chitchat POST，断言其**在任务结束前返回**（非阻塞）且任务最终完成；`ConversationBuffer` 多线程并发 `add` 不丢消息、不交错损坏。

## 8. 依赖

- 新增 `sentence-transformers`（含 `torch`、`numpy`），用于本地 `bge-small-zh-v1.5`。CPU 推理，不占 GPU；模型约 100MB，首次启动下载或离线预置。
- `pyyaml`（读取 `juliet_kb.yaml`，若未在依赖中则补充）。
