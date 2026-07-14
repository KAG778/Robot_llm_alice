from brain.scheduler import dispatcher
from tests.stability.fakes import FakeLlmPort, chat_result
from tests.stability.metrics import MetricsCollector
from tests.stability.scenarios import b as scenario_b


def _multi_json():
    return chat_result(content='{"intents":[{"type":"patrol","raw":"去巡检"},'
                              '{"type":"fetch_deliver","object":"可乐","raw":"拿可乐"}]}')

def _mixed_json():
    return chat_result(content='{"intents":[{"type":"patrol","raw":"去巡检"},'
                              '{"type":"unsupported","raw":"拖地"}]}')

def _slotless_json():
    return chat_result(content='{"intents":[{"type":"fetch_deliver","object":"","raw":"拿一下"}]}')


def test_session_runs_three_segments(monkeypatch):
    monkeypatch.setattr(dispatcher, "_PENDING", {})
    # chat 消耗顺序: multi(1) -> mixed(1) -> confirm(0,走_pending) -> slotless(1) = 3 chats
    llm = FakeLlmPort([_multi_json(), _mixed_json(), _slotless_json()])
    mc = MetricsCollector()
    scenario_b.run(llm, sessions=1, collector=mc)
    statuses = [r.status for r in mc.records]
    assert "executed" in statuses
    assert "awaiting_confirmation" in statuses


def test_pending_isolated_across_sessions(monkeypatch):
    monkeypatch.setattr(dispatcher, "_PENDING", {})
    llm = FakeLlmPort([_mixed_json(), _mixed_json()])
    mc = MetricsCollector()
    scenario_b.run(llm, sessions=2, collector=mc, segment_override=("mixed",))
    assert len([r for r in mc.records if r.status == "awaiting_confirmation"]) == 2


def test_slot_missing_marked(monkeypatch):
    monkeypatch.setattr(dispatcher, "_PENDING", {})
    llm = FakeLlmPort([_slotless_json()])
    mc = MetricsCollector()
    scenario_b.run(llm, sessions=1, collector=mc, segment_override=("slotless",))
    rec = mc.records[0]
    assert rec.degraded == "slot_missing"
    assert rec.exception is None
