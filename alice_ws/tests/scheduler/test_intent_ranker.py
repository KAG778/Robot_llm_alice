from brain.scheduler.intent_ranker import rank, load_priority
from brain.scheduler.intent_schema import (
    IntentPlan, ScriptIntent, ScriptIntentType,
)


def _plan(*types):
    return IntentPlan(
        raw_input="x",
        intents=[ScriptIntent(seq=i, type=t, raw="") for i, t in enumerate(types)],
    )


def test_same_priority_stable():
    plan = _plan(ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL)
    pr = {"patrol": 10, "fetch_deliver": 10, "unsupported": 99}
    out = rank(plan, pr)
    # 同级保持用户语序
    assert [i.type for i in out.intents] == [
        ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL,
    ]


def test_cross_priority_sorted():
    plan = _plan(ScriptIntentType.FETCH_DELIVER, ScriptIntentType.PATROL)
    pr = {"patrol": 5, "fetch_deliver": 10, "unsupported": 99}
    out = rank(plan, pr)
    assert [i.type for i in out.intents][0] == ScriptIntentType.PATROL


def test_load_priority_has_keys():
    pr = load_priority()
    assert "patrol" in pr and "fetch_deliver" in pr
