from tests.stability.fakes import FakeLlmPort, chat_result
from tests.stability.metrics import MetricsCollector
from tests.stability.scenarios import a as scenario_a


def _fetch_json(obj):
    return chat_result(content='{"intents":[{"type":"fetch_deliver","object":"%s","raw":"x"}]}' % obj)

def _patrol_json():
    return chat_result(content='{"intents":[{"type":"patrol","raw":"x"}]}')


def test_patrol_round_records_executed_and_clean_tts():
    # 第1次 chat=契约校验(patrol json)，第2次=run_task_pipeline 内 extract_intents
    llm = FakeLlmPort([_patrol_json(), _patrol_json()])
    mc = MetricsCollector()
    scenario_a.run(llm, rounds=1, collector=mc, cases_override=[("patrol", "去巡检一圈", None)])
    rec = mc.records[0]
    assert rec.scenario == "a"
    assert rec.contract_ok is True
    assert rec.status == "executed"
    assert rec.degraded is None
    assert rec.tts_violations == []           # "巡检任务已开启..." ≤20字/句
    assert any("巡检" in t for t in rec.tts_texts)


def test_fetch_round_records_object_and_executed():
    llm = FakeLlmPort([_fetch_json("冰可乐"), _fetch_json("冰可乐")])
    mc = MetricsCollector()
    scenario_a.run(llm, rounds=1, collector=mc,
                   cases_override=[("fetch_deliver", "给我拿瓶冰可乐", "冰可乐")])
    rec = mc.records[0]
    assert rec.contract_ok is True
    assert rec.status == "executed"
    assert any("冰可乐" in t for t in rec.tts_texts)


def test_malformed_json_marks_fallback_degradation():
    # 契约返回畸形 JSON，但 pipeline 内第2次返回合法 → 端到端 executed → 推断 fallback
    llm = FakeLlmPort([chat_result(content="not json{{"),
                       _patrol_json()])
    mc = MetricsCollector()
    scenario_a.run(llm, rounds=1, collector=mc, cases_override=[("patrol", "去巡检", None)])
    rec = mc.records[0]
    assert rec.contract_ok is False
    assert rec.degraded == "keyword_fallback"


def test_exception_does_not_crash_run():
    class Boom(FakeLlmPort):
        def chat(self, *a, **k):
            raise RuntimeError("model down")
    mc = MetricsCollector()
    scenario_a.run(Boom([]), rounds=1, collector=mc,
                   cases_override=[("patrol", "去巡检", None)])
    rec = mc.records[0]
    assert rec.exception is not None
    assert "model down" in rec.exception
