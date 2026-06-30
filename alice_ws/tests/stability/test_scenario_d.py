from tests.stability.fakes import FakeLlmPort, chat_result, tool_call
from tests.stability.metrics import MetricsCollector
from tests.stability.scenarios import d as scenario_d


def _classify(intent):
    return chat_result(tool_calls=[tool_call("classify_intent", {"intent_type": intent, "confidence": 0.9})])

def _reply(txt):
    return chat_result(content=txt)


def test_chitchat_round_clean_tts_and_classify_contract():
    # 序列: classify(chitchat) -> chitchat reply
    llm = FakeLlmPort([_classify("chitchat"), _reply("我在呢，您说。")])
    mc = MetricsCollector()
    scenario_d.run(llm, sessions=1, turns=1, collector=mc,
                   script_override=[("chitchat", "你好朱丽叶", None)])
    r0 = mc.records[0]   # classify
    assert r0.call_site == "classify"
    assert r0.contract_ok is True
    r1 = mc.records[1]   # chitchat
    assert r1.call_site == "chitchat"
    assert r1.tts_violations == []


def test_persona_quality_keyword_match():
    # qa: "你是谁做的" 期望含 "浩海星空"；mcp=None → QANode 走 _llm_only_answer
    llm = FakeLlmPort([_classify("qa"),
                       _reply("我是浩海星空做的。")])
    mc = MetricsCollector()
    scenario_d.run(llm, sessions=1, turns=1, collector=mc,
                   script_override=[("qa", "你是谁做的", ["浩海星空"])])
    qa_rec = [r for r in mc.records if r.call_site == "qa"][0]
    assert qa_rec.quality_ok is True


def test_memory_round_records_quality():
    # 轮1 chitchat 记信息，轮2 chitchat_memory 应"记住"
    seq = [_classify("chitchat"), _reply("好的，我记下了。"),
           _classify("chitchat"), _reply("您是小明呀。")]
    llm = FakeLlmPort(seq)
    mc = MetricsCollector()
    scenario_d.run(llm, sessions=1, turns=2, collector=mc,
                   script_override=[("chitchat", "我叫小明", None),
                                    ("chitchat_memory", "我叫什么名字", ["小明"])])
    mem = [r for r in mc.records if r.call_site == "chitchat_memory"][0]
    assert mem.quality_ok is True
