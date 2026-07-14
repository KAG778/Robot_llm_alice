from brain.scheduler.scripts.auto_patrol import auto_patrol
from brain.scheduler.scripts.auto_fetch_deliver import auto_fetch_deliver
from brain.scheduler.scripts.registry import SCRIPT_REGISTRY
from brain.scheduler.intent_schema import ScriptIntentType


def test_auto_patrol_ok():
    r = auto_patrol(ctx={})
    assert r.ok is True and r.name == "auto_patrol"


def test_fetch_deliver_ok():
    r = auto_fetch_deliver("水杯", ctx={})
    assert r.ok is True
    assert "水杯" in r.detail


def test_fetch_deliver_missing_object():
    r = auto_fetch_deliver("", ctx={})
    assert r.ok is False


def test_registry_specs():
    assert SCRIPT_REGISTRY[ScriptIntentType.PATROL].required_args == []
    assert SCRIPT_REGISTRY[ScriptIntentType.FETCH_DELIVER].required_args == ["object"]
