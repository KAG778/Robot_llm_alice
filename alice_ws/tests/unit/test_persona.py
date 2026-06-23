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
