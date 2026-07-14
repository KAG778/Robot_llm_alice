import sys
import threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.knowledge.juliet_vector_kb import JulietVectorKB, get_juliet_kb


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


def test_get_juliet_kb_singleton_identity():
    """8 concurrent threads must all get the exact same object (double-checked lock)."""
    import brain.knowledge.juliet_vector_kb as _mod
    # Reset singleton so the test exercises the construction path
    original = _mod._SINGLETON
    _mod._SINGLETON = None
    results = []
    barrier = threading.Barrier(8)

    def _worker():
        barrier.wait()  # all threads race together
        results.append(get_juliet_kb())

    threads = [threading.Thread(target=_worker) for _ in range(8)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()

    # Restore original singleton value (avoid polluting other tests)
    _mod._SINGLETON = original

    assert len(results) == 8
    first = results[0]
    assert all(r is first for r in results), "get_juliet_kb() returned different objects"
