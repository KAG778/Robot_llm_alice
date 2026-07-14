from brain.scheduler.intent_schema import (
    ScriptIntentType, ScriptIntent, IntentPlan, PipelineResult,
)


def test_script_intent_defaults():
    si = ScriptIntent(seq=0, type=ScriptIntentType.PATROL, raw="去巡检")
    assert si.args == {}
    assert si.type == ScriptIntentType.PATROL


def test_fetch_intent_carries_object():
    si = ScriptIntent(
        seq=1, type=ScriptIntentType.FETCH_DELIVER,
        args={"object": "水杯"}, raw="把水杯拿来",
    )
    assert si.args["object"] == "水杯"


def test_intent_plan_and_result():
    plan = IntentPlan(raw_input="去巡检", intents=[
        ScriptIntent(seq=0, type=ScriptIntentType.PATROL, raw="去巡检"),
    ])
    assert len(plan.intents) == 1
    res = PipelineResult(status="executed", message="ok")
    assert res.executed == [] and res.unsupported == []
