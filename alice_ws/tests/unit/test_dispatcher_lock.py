import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.scheduler.dispatcher as d


def test_pending_lock_exists():
    assert hasattr(d, "_PENDING_LOCK")


def test_unsupported_all_no_pending(monkeypatch):
    # 全不支持 → 不应留下 pending（不依赖真机/脚本注册表的可执行项）
    monkeypatch.setattr(d, "SCRIPT_REGISTRY", {})
    spoken = []
    res = d.run_task_pipeline("飞到月球", llm=None, speak=spoken.append,
                              session_id="t1")
    assert "t1" not in d._PENDING
