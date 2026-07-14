from brain.scheduler.intent_extractor import extract_intents
from brain.scheduler.intent_schema import ScriptIntentType


def test_fallback_patrol():
    plan = extract_intents("去前台那边巡检一下", llm=None)
    assert [i.type for i in plan.intents] == [ScriptIntentType.PATROL]


def test_fallback_fetch_with_object():
    plan = extract_intents("帮我把水杯拿过来", llm=None)
    assert plan.intents[0].type == ScriptIntentType.FETCH_DELIVER
    assert plan.intents[0].args.get("object") == "水杯"


def test_fallback_unsupported():
    plan = extract_intents("把灯打开", llm=None)
    assert plan.intents[0].type == ScriptIntentType.UNSUPPORTED


def test_fallback_mixed_order_preserved():
    plan = extract_intents("先去巡检，然后把螺丝刀拿来", llm=None)
    types = [i.type for i in plan.intents]
    assert types == [ScriptIntentType.PATROL, ScriptIntentType.FETCH_DELIVER]
    assert plan.intents[0].seq == 0 and plan.intents[1].seq == 1
    assert plan.intents[1].args.get("object") == "螺丝刀"
