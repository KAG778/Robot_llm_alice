from tests.stability.metrics import RoundRecord, MetricsCollector, percentile


def test_percentile_basic():
    assert percentile([1, 2, 3, 4, 5], 50) == 3
    assert percentile([1, 2, 3, 4, 5], 95) == 5
    assert percentile([], 50) == 0.0


def test_record_writes_to_event_log(tmp_path):
    persist = tmp_path / "stab.jsonl"
    mc = MetricsCollector(persist_path=str(persist))
    rec = RoundRecord(scenario="a", round=0, session_id="s1",
                      call_site="intent_extract", instruction="去巡检",
                      elapsed_ms=100.0, contract_ok=True, status="executed")
    seq = mc.record(rec)
    assert seq == 1
    assert mc.records[-1] == rec
    assert persist.exists()
    line = persist.read_text(encoding="utf-8").strip().split("\n")[-1]
    assert '"scenario": "a"' in line
    assert '"call_site": "intent_extract"' in line


def test_summary_aggregates_by_scenario():
    mc = MetricsCollector()
    mc.record(RoundRecord(scenario="a", round=0, session_id="s", call_site="intent_extract",
                          elapsed_ms=100, contract_ok=True, status="executed"))
    mc.record(RoundRecord(scenario="a", round=1, session_id="s", call_site="intent_extract",
                          elapsed_ms=200, contract_ok=False, status="executed",
                          degraded="keyword_fallback", tts_violations=["markdown"]))
    s = mc.summary()
    a = s["a"]["intent_extract"]
    assert a["count"] == 2
    assert a["contract_ok_rate"] == 0.5
    assert a["degraded_rate"] == 0.5
    assert a["tts_violation_rate"] == 0.5
    assert a["p50_ms"] == 100
    assert a["p95_ms"] == 200
    assert a["max_ms"] == 200
