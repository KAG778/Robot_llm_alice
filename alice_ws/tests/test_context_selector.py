# tests/test_context_selector.py
"""Tests for L0.5 ContextSelectorNode"""
import pytest
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.schemas.context_selection import ContextSelection
from brain.nodes.l0.context_selector import ContextSelectorNode


class TestContextSelectorNode:
    """Test cases for ContextSelectorNode"""

    def test_fallback_select_for_locate_intent(self):
        """Test fallback selection for LOCATE intent type"""
        node = ContextSelectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="找红色盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.LOCATE, verb="找", args={"object": "红色盒子"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {}  # No LLM
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert isinstance(exec_res, ContextSelection)
        assert "semantic_rag" in exec_res.selected_rags
        assert "vlm_object_search" in exec_res.selected_perceptions

    def test_fallback_select_for_grasp_intent(self):
        """Test fallback selection for GRASP intent type"""
        node = ContextSelectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="抓住盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.GRASP, verb="抓", args={"object": "盒子"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert "ontology_rag" in exec_res.selected_rags
        assert "gripper_feedback" in exec_res.selected_perceptions

    def test_fallback_select_for_move_intent(self):
        """Test fallback selection for MOVE intent type"""
        node = ContextSelectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="去桌子那边",
            intents=[
                AbstractIntent(seq=1, type=IntentType.MOVE, verb="去", args={"location": "桌子"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert "navigation_safety" in exec_res.selected_perceptions

    def test_empty_intent_sequence_returns_empty_selection(self):
        """Test that empty intent sequence returns empty selection"""
        node = ContextSelectorNode()
        shared = {
            "abstract_intent_sequence": None,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert isinstance(exec_res, ContextSelection)
        assert exec_res.selected_rags == []
        assert exec_res.selected_perceptions == []

    def test_post_stores_result_in_shared(self):
        """Test that post() stores result in shared state"""
        node = ContextSelectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="test",
            intents=[AbstractIntent(seq=1, type=IntentType.LOCATE, verb="test", args={})],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)
        result = node.post(shared, prep_res, exec_res)

        assert "context_selection" in shared
        assert shared["context_selection"] == exec_res
        assert result == "default"
