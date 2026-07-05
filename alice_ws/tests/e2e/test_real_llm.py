"""端到端测试：接入真实本地 4B 模型，验证脚本调度和自由对话。

要求：本机 http://127.0.0.1:8000/v1/chat/completions 有 vLLM/Qwen 服务在线。
运行：pytest tests/e2e/test_real_llm.py -v -s
"""
from __future__ import annotations

import pytest
import urllib.request

from brain.llm.qwen_client import QwenChatClient, QwenConfig
from brain.llm.ports import ChatMessage
from brain.nodes.conv.classify_node import ClassifyNode
from brain.nodes.conv.chitchat_node import ChitchatNode
from brain.nodes.conv.qa_node import QANode
from brain.conversation.buffer import ConversationBuffer
from brain.scheduler.dispatcher import run_task_pipeline

# ── 配置 ──────────────────────────────────────────────────────────────

LOCAL_4B_URL = "http://127.0.0.1:8000/v1/chat/completions"
LOCAL_4B_MODEL = "qwen-local"


@pytest.fixture(scope="module")
def llm():
    """创建真实 LLM 客户端并检查服务可用。"""
    import json
    try:
        payload = json.dumps({
            "model": LOCAL_4B_MODEL,
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 5,
        }).encode()
        req = urllib.request.Request(
            LOCAL_4B_URL, data=payload, method="POST",
            headers={"Content-Type": "application/json"},
        )
        handler = urllib.request.ProxyHandler({})
        opener = urllib.request.build_opener(handler)
        opener.open(req, timeout=10)
    except Exception as e:
        pytest.skip(f"本地 4B 模型服务不可达: {LOCAL_4B_URL} ({e})")

    return QwenChatClient(QwenConfig(
        api_key="local-no-key-needed",
        model=LOCAL_4B_MODEL,
        base_url=LOCAL_4B_URL,
        timeout_s=60.0,
        no_proxy=True,
        max_retries=1,
    ))


# ══════════════════════════════════════════════════════════════════════
#  Part 1: 意图分类 (ClassifyNode)
# ══════════════════════════════════════════════════════════════════════

class TestClassify:
    """测试 ClassifyNode 对真实 LLM 的分类能力。"""

    @pytest.mark.parametrize("text,expected", [
        ("你好呀", "chitchat"),
        ("今天心情不错", "chitchat"),
        ("哈哈哈有意思", "chitchat"),
    ])
    def test_chitchat_classified(self, llm, text, expected):
        shared = {"conv_user_input": text, "ports": {"llm": llm}, "conv_buffer": None}
        node = ClassifyNode()
        intent, conf = node.exec(node.prep(shared))
        print(f"  输入: {text!r} → 分类: {intent} (置信度: {conf:.2f})")
        assert intent == expected

    @pytest.mark.parametrize("text,expected", [
        ("帮我搜索一下量子计算", "qa"),
        ("什么是机器学习", "qa"),
        ("浩海星空是哪家公司", "qa"),
    ])
    def test_qa_classified(self, llm, text, expected):
        shared = {"conv_user_input": text, "ports": {"llm": llm}, "conv_buffer": None}
        node = ClassifyNode()
        intent, conf = node.exec(node.prep(shared))
        print(f"  输入: {text!r} → 分类: {intent} (置信度: {conf:.2f})")
        assert intent == expected

    @pytest.mark.parametrize("text,expected", [
        ("去厨房拿杯水", "task"),
        ("帮我巡检一下", "task"),
        ("把桌子上的书拿过来", "task"),
    ])
    def test_task_classified(self, llm, text, expected):
        shared = {"conv_user_input": text, "ports": {"llm": llm}, "conv_buffer": None}
        node = ClassifyNode()
        intent, conf = node.exec(node.prep(shared))
        print(f"  输入: {text!r} → 分类: {intent} (置信度: {conf:.2f})")
        assert intent == expected


# ══════════════════════════════════════════════════════════════════════
#  Part 2: 自由对话 (ChitchatNode / QANode)
# ══════════════════════════════════════════════════════════════════════

class TestChitchat:
    """测试 ChitchatNode 真实 LLM 回复质量。"""

    def test_greeting_reply(self, llm):
        shared = {"conv_user_input": "你好呀朱丽叶", "ports": {"llm": llm},
                  "conv_buffer": None, "conv_scenario": "home"}
        node = ChitchatNode()
        reply = node.exec(node.prep(shared))
        print(f"  回复: {reply}")
        assert reply and len(reply) > 0
        assert len(reply) < 200  # 人设要求简短

    def test_multi_turn_memory(self, llm):
        buf = ConversationBuffer()
        buf.add("user", "我叫小明")
        shared = {"conv_user_input": "我叫小明", "ports": {"llm": llm},
                  "conv_buffer": buf, "conv_scenario": "home"}
        node = ChitchatNode()
        r1 = node.exec(node.prep(shared))
        buf.add("robot", r1)
        print(f"  轮1回复: {r1}")

        buf.add("user", "我叫什么名字？")
        shared2 = {"conv_user_input": "我叫什么名字？", "ports": {"llm": llm},
                   "conv_buffer": buf, "conv_scenario": "home"}
        r2 = node.exec(node.prep(shared2))
        print(f"  轮2回复: {r2}")
        assert "小明" in r2

    def test_waic_scenario(self, llm):
        shared = {"conv_user_input": "你好，介绍一下自己", "ports": {"llm": llm},
                  "conv_buffer": None, "conv_scenario": "waic"}
        node = ChitchatNode()
        reply = node.exec(node.prep(shared))
        print(f"  WAIC场景回复: {reply}")
        assert reply and len(reply) > 0


class TestQA:
    """测试 QANode 真实 LLM 回复（无 MCP，纯 LLM 模式）。"""

    def test_general_question(self, llm):
        shared = {"conv_user_input": "什么是人工智能", "ports": {"llm": llm, "mcp": None},
                  "conv_buffer": None, "conv_scenario": "home"}
        node = QANode()
        reply = node.exec(node.prep(shared))
        print(f"  回复: {reply}")
        assert reply and len(reply) > 10

    def test_capability_question(self, llm):
        shared = {"conv_user_input": "你能做什么", "ports": {"llm": llm, "mcp": None},
                  "conv_buffer": None, "conv_scenario": "home"}
        node = QANode()
        reply = node.exec(node.prep(shared))
        print(f"  回复: {reply}")
        assert reply and len(reply) > 5


# ══════════════════════════════════════════════════════════════════════
#  Part 3: 脚本调度 (Dispatcher with real LLM)
# ══════════════════════════════════════════════════════════════════════

class TestDispatcherRealLLM:
    """测试完整调度流水线：真实 LLM 意图抽取 → 脚本执行。"""

    def test_patrol_command(self, llm):
        said = []
        r = run_task_pipeline("帮我巡检一下", llm=llm, speak=lambda t: said.append(t),
                              session_id="e2e-patrol")
        print(f"  状态: {r.status}, 已执行: {r.executed}")
        assert r.status == "executed"
        assert any(e["name"] == "auto_patrol" for e in r.executed)

    def test_fetch_deliver_command(self, llm):
        said = []
        r = run_task_pipeline("把水杯拿过来", llm=llm, speak=lambda t: said.append(t),
                              session_id="e2e-fetch")
        print(f"  状态: {r.status}, 已执行: {r.executed}")
        assert r.status == "executed"
        assert any(e["name"] == "auto_fetch_deliver" for e in r.executed)

    def test_combined_patrol_and_fetch(self, llm):
        said = []
        r = run_task_pipeline("先巡检一圈，然后把水杯拿来", llm=llm,
                              speak=lambda t: said.append(t),
                              session_id="e2e-combined")
        print(f"  状态: {r.status}, 已执行: {r.executed}")
        assert r.status == "executed"
        names = [e["name"] for e in r.executed]
        assert "auto_patrol" in names
        assert "auto_fetch_deliver" in names

    def test_unsupported_command(self, llm):
        said = []
        r = run_task_pipeline("帮我把灯打开", llm=llm, speak=lambda t: said.append(t),
                              session_id="e2e-unsup")
        print(f"  状态: {r.status}, 消息: {r.message}")
        assert r.status in ("unsupported_all", "executed")
        if r.status == "unsupported_all":
            assert said and "无法" in said[0] or "暂时" in said[0]

    def test_mixed_supported_unsupported(self, llm):
        said = []
        r = run_task_pipeline("先巡检，再帮我开灯", llm=llm,
                              speak=lambda t: said.append(t),
                              session_id="e2e-mixed")
        print(f"  状态: {r.status}, 消息: {r.message}")
        # 混合情况应该 awaiting_confirmation 或 executed（如果 LLM 只提取了支持的）
        assert r.status in ("awaiting_confirmation", "executed")
