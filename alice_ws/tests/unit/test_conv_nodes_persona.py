import sys
from pathlib import Path
_alice_ws = Path(__file__).parent.parent.parent
sys.path.insert(0, str(_alice_ws))
sys.path.insert(0, str(_alice_ws / "PocketFlow"))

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
    assert "20个字" in SYSTEM_PROMPT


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
