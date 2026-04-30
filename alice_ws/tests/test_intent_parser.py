# tests/test_intent_parser.py
"""Tests for L0 IntentParserNode"""
import time
import pytest
from brain.schemas.instruction import Instruction
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.nodes.l0.intent_parser import IntentParserNode


class TestIntentParserNode:
    """Test cases for IntentParserNode"""

    def test_fallback_parse_without_llm(self):
        """Test fallback parsing when no LLM is available"""
        node = IntentParserNode()
        instruction = Instruction(
            type="voice",
            content="去桌子上拿红色盒子给我",
            timestamp=time.time(),
            session_id="test-session"
        )
        shared = {
            "current_instruction": instruction,
            "ports": {}  # No LLM
        }

        # Run node
        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)
        node.post(shared, prep_res, exec_res)

        # Verify result
        assert exec_res is not None
        assert isinstance(exec_res, AbstractIntentSequence)
        assert exec_res.raw_input == "去桌子上拿红色盒子给我"
        assert len(exec_res.intents) == 1
        assert exec_res.parse_confidence == 0.3  # Fallback confidence

    def test_fallback_parse_returns_locate_type(self):
        """Test that fallback returns LOCATE type"""
        node = IntentParserNode()
        instruction = Instruction(
            type="voice",
            content="帮我找一下钥匙",
            timestamp=time.time(),
            session_id="test-session"
        )
        shared = {
            "current_instruction": instruction,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert exec_res.intents[0].type == IntentType.LOCATE
        assert exec_res.intents[0].verb == "处理"

    def test_none_instruction_returns_none(self):
        """Test that None instruction returns None"""
        node = IntentParserNode()
        shared = {
            "current_instruction": None,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert exec_res is None

    def test_post_stores_result_in_shared(self):
        """Test that post() stores result in shared state"""
        node = IntentParserNode()
        instruction = Instruction(
            type="voice",
            content="停",
            timestamp=time.time(),
            session_id="test-session"
        )
        shared = {
            "current_instruction": instruction,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)
        result = node.post(shared, prep_res, exec_res)

        assert "abstract_intent_sequence" in shared
        assert shared["abstract_intent_sequence"] == exec_res
        assert result == "default"
