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
