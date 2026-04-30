import pytest
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode
from brain.schemas.instruction import Instruction
import time


def test_entity_linker():
    node = EntityLinkerNode()
    shared = {
        "current_instruction": Instruction(
            type="text",
            content="拿那个蓝色盒子",
            timestamp=time.time(),
            session_id="test"
        ),
        "Session_Context": {}
    }

    prep_res = node.prep(shared)
    exec_res = node.exec(prep_res)
    action = node.post(shared, prep_res, exec_res)

    assert "蓝色_盒子" in exec_res["target"]
    assert shared["Session_Context"]["current_entities"]["target"] == "蓝色_盒子"


def test_intent_refiner():
    node = IntentRefinerNode()
    shared = {
        "current_instruction": Instruction(
            type="text",
            content="拿蓝色盒子给我",
            timestamp=time.time(),
            session_id="test"
        ),
        "Session_Context": {
            "current_entities": {"target": "蓝色_盒子"}
        }
    }

    prep_res = node.prep(shared)
    exec_res = node.exec(prep_res)
    action = node.post(shared, prep_res, exec_res)

    assert exec_res.intent_type == "fetch_object"
    assert exec_res.slots["target"] == "蓝色_盒子"
    assert not exec_res.needs_clarification
    assert len(shared["audit_log"]) == 1
