import pytest

from brain.scheduler import dispatcher
from brain.scheduler.dispatcher import run_task_pipeline


@pytest.fixture(autouse=True)
def _clear_pending():
    dispatcher._PENDING.clear()
    yield
    dispatcher._PENDING.clear()


def _spy():
    said = []
    return said, (lambda t: said.append(t))


def test_all_supported_executes(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("先巡检，然后把水杯拿来", llm=None, speak=speak,
                          session_id="s1")
    assert r.status == "executed"
    names = [e["name"] for e in r.executed]
    assert names == ["auto_patrol", "auto_fetch_deliver"]


def test_all_unsupported_speaks(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("把灯打开", llm=None, speak=speak, session_id="s2")
    assert r.status == "unsupported_all"
    assert said and "无法" in said[0]
    assert r.executed == []


def test_mixed_awaits_confirmation(monkeypatch):
    said, speak = _spy()
    r = run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak,
                          session_id="s3")
    assert r.status == "awaiting_confirmation"
    assert said  # 已发起二次沟通
    assert "s3" in dispatcher._PENDING


def test_confirm_executes_pending(monkeypatch):
    said, speak = _spy()
    run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak, session_id="s4")
    r2 = run_task_pipeline("可以", llm=None, speak=speak, session_id="s4")
    assert r2.status == "executed"
    assert [e["name"] for e in r2.executed] == ["auto_patrol"]
    assert "s4" not in dispatcher._PENDING


def test_deny_cancels_pending(monkeypatch):
    said, speak = _spy()
    run_task_pipeline("先巡检，再把灯打开", llm=None, speak=speak, session_id="s5")
    r2 = run_task_pipeline("算了不用了", llm=None, speak=speak, session_id="s5")
    assert r2.status == "cancelled"
    assert "s5" not in dispatcher._PENDING


def test_empty_input():
    said, speak = _spy()
    r = run_task_pipeline("", llm=None, speak=speak, session_id="s6")
    assert r.status == "empty"
