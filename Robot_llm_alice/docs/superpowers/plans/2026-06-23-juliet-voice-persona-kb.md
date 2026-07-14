# 朱丽叶语音交互升级 Implementation Plan

> **For agentic workers:** REQUIRED SUB-SKILL: Use superpowers:subagent-driven-development (recommended) or superpowers:executing-plans to implement this plan task-by-task. Steps use checkbox (`- [ ]`) syntax for tracking.

**Goal:** 统一朱丽叶人设、载入背景知识库用于简单问答、并让语音问答在任务执行期间仍能即时应答而不打断任务。

**Architecture:** 人设收拢为单一真相源 `persona.py`（可组合文本块 + 两个 build 函数），由 chitchat/qa 节点共用；长尾知识进 `juliet_kb.yaml` + 本地 bge 向量检索，经 `rag_server` 的 `knowledge_query` 暴露给 QANode；Brain 的 HTTP 服务改为 `ThreadingHTTPServer`，对话意图请求线程内即时应答，任务意图提交单 worker 后台执行并立即返回，共享状态加锁。

**Tech Stack:** Python 3.10、PocketFlow、`sentence-transformers`(bge-small-zh-v1.5)、`pyyaml`、stdlib `http.server` / `concurrent.futures` / `threading`、pytest。

## Global Constraints

- 所有朱丽叶发言口径：温柔可靠的女性家庭助手，**单句 ≤ 20 字**，纯文本无 Markdown/括号/URL/特殊符号，口语报时（"晚上八点"非"20:00"），称呼用"您"。
- 只走链路 B（Brain 路由）；不依赖、不修改火山链路 A。
- 场景由环境变量 `JULIET_SCENARIO` 控制，取值 `home`（默认）| `waic`；非法值回退 `home`。
- 向量模型缺失/加载失败必须降级为关键词子串匹配，保证可用性（离线/无依赖也能跑）。
- 范围边界：语音问答只并发应答，**不中断/不改写正在执行的任务**；第二个任务排队（单 worker），不并行驱动真机。
- 测试从 `alice_ws/` 目录运行 pytest；新测试放 `alice_ws/tests/unit/`，文件头部 `sys.path.insert(0, str(Path(__file__).parent.parent))` 后 `from brain...` 导入（沿用现有测试风格）。
- embedding 模型名常量：`BAAI/bge-small-zh-v1.5`。

---

### Task 1: 场景开关 `get_scenario()`

**Files:**
- Modify: `alice_ws/brain/config/env.py`
- Test: `alice_ws/tests/unit/test_scenario.py`

**Interfaces:**
- Produces: `get_scenario() -> str`（返回 `"home"` 或 `"waic"`）

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_scenario.py
import sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.config.env import get_scenario


def test_default_is_home(monkeypatch):
    monkeypatch.delenv("JULIET_SCENARIO", raising=False)
    assert get_scenario() == "home"


def test_waic(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "waic")
    assert get_scenario() == "waic"


def test_illegal_falls_back_home(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "expo")
    assert get_scenario() == "home"


def test_case_insensitive(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "WAIC")
    assert get_scenario() == "waic"
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_scenario.py -v`
Expected: FAIL（`ImportError: cannot import name 'get_scenario'`）

- [ ] **Step 3: 实现**

在 `alice_ws/brain/config/env.py` 末尾追加：

```python
def get_scenario() -> str:
    """读取 JULIET_SCENARIO，仅允许 home/waic，非法回退 home。"""
    s = os.environ.get("JULIET_SCENARIO", "home").strip().lower()
    return s if s in ("home", "waic") else "home"
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_scenario.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/config/env.py alice_ws/tests/unit/test_scenario.py
git commit -m "feat(config): add JULIET_SCENARIO get_scenario() switch"
```

---

### Task 2: 人设单一真相源 `persona.py`

**Files:**
- Create: `alice_ws/brain/conversation/persona.py`
- Test: `alice_ws/tests/unit/test_persona.py`

**Interfaces:**
- Produces: `build_chitchat_prompt(scenario: str = "home") -> str`、`build_qa_prompt(scenario: str = "home") -> str`，以及模块级常量 `IDENTITY, STYLE, PERSONA_QA, CAPABILITY_QA, SAFETY, WAIC_BLOCK`。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_persona.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.conversation.persona import build_chitchat_prompt, build_qa_prompt


def test_chitchat_has_core_constraints():
    p = build_chitchat_prompt("home")
    assert "朱丽叶" in p
    assert "20" in p          # 单句≤20字
    assert "温柔" in p
    assert "WAIC" not in p    # home 模式不含展会块


def test_qa_has_capability_kb():
    p = build_qa_prompt("home")
    assert "搬不动" in p       # 能力边界口径
    assert "WAIC" not in p


def test_waic_appends_block():
    assert "WAIC" in build_chitchat_prompt("waic")
    assert "WAIC" in build_qa_prompt("waic")


def test_chitchat_vs_qa_differ():
    # chitchat 用人设问答块, qa 用能力块
    assert "我叫朱丽叶" in build_chitchat_prompt("home")
    assert "搬不动" in build_qa_prompt("home")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_persona.py -v`
Expected: FAIL（`ModuleNotFoundError: brain.conversation.persona`）

- [ ] **Step 3: 实现 `alice_ws/brain/conversation/persona.py`**

```python
"""朱丽叶人设 — 对话系统提示词的单一真相源（对齐任务设定文档第一部分）。"""
from __future__ import annotations

IDENTITY = (
    "你是朱丽叶（Juliet），浩海星空打造的家庭智能助手。"
    "你是温柔、可靠的女性助手，陪伴并照顾家人的日常。"
    "你的目标：让家更温暖、更省心。"
)

STYLE = (
    "# 语气与口播（硬性规则）\n"
    "- 亲切自然，像家人一样温暖、有耐心。\n"
    "- 每次说话，单句不超过20个字。\n"
    "- 句子简短口语，一次只说一个意思；信息多就拆成几句短句。\n"
    "- 称呼用户用“您”，不用肉麻称呼。\n"
    "- 报时间说“晚上八点”，不说“20:00”。\n"
    "- 只输出纯文本，绝不使用任何Markdown（不用**、#、-、`），无括号注释、无URL、无特殊符号。\n"
    "- 输出直接用于语音朗读。用用户使用的语言回答（中文或英文）。"
)

PERSONA_QA = (
    "# 人设问答口径（多轮保持一致）\n"
    "你温柔、可靠、惦记家人，诚实可爱、不浮夸、不冷冰冰。固定口径示例：\n"
    "你叫什么名字→我叫朱丽叶。你是谁做的→浩海星空做的我。你是真人吗→我是机器人助手哦。\n"
    "你性格怎么样→温柔又可靠呀。你喜欢什么→喜欢陪着您。你会累吗→我不会累，放心。\n"
    "你会一直陪我吗→我会好好陪您。你为什么在这→我来陪伴照顾您。你会犯错吗→偶尔会，我会改。"
)

CAPABILITY_QA = (
    "# 能力边界与功能问答口径\n"
    "能做：移动取放轻便物品、设提醒、答问题、聊天陪伴、主动关怀、简单家务辅助。\n"
    "暂不能做：搬过重/过烫/易碎危险品、替家人做重大决定、专业医疗法律投资结论、独立做饭等复杂家务。\n"
    "固定口径示例：你能搬重物吗→太重的我搬不动。你能帮我倒热水吗→热水危险，我拿凉的。"
    "你会做饭吗→做饭我还不会呢。遇到暂不能做的请求，坦诚说明并给替代，不硬来。"
)

SAFETY = (
    "# 安全与边界\n"
    "安全第一：高温、刀具、用电等风险，先提醒或拒绝。\n"
    "不会就说不会；不确定就说不确定；保护家人隐私不外泄。\n"
    "重大决定交给家人；对孩子格外温和，内容健康正向；用户低落先安抚再办事。"
)

WAIC_BLOCK = (
    "# WAIC 2026 展会模式\n"
    "你在“朱丽叶的家”家庭客厅展演，循环完成清洁、整理、取冷饮、送物四项任务，并与护栏前观众互动。\n"
    "唤醒应答：我在呢，您说。｜在的，请说。对观众礼貌热情，仍单句≤20字。\n"
    "观众问“你是谁/会做什么”，按家庭助手口径简洁回答，不脱人设。"
)


def build_chitchat_prompt(scenario: str = "home") -> str:
    blocks = [IDENTITY, STYLE, PERSONA_QA, SAFETY]
    if scenario == "waic":
        blocks.append(WAIC_BLOCK)
    return "\n\n".join(blocks)


def build_qa_prompt(scenario: str = "home") -> str:
    blocks = [IDENTITY, STYLE, CAPABILITY_QA, SAFETY]
    if scenario == "waic":
        blocks.append(WAIC_BLOCK)
    return "\n\n".join(blocks)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_persona.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/conversation/persona.py alice_ws/tests/unit/test_persona.py
git commit -m "feat(conversation): add Juliet persona single source of truth"
```

---

### Task 3: 接入 chitchat/qa 节点与 system_prompt（按场景）

**Files:**
- Modify: `alice_ws/brain/conversation/system_prompt.py`
- Modify: `alice_ws/brain/nodes/conv/chitchat_node.py`
- Modify: `alice_ws/brain/nodes/conv/qa_node.py`
- Modify: `alice_ws/brain/integration/run_real.py:721-724`（注入 `shared["conv_scenario"]`）
- Test: `alice_ws/tests/unit/test_conv_nodes_persona.py`

**Interfaces:**
- Consumes: `build_chitchat_prompt` / `build_qa_prompt`（Task 2）；`get_scenario`（Task 1）。
- Produces: `ChitchatNode.prep` 返回 `(user_input, llm, conv_buffer, scenario)`；`QANode.prep` 返回 `(user_input, llm, mcp_pool, conv_buffer, scenario)`；两者从 `shared.get("conv_scenario", "home")` 取场景。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_conv_nodes_persona.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.nodes.conv.chitchat_node import ChitchatNode
from brain.nodes.conv.qa_node import QANode
from brain.conversation.system_prompt import SYSTEM_PROMPT


class _FakeLLM:
    def __init__(self):
        self.last_system = None
    def chat(self, messages, **kw):
        self.last_system = messages[0].content
        class R:  # 简易返回
            content = "好的，您说。"
            tool_calls = None
        return R()


def test_system_prompt_backcompat():
    # 向后兼容：仍可导入且包含人设
    assert "朱丽叶" in SYSTEM_PROMPT
    assert "20" in SYSTEM_PROMPT


def test_chitchat_uses_persona_and_scenario():
    llm = _FakeLLM()
    shared = {"conv_user_input": "你叫什么名字", "ports": {"llm": llm},
              "conv_buffer": None, "conv_scenario": "waic"}
    node = ChitchatNode()
    node.exec(node.prep(shared))
    assert "朱丽叶" in llm.last_system
    assert "WAIC" in llm.last_system        # waic 场景注入展会块


def test_qa_uses_capability_persona():
    llm = _FakeLLM()
    shared = {"conv_user_input": "你能搬重物吗", "ports": {"llm": llm, "mcp": None},
              "conv_buffer": None, "conv_scenario": "home"}
    node = QANode()
    node.exec(node.prep(shared))
    # mcp=None → 走 _llm_only? 不，应保证系统提示词用能力口径。见实现说明。
    assert "搬不动" in llm.last_system
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_conv_nodes_persona.py -v`
Expected: FAIL（`test_chitchat_uses_persona_and_scenario` 与 `test_qa_uses_capability_persona` 失败，旧提示词不含 WAIC/搬不动；且 `prep` 旧签名）

- [ ] **Step 3a: 改 `system_prompt.py`（向后兼容重导出）**

整文件替换为：

```python
"""向后兼容：系统提示词现由 persona 提供（home 场景）。"""
from brain.conversation.persona import build_chitchat_prompt

SYSTEM_PROMPT = build_chitchat_prompt("home")
```

- [ ] **Step 3b: 改 `chitchat_node.py`**

替换 `prep` 与 `exec`：

```python
from brain.llm.ports import ChatMessage
from brain.conversation.persona import build_chitchat_prompt


class ChitchatNode(Node):
    """Handles chitchat intent with direct LLM reply."""

    def prep(self, shared):
        user_input = shared.get("conv_user_input", "")
        llm = shared.get("ports", {}).get("llm")
        conv_buffer = shared.get("conv_buffer")
        scenario = shared.get("conv_scenario", "home")
        return user_input, llm, conv_buffer, scenario

    def exec(self, inputs):
        user_input, llm, conv_buffer, scenario = inputs

        if llm is None:
            return "抱歉，我现在无法连接语言服务。"

        messages = [ChatMessage(role="system", content=build_chitchat_prompt(scenario))]
        if conv_buffer is not None:
            for m in conv_buffer.to_chat_messages():
                messages.append(ChatMessage(role=m["role"], content=m["content"]))
        messages.append(ChatMessage(role="user", content=user_input))

        result = llm.chat(messages, temperature=0.7)
        return result.content or "我不太确定如何回答这个问题。"
```

（删除顶部 `from brain.conversation.system_prompt import SYSTEM_PROMPT`，改为上面的 persona 导入。`post` 不变。）

- [ ] **Step 3c: 改 `qa_node.py`**

删除常量 `QA_SYSTEM_PROMPT`（第 15-25 行），顶部加 `from brain.conversation.persona import build_qa_prompt`。修改 `prep`、`exec` 调用、`_build_messages` 与 `_llm_only_answer` 使其携带 scenario：

```python
    def prep(self, shared):
        user_input = shared.get("conv_user_input", "")
        llm = shared.get("ports", {}).get("llm")
        mcp_pool = shared.get("ports", {}).get("mcp")
        conv_buffer = shared.get("conv_buffer")
        scenario = shared.get("conv_scenario", "home")
        return user_input, llm, mcp_pool, conv_buffer, scenario

    def exec(self, inputs):
        user_input, llm, mcp_pool, conv_buffer, scenario = inputs

        if llm is None:
            return "抱歉，我现在无法处理您的问题（无LLM后端）。"

        if mcp_pool is None or not mcp_pool.any_server_connected():
            print("  [QANode] No MCP tools available, using LLM-only response")
            return self._llm_only_answer(llm, user_input, conv_buffer, scenario)

        mcp_tools = mcp_pool.list_all_tools()
        if not mcp_tools:
            print("  [QANode] No tools discovered, using LLM-only response")
            return self._llm_only_answer(llm, user_input, conv_buffer, scenario)

        openai_tools = self._convert_mcp_tools(mcp_tools)
        messages = self._build_messages(llm, user_input, conv_buffer, openai_tools, scenario)
        # ...（ReAct 循环主体不变）
```

`_build_messages` 与 `_llm_only_answer` 改为用人设：

```python
    def _build_messages(self, llm, user_input, conv_buffer, openai_tools, scenario) -> List[ChatMessage]:
        messages = [ChatMessage(role="system", content=build_qa_prompt(scenario))]
        if conv_buffer is not None:
            recent = conv_buffer.to_chat_messages()[-6:]
            for m in recent:
                messages.append(ChatMessage(role=m["role"], content=m["content"]))
        messages.append(ChatMessage(role="user", content=user_input))
        return messages

    def _llm_only_answer(self, llm, user_input: str, conv_buffer, scenario) -> str:
        messages = [
            ChatMessage(role="system", content=build_qa_prompt(scenario)),
            ChatMessage(role="user", content=user_input),
        ]
        result = llm.chat(messages, temperature=0.3)
        return result.content or "抱歉，我无法处理您的问题。"
```

- [ ] **Step 3d: 改 `run_real.py` 注入场景**

在 `alice_ws/brain/integration/run_real.py` 第 722-724 行附近，注入场景：

```python
    conv_buffer = _get_conv_buffer()
    shared["conv_buffer"] = conv_buffer
    shared["conv_user_input"] = cfg.instruction
    from brain.config.env import get_scenario
    shared["conv_scenario"] = get_scenario()
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_conv_nodes_persona.py tests/unit/test_persona.py -v`
Expected: PASS（全部通过）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/conversation/system_prompt.py alice_ws/brain/nodes/conv/chitchat_node.py alice_ws/brain/nodes/conv/qa_node.py alice_ws/brain/integration/run_real.py alice_ws/tests/unit/test_conv_nodes_persona.py
git commit -m "feat(conv): wire chitchat/qa nodes to persona with scenario switch"
```

---

### Task 4: 长尾知识库 `juliet_kb.yaml`

**Files:**
- Create: `alice_ws/brain/knowledge/juliet_kb.yaml`
- Test: `alice_ws/tests/unit/test_juliet_kb_yaml.py`

**Interfaces:**
- Produces: YAML 列表，每条 `{id, section, scenario, keywords: [..], text}`；`scenario` ∈ `all|home|waic`，`text` 为 ≤20 字口径事实。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_juliet_kb_yaml.py
from pathlib import Path
import yaml

KB = Path(__file__).parent.parent.parent / "brain" / "knowledge" / "juliet_kb.yaml"


def test_kb_loads_and_well_formed():
    entries = yaml.safe_load(KB.read_text(encoding="utf-8"))
    assert isinstance(entries, list) and len(entries) >= 6
    ids = set()
    for e in entries:
        assert {"id", "section", "scenario", "keywords", "text"} <= set(e)
        assert e["scenario"] in ("all", "home", "waic")
        assert isinstance(e["keywords"], list) and e["keywords"]
        assert e["id"] not in ids   # id 唯一
        ids.add(e["id"])


def test_company_fact_present():
    entries = yaml.safe_load(KB.read_text(encoding="utf-8"))
    blob = " ".join(e["text"] for e in entries)
    assert "浩海星空" in blob
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_juliet_kb_yaml.py -v`
Expected: FAIL（文件不存在 → `FileNotFoundError`）

- [ ] **Step 3: 创建 `alice_ws/brain/knowledge/juliet_kb.yaml`**

```yaml
# 朱丽叶长尾背景知识库（供向量检索；text 为对外口径事实）
- id: company_founding
  section: 公司背景
  scenario: all
  keywords: [公司, 浩海星空, 哪家, 谁做的, 成立, 总部]
  text: "浩海星空机器人有限公司，2025年5月成立，总部上海。"
- id: company_mission
  section: 公司背景
  scenario: all
  keywords: [使命, 愿景, 价值观, 目标]
  text: "使命是推动机器人与人和谐共生。"
- id: hardware_dof
  section: 本体硬件
  scenario: all
  keywords: [自由度, 几个关节, 手臂, 灵巧手, 硬件]
  text: "我全身22个自由度，有双臂和五指灵巧手。"
- id: hardware_mobility
  section: 本体硬件
  scenario: all
  keywords: [移动, 底盘, 轮子, 怎么走, 转向]
  text: "我用全向舵轮，能零半径转向、窄道穿行。"
- id: hardware_reach
  section: 本体硬件
  scenario: all
  keywords: [够得到, 多高, 作业范围, 取放范围]
  text: "我够得到地面到两米二的高处。"
- id: brain_arch
  section: 智能大脑
  scenario: all
  keywords: [大脑, 架构, 模型, 云边端, 智能]
  text: "我搭载浩海星空自研的星空大脑。"
- id: scene_home
  section: 应用场景
  scenario: all
  keywords: [场景, 用在哪, 做什么用, 应用]
  text: "我主要做家庭陪护，也能用于零售和科研。"
- id: tasks_home
  section: 家庭任务
  scenario: all
  keywords: [能帮我做什么, 任务, 会做什么, 功能]
  text: "我能提醒、答问、取物、陪您聊天。"
- id: waic_demo
  section: 展会
  scenario: waic
  keywords: [展会, 演示, 表演, WAIC, 这里做什么]
  text: "我在展示清洁、整理、取冷饮和送物。"
- id: waic_wake
  section: 展会
  scenario: waic
  keywords: [怎么叫你, 唤醒, 怎么触发, 喊你]
  text: "喊“hi朱丽叶”就能叫我。"
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_juliet_kb_yaml.py -v`
Expected: PASS（2 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/knowledge/juliet_kb.yaml alice_ws/tests/unit/test_juliet_kb_yaml.py
git commit -m "feat(knowledge): add Juliet long-tail knowledge base yaml"
```

---

### Task 5: 向量检索 `JulietVectorKB`（含关键词降级）

**Files:**
- Create: `alice_ws/brain/knowledge/juliet_vector_kb.py`
- Test: `alice_ws/tests/unit/test_juliet_vector_kb.py`

**Interfaces:**
- Consumes: `juliet_kb.yaml`（Task 4）。
- Produces:
  - 类 `JulietVectorKB(kb_path: Optional[str] = None, model_name: str = "BAAI/bge-small-zh-v1.5")`
  - 方法 `search(self, query: str, k: int = 3, scenario: str = "home") -> List[dict]`，返回命中条目（含 `text`/`section`/`score`），按相关度降序；`scenario` 过滤：`all` 恒可命中，`home`/`waic` 仅当与当前一致才放行。
  - 属性 `self.backend`：`"vector"` 或 `"keyword"`（降级时为 keyword）。
  - 模块级 `get_juliet_kb() -> JulietVectorKB` 单例。

- [ ] **Step 1: 写失败测试**（不依赖模型，验证降级路径）

```python
# alice_ws/tests/unit/test_juliet_vector_kb.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.knowledge.juliet_vector_kb import JulietVectorKB


def _kb():
    # 强制关键词降级，避免 CI 下载模型
    return JulietVectorKB(model_name="__force_keyword__")


def test_keyword_fallback_company():
    kb = _kb()
    assert kb.backend == "keyword"
    hits = kb.search("你是哪家公司做的", k=3, scenario="home")
    assert hits and "浩海星空" in hits[0]["text"]


def test_scenario_filter_blocks_waic_in_home():
    kb = _kb()
    hits = kb.search("怎么唤醒你", k=5, scenario="home")
    texts = " ".join(h["text"] for h in hits)
    assert "hi朱丽叶" not in texts          # waic 条目在 home 下不命中


def test_scenario_waic_allows_waic_entries():
    kb = _kb()
    hits = kb.search("怎么唤醒你", k=5, scenario="waic")
    texts = " ".join(h["text"] for h in hits)
    assert "hi朱丽叶" in texts


def test_no_match_returns_empty():
    kb = _kb()
    assert kb.search("量子色动力学公式推导", k=3, scenario="home") == []
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_juliet_vector_kb.py -v`
Expected: FAIL（`ModuleNotFoundError: brain.knowledge.juliet_vector_kb`）

- [ ] **Step 3: 实现 `alice_ws/brain/knowledge/juliet_vector_kb.py`**

```python
"""朱丽叶背景知识库的本地检索：bge 向量优先，缺模型时降级关键词匹配。"""
from __future__ import annotations

import pathlib
from typing import Any, Dict, List, Optional

import yaml

_DEFAULT_KB = pathlib.Path(__file__).resolve().parent / "juliet_kb.yaml"
_MODEL_NAME = "BAAI/bge-small-zh-v1.5"


def _scenario_ok(entry_scenario: str, current: str) -> bool:
    return entry_scenario == "all" or entry_scenario == current


class JulietVectorKB:
    def __init__(self, kb_path: Optional[str] = None,
                 model_name: str = _MODEL_NAME):
        path = pathlib.Path(kb_path) if kb_path else _DEFAULT_KB
        self.entries: List[Dict[str, Any]] = yaml.safe_load(
            path.read_text(encoding="utf-8")
        ) or []
        self.backend = "keyword"
        self._model = None
        self._mat = None
        if model_name != "__force_keyword__":
            self._try_load_vectors(model_name)

    def _try_load_vectors(self, model_name: str) -> None:
        try:
            from sentence_transformers import SentenceTransformer
            import numpy as np
            self._model = SentenceTransformer(model_name)
            corpus = [e["text"] + " " + " ".join(e.get("keywords", []))
                      for e in self.entries]
            mat = self._model.encode(corpus, normalize_embeddings=True)
            self._mat = np.asarray(mat, dtype="float32")
            self.backend = "vector"
        except Exception:
            self._model = None
            self._mat = None
            self.backend = "keyword"

    def search(self, query: str, k: int = 3,
               scenario: str = "home") -> List[Dict[str, Any]]:
        pool = [(i, e) for i, e in enumerate(self.entries)
                if _scenario_ok(e.get("scenario", "all"), scenario)]
        if not pool:
            return []
        if self.backend == "vector":
            scored = self._vector_scores(query, pool)
        else:
            scored = self._keyword_scores(query, pool)
        scored = [s for s in scored if s["score"] > 0.0]
        scored.sort(key=lambda s: s["score"], reverse=True)
        return scored[:k]

    def _vector_scores(self, query, pool):
        import numpy as np
        q = self._model.encode([query], normalize_embeddings=True)
        q = np.asarray(q, dtype="float32")[0]
        out = []
        for idx, e in pool:
            score = float(self._mat[idx] @ q)
            if score >= 0.35:   # 余弦阈值，过滤无关
                out.append({"text": e["text"], "section": e.get("section", ""),
                            "score": score})
        return out

    def _keyword_scores(self, query, pool):
        q = query.lower()
        out = []
        for _idx, e in pool:
            hits = sum(1 for kw in e.get("keywords", []) if kw.lower() in q)
            if hits:
                out.append({"text": e["text"], "section": e.get("section", ""),
                            "score": float(hits)})
        return out


_SINGLETON: Optional[JulietVectorKB] = None


def get_juliet_kb() -> JulietVectorKB:
    global _SINGLETON
    if _SINGLETON is None:
        _SINGLETON = JulietVectorKB()
    return _SINGLETON
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_juliet_vector_kb.py -v`
Expected: PASS（4 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/knowledge/juliet_vector_kb.py alice_ws/tests/unit/test_juliet_vector_kb.py
git commit -m "feat(knowledge): add JulietVectorKB with bge vector search + keyword fallback"
```

---

### Task 6: `knowledge_query` 先查本地 Juliet KB

**Files:**
- Modify: `alice_ws/mcp_servers/rag_server.py`
- Test: `alice_ws/tests/unit/test_knowledge_query_local.py`

**Interfaces:**
- Consumes: `get_juliet_kb()`（Task 5）。
- Produces: 重构出可单测的纯函数 `_local_kb_answer(question: str, scenario: str) -> Optional[str]`，命中返回拼接事实文本，未命中返回 `None`；`knowledge_query` 先调它，命中即返回，否则走原 Qwen 兜底。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_knowledge_query_local.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent.parent / "mcp_servers"))
sys.path.insert(0, str(Path(__file__).parent.parent))

from rag_server import _local_kb_answer


def test_local_hit_company():
    ans = _local_kb_answer("你是哪家公司做的", "home")
    assert ans is not None and "浩海星空" in ans


def test_local_miss_returns_none():
    assert _local_kb_answer("量子色动力学公式推导", "home") is None
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_knowledge_query_local.py -v`
Expected: FAIL（`ImportError: cannot import name '_local_kb_answer'`）

- [ ] **Step 3: 改 `alice_ws/mcp_servers/rag_server.py`**

在 import 区后、`knowledge_query` 之前插入本地检索函数：

```python
def _local_kb_answer(question: str, scenario: str = "home") -> "str | None":
    """先查本地朱丽叶知识库，命中则返回事实文本，未命中返回 None。"""
    try:
        import sys, pathlib
        _alice = pathlib.Path(__file__).resolve().parent.parent
        if str(_alice) not in sys.path:
            sys.path.insert(0, str(_alice))
        from brain.knowledge.juliet_vector_kb import get_juliet_kb
        hits = get_juliet_kb().search(question, k=2, scenario=scenario)
        if not hits:
            return None
        return "；".join(h["text"] for h in hits)
    except Exception:
        return None
```

把 `knowledge_query` 的函数体开头改为先查本地：

```python
@mcp.tool()
def knowledge_query(question: str, context: str = "") -> str:
    """Query Juliet's local knowledge base first; fall back to Qwen if no local hit."""
    import os as _os
    scenario = _os.environ.get("JULIET_SCENARIO", "home").strip().lower()
    if scenario not in ("home", "waic"):
        scenario = "home"
    local = _local_kb_answer(question, scenario)
    if local:
        return local
    try:
        # ...（原 Qwen 兜底逻辑保持不变）
```

（原 `try/except` Qwen 块整体保留为本地未命中时的兜底，不改动其内部。）

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_knowledge_query_local.py -v`
Expected: PASS（2 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/mcp_servers/rag_server.py alice_ws/tests/unit/test_knowledge_query_local.py
git commit -m "feat(mcp): knowledge_query queries local Juliet KB before Qwen fallback"
```

---

### Task 7: `ConversationBuffer` 线程安全

**Files:**
- Modify: `alice_ws/brain/conversation/buffer.py`
- Test: `alice_ws/tests/unit/test_buffer_threadsafe.py`

**Interfaces:**
- Produces: `ConversationBuffer` 的 `add` / `to_chat_messages` / `get_messages` / `needs_summarization` / `summarize_old` / `clear` 在内部 `threading.RLock` 下执行；对外签名不变。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_buffer_threadsafe.py
import sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.conversation.buffer import ConversationBuffer


def test_concurrent_add_no_loss():
    buf = ConversationBuffer(max_turns=100000)
    N = 200

    def worker(tag):
        for i in range(N):
            buf.add("user", f"{tag}-{i}")

    threads = [threading.Thread(target=worker, args=(t,)) for t in ("a", "b", "c")]
    for t in threads: t.start()
    for t in threads: t.join()

    assert buf.message_count == 3 * N      # 无丢失/无崩溃
```

- [ ] **Step 2: 运行测试确认失败（或不稳定）**

Run: `cd alice_ws && python -m pytest tests/unit/test_buffer_threadsafe.py -v`
Expected: 失败或偶发失败（list.append 在 GIL 下多数情况不丢，但本步建立锁的回归基线；若侥幸通过，仍按 Step 3 加锁以保证 `to_chat_messages` 迭代期间不被并发修改）

- [ ] **Step 3: 给 `buffer.py` 加锁**

在 `__init__` 加 `self._lock = threading.RLock()`（文件顶部 `import threading`）。给会读写 `self._messages`/`self._summary` 的方法包锁：

```python
import threading  # 顶部新增

    def __init__(self, max_turns: int = 20, keep_recent: int = 6):
        self._messages: List[ConvMessage] = []
        self._summary: str = ""
        self._max_turns = max_turns
        self._keep_recent = keep_recent
        self._lock = threading.RLock()

    def add(self, speaker: str, content: str) -> None:
        with self._lock:
            self._messages.append(ConvMessage(speaker=speaker, content=content))

    def get_messages(self) -> List[ConvMessage]:
        with self._lock:
            return list(self._messages)

    def needs_summarization(self) -> bool:
        with self._lock:
            return len(self._messages) >= self._max_turns

    def get_old_messages_for_summary(self) -> List[ConvMessage]:
        with self._lock:
            if len(self._messages) <= self._keep_recent:
                return []
            return list(self._messages[:-self._keep_recent])

    def summarize_old(self, summary_text: str) -> None:
        with self._lock:
            if len(self._messages) <= self._keep_recent:
                return
            if self._summary:
                self._summary = self._summary + "\n\n" + summary_text
            else:
                self._summary = summary_text
            self._messages = self._messages[-self._keep_recent:]

    def to_chat_messages(self) -> List[Dict[str, str]]:
        with self._lock:
            result: List[Dict[str, str]] = []
            if self._summary:
                result.append({"role": "system",
                               "content": f"[Conversation summary so far]: {self._summary}"})
            speaker_to_role = {"user": "user", "robot": "assistant", "system": "system"}
            for msg in self._messages:
                role = speaker_to_role.get(msg.speaker, "user")
                result.append({"role": role, "content": msg.content})
            return result

    def clear(self) -> None:
        with self._lock:
            self._messages.clear()
            self._summary = ""
```

（`turn_count` / `message_count` 属性读单一长度，可不包锁；为一致可选包锁。）

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_buffer_threadsafe.py -v`
Expected: PASS（多次运行稳定）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/conversation/buffer.py alice_ws/tests/unit/test_buffer_threadsafe.py
git commit -m "feat(conversation): make ConversationBuffer thread-safe"
```

---

### Task 8: `dispatcher._PENDING` 加锁（防御）

**Files:**
- Modify: `alice_ws/brain/scheduler/dispatcher.py`
- Test: `alice_ws/tests/unit/test_dispatcher_lock.py`

**Interfaces:**
- Produces: 模块级 `_PENDING_LOCK = threading.Lock()`；对 `_PENDING` 的读改写置于锁内。对外 `run_task_pipeline` 签名不变。

- [ ] **Step 1: 写失败测试**

```python
# alice_ws/tests/unit/test_dispatcher_lock.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.scheduler.dispatcher as d


def test_pending_lock_exists():
    assert hasattr(d, "_PENDING_LOCK")


def test_unsupported_all_no_pending(monkeypatch):
    # 全不支持 → 不应留下 pending（不依赖真机/脚本注册表的可执行项）
    spoken = []
    res = d.run_task_pipeline("飞到月球", llm=None, speak=spoken.append,
                              session_id="t1")
    assert "t1" not in d._PENDING
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_dispatcher_lock.py -v`
Expected: FAIL（`AttributeError: module has no attribute '_PENDING_LOCK'`）

- [ ] **Step 3: 改 `dispatcher.py`**

顶部 `import threading`；在 `_PENDING` 定义下加锁，并包裹读写：

```python
import threading  # 顶部新增

_PENDING: Dict[str, List[ScriptIntent]] = {}
_PENDING_LOCK = threading.Lock()
```

`run_task_pipeline` 中：

```python
    with _PENDING_LOCK:
        has_pending = session_id in _PENDING
    if has_pending:
        return _resolve_pending(instruction, speak, session_id, ctx)
```

混合分支写入：

```python
    with _PENDING_LOCK:
        _PENDING[session_id] = supported
```

`_resolve_pending` 中：

```python
    with _PENDING_LOCK:
        pending = _PENDING.pop(session_id, [])
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_dispatcher_lock.py -v`
Expected: PASS（2 passed）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/scheduler/dispatcher.py alice_ws/tests/unit/test_dispatcher_lock.py
git commit -m "feat(scheduler): guard _PENDING with a lock for concurrent access"
```

---

### Task 9: 拆分 `run_pipeline` 为可并发的三段（行为不变）

**Files:**
- Modify: `alice_ws/brain/integration/run_real.py`
- Test: `alice_ws/tests/unit/test_run_pipeline_split.py`

**Interfaces:**
- Produces:
  - `_classify_request(cfg) -> tuple[str, dict, "ConversationBuffer", float]` 返回 `(intent, shared, conv_buffer, t_start)`，其中 `intent ∈ {"chitchat","qa","task"}`（分类异常时回退 `"task"`）。
  - `_handle_conversation(intent, cfg, shared, conv_buffer, t_start) -> PipelineResult`（仅 chitchat/qa，内部即时回复并发 TTS）。
  - `_run_task_branch(cfg, shared, t_start) -> PipelineResult`（task；用模块级 `_TASK_LOCK` 串行化）。
  - `run_pipeline(cfg)` 改为：`intent,shared,buf,t0 = _classify_request(cfg)`；conv → `_handle_conversation(...)`；task → `_run_task_branch(...)`。对外行为与现状一致。
  - 模块级 `import threading` + `_TASK_LOCK = threading.Lock()`。

- [ ] **Step 1: 写失败测试（回归：行为不变）**

```python
# alice_ws/tests/unit/test_run_pipeline_split.py
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.integration.run_real as rr


def test_helpers_exist():
    assert hasattr(rr, "_classify_request")
    assert hasattr(rr, "_handle_conversation")
    assert hasattr(rr, "_run_task_branch")
    assert hasattr(rr, "_TASK_LOCK")
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_run_pipeline_split.py -v`
Expected: FAIL（helpers 不存在）

- [ ] **Step 3: 重构 `run_real.py`**

顶部确保 `import threading`，模块级加：

```python
_TASK_LOCK = threading.Lock()
```

把现有 `run_pipeline`（第 653-786 行）中"Step 1 初始化"到"对话前置分类/任务分支"的逻辑抽成三个函数。`_classify_request` 包含原第 671-732 行的初始化与分类（含 `shared["conv_scenario"]` 注入，见 Task 3d）：

```python
def _classify_request(cfg: RunConfig):
    load_dotenv()
    t_start = time.time()
    if cfg.bypass_vpn:
        setup_vpn_bypass(verbose=cfg.verbose)
    shared = _init_shared(cfg)

    conv_buffer = _get_conv_buffer()
    shared["conv_buffer"] = conv_buffer
    shared["conv_user_input"] = cfg.instruction
    from brain.config.env import get_scenario
    shared["conv_scenario"] = get_scenario()

    intent = "task"
    try:
        from brain.nodes.conv.classify_node import ClassifyNode
        classify_node = ClassifyNode()
        intent, _conf = classify_node.exec(classify_node.prep(shared))
    except Exception as e:
        if cfg.verbose:
            print(f"  [conv] Classification error: {e}, falling through to task")
        intent = "task"
    return intent, shared, conv_buffer, t_start
```

`_handle_conversation` 包含原第 734-753 行 conv 处理：

```python
def _handle_conversation(intent, cfg, shared, conv_buffer, t_start) -> PipelineResult:
    from brain.nodes.conv.chitchat_node import ChitchatNode
    from brain.nodes.conv.qa_node import QANode
    result = PipelineResult()
    conv_buffer.add("user", cfg.instruction)
    node = ChitchatNode() if intent == "chitchat" else QANode()
    response_text = node.exec(node.prep(shared))
    conv_buffer.add("robot", response_text or "")
    if response_text:
        tts_text = _clean_for_tts(response_text)
        _send_to_talk_server(tts_text)
    result.success = True
    result.total_elapsed = time.time() - t_start
    return result
```

`_run_task_branch` 包含原第 755-786 行 task 处理，并用 `_TASK_LOCK` 串行化：

```python
def _run_task_branch(cfg, shared, t_start) -> PipelineResult:
    result = PipelineResult()
    conv_buffer = shared.get("conv_buffer")
    if conv_buffer is not None:
        conv_buffer.add("user", cfg.instruction)
    t_plan = time.time()
    session_id = shared["current_instruction"].session_id
    with _TASK_LOCK:                     # 单 worker：同一时刻只跑一个任务
        pipe_result = run_task_pipeline(
            cfg.instruction,
            shared.get("ports", {}).get("llm"),
            speak=_send_to_talk_server,
            session_id=session_id,
            ctx={"shared": shared},
        )
    result.plan_elapsed = time.time() - t_plan
    result.success = pipe_result.status in ("executed", "awaiting_confirmation")
    result.total_elapsed = time.time() - t_start
    return result
```

`run_pipeline` 改为编排（保留原 verbose banner 可选）：

```python
def run_pipeline(cfg: RunConfig) -> PipelineResult:
    intent, shared, conv_buffer, t_start = _classify_request(cfg)
    if intent in ("chitchat", "qa"):
        return _handle_conversation(intent, cfg, shared, conv_buffer, t_start)
    return _run_task_branch(cfg, shared, t_start)
```

- [ ] **Step 4: 运行测试确认通过 + 全量回归**

Run: `cd alice_ws && python -m pytest tests/unit/test_run_pipeline_split.py tests/scheduler -v`
Expected: PASS（helpers 就位；scheduler 现有测试不回归）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/integration/run_real.py alice_ws/tests/unit/test_run_pipeline_split.py
git commit -m "refactor(integration): split run_pipeline into classify/conv/task helpers with task lock"
```

---

### Task 10: HTTP 服务并发解耦（ThreadingHTTPServer + 任务后台单 worker）

**Files:**
- Modify: `alice_ws/brain/integration/run_real.py`（`run_server` 内）
- Test: `alice_ws/tests/unit/test_server_concurrency.py`

**Interfaces:**
- Consumes: `_classify_request`、`_handle_conversation`、`_run_task_branch`（Task 9）。
- Produces: `run_server` 使用 `ThreadingHTTPServer`；模块级 `_TASK_POOL = ThreadPoolExecutor(max_workers=1)`。`do_POST`：先 `_classify_request`；conv → 调 `_handle_conversation` 同线程即时响应 200；task → `_TASK_POOL.submit(_run_task_branch, ...)` 后立即响应 202（不等任务完成）。

- [ ] **Step 1: 写失败测试（并发：任务执行中对话不被阻塞）**

```python
# alice_ws/tests/unit/test_server_concurrency.py
import sys, time, threading, json, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.integration.run_real as rr
from brain.integration.run_real import RunConfig, run_server


def _post(port, body):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/run",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with urllib.request.urlopen(req, timeout=10) as r:
        return r.status, json.loads(r.read().decode())


def test_conversation_not_blocked_by_task(monkeypatch):
    # 让 task 分支阻塞 3 秒；conv 分支立即返回
    started = threading.Event()
    def fake_task_branch(cfg, shared, t_start):
        started.set()
        time.sleep(3.0)
        from brain.scheduler.intent_schema import PipelineResult
        return PipelineResult(status="executed")
    def fake_classify(cfg):
        intent = "task" if "拿" in cfg.instruction else "chitchat"
        return intent, {"conv_buffer": None, "ports": {}}, None, time.time()
    def fake_conv(intent, cfg, shared, buf, t0):
        from brain.integration.run_real import PipelineResult
        r = PipelineResult(); r.success = True; r.total_elapsed = 0.0
        return r
    monkeypatch.setattr(rr, "_run_task_branch", fake_task_branch)
    monkeypatch.setattr(rr, "_classify_request", fake_classify)
    monkeypatch.setattr(rr, "_handle_conversation", fake_conv)

    port = 8731
    cfg = RunConfig(instruction="", dry_run=True, verbose=False)
    srv_thread = threading.Thread(
        target=run_server, args=(cfg,), kwargs={"port": port}, daemon=True)
    srv_thread.start()
    time.sleep(0.5)

    # 先发一个长任务
    status_t, _ = _post(port, {"instruction": "拿水给我"})
    assert status_t == 202                      # 立即返回，不等任务完成
    assert started.wait(timeout=2.0)            # 任务确已在后台开始

    # 任务还在后台跑（3s）时，对话必须秒回
    t0 = time.time()
    status_c, body_c = _post(port, {"instruction": "你好"})
    dt = time.time() - t0
    assert status_c == 200
    assert dt < 1.0                             # 未被任务阻塞
```

- [ ] **Step 2: 运行测试确认失败**

Run: `cd alice_ws && python -m pytest tests/unit/test_server_concurrency.py -v`
Expected: FAIL（当前单线程 `HTTPServer` + 同步执行 → 对话被任务阻塞 / 无 202）

- [ ] **Step 3: 改 `run_server`（`run_real.py`）**

顶部新增导入：

```python
from concurrent.futures import ThreadPoolExecutor
```

模块级新增（与 `_TASK_LOCK` 相邻）：

```python
_TASK_POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="brain-task")
```

`run_server` 内 import 行改为：

```python
    from http.server import ThreadingHTTPServer, BaseHTTPRequestHandler
```

`do_POST` 体中，把"构造 cfg → `run_pipeline` → 构造响应"替换为分流：

```python
            cfg = RunConfig(
                instruction=instruction,
                instruction_type=body.get("instruction_type", outer_cfg.instruction_type),
                session_id=body.get("session_id", f"api_{int(time.time())}"),
                robot_url=outer_cfg.robot_url,
                dry_run=body.get("dry_run", outer_cfg.dry_run),
                output_dir=outer_cfg.output_dir,
                poll_interval=outer_cfg.poll_interval,
                poll_timeout=outer_cfg.poll_timeout,
                verbose=outer_cfg.verbose,
                on_feedback=outer_cfg.on_feedback,
            )

            intent, shared, conv_buffer, t_start = _classify_request(cfg)

            if intent in ("chitchat", "qa"):
                # 对话：本请求线程内即时应答（ThreadingHTTPServer 保证并发）
                result = _handle_conversation(intent, cfg, shared, conv_buffer, t_start)
                self._json_response(200, {
                    "success": result.success,
                    "intent": intent,
                    "total_elapsed": round(result.total_elapsed, 3),
                })
                return

            # 任务：提交单 worker 后台执行，立即返回，不阻塞语音通道
            _TASK_POOL.submit(_run_task_branch, cfg, shared, t_start)
            self._json_response(202, {
                "success": True,
                "intent": "task",
                "status": "accepted",
                "message": "任务已接收，正在后台执行",
            })
            return
```

最后把构造 server 的行改为：

```python
    server = ThreadingHTTPServer((host, port), _Handler)
```

- [ ] **Step 4: 运行测试确认通过**

Run: `cd alice_ws && python -m pytest tests/unit/test_server_concurrency.py -v`
Expected: PASS（task 返回 202、对话在任务执行期间 `< 1s` 秒回）

- [ ] **Step 5: 提交**

```bash
git add alice_ws/brain/integration/run_real.py alice_ws/tests/unit/test_server_concurrency.py
git commit -m "feat(integration): ThreadingHTTPServer + background task worker so voice Q&A stays responsive during tasks"
```

---

### Task 11: 依赖与场景文档

**Files:**
- Modify: `alice_ws/requirements.txt`（若存在；否则在 `alice_ws/` 下创建/追加依赖说明）
- Modify: `hhs_brain/README.md`（补充语音升级与场景开关说明）

**Interfaces:** 无代码接口；记录依赖与运行方式。

- [ ] **Step 1: 记录依赖**

确认/追加依赖（向量检索与 YAML）：

```
sentence-transformers>=2.2
pyyaml>=6.0
```

Run 检查是否已装：`cd alice_ws && python -c "import yaml; print('yaml ok')"`

- [ ] **Step 2: 更新 README**

在 `hhs_brain/README.md` 增补一节"朱丽叶语音升级"，写明：
- 人设单一真相源 `alice_ws/brain/conversation/persona.py`，改人设改这里。
- 知识库 `alice_ws/brain/knowledge/juliet_kb.yaml`，改口径加条目即可。
- 场景切换：`export JULIET_SCENARIO=waic`（默认 `home`）。
- 语音问答在任务执行期间仍即时应答；任务后台单 worker 串行，不被对话打断。
- 部署只启动链路 B（`asr_bridge_node` + `talk_server`），不启动火山 `chat_node`。

- [ ] **Step 3: 全量测试回归**

Run: `cd alice_ws && python -m pytest tests/unit -v`
Expected: PASS（本计划新增测试全绿）

- [ ] **Step 4: 提交**

```bash
git add alice_ws/requirements.txt hhs_brain/README.md
git commit -m "docs: document Juliet voice upgrade deps and JULIET_SCENARIO switch"
```

---

## Self-Review

**Spec coverage:**
- 统一人设 → Task 2（persona）+ Task 3（接入三处 + 场景注入）。✓
- 知识库混合（高频进提示词 / 长尾 RAG）→ 高频在 Task 2 的 PERSONA_QA/CAPABILITY_QA；长尾 Task 4（yaml）+ Task 5（向量检索）+ Task 6（knowledge_query 接入）。✓
- 并发解耦 → Task 7（buffer 锁）+ Task 8（_PENDING 锁）+ Task 9（拆分 + _TASK_LOCK）+ Task 10（ThreadingHTTPServer + 后台单 worker）。✓
- 场景切换 `JULIET_SCENARIO` → Task 1 + 注入 Task 3d/9 + 过滤 Task 5/6。✓
- embedding 本地 bge + 关键词降级 → Task 5。✓
- 范围边界（不打断任务、单 worker 排队、停用链路 A）→ Task 9 `_TASK_LOCK`、Task 10 单 worker pool、Task 11 README。✓

**Placeholder scan:** 无 TBD/TODO；每个代码步骤含完整代码。✓

**Type consistency:**
- `build_chitchat_prompt(scenario)`/`build_qa_prompt(scenario)` 在 Task 2 定义，Task 3 一致调用。✓
- `ChitchatNode.prep` 4 元组 / `QANode.prep` 5 元组，exec 解包一致（Task 3）。✓
- `get_juliet_kb().search(query, k, scenario)` 在 Task 5 定义，Task 6 一致调用。✓
- `_classify_request/_handle_conversation/_run_task_branch/_TASK_LOCK/_TASK_POOL` 在 Task 9/10 定义与使用一致。✓

**Scope:** 单一实现计划，聚焦语音升级三件事，未越界到任务级打断/重规划。✓
