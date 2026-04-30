# tests/test_world_context_injector.py
"""Tests for L0.5 WorldContextInjectorNode and confidence trigger mechanism"""
import pytest
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.schemas.context_selection import AlignedIntentSequence, ContextSelection
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode
from brain.config.perception_library import calc_confidence_and_trigger


class TestConfidenceTrigger:
    """测试置信度触发机制"""

    def test_high_confidence_complete_args(self):
        """高置信度：规则覆盖 + 参数完整 → 不触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={"object": "红色盒子"}
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence == 1.0
        assert "gripper_feedback" in perceptions
        assert "vlm_object_search" in perceptions
        assert need_llm is False

    def test_low_confidence_missing_args(self):
        """低置信度：参数缺失 → 触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={}  # 缺少 object 参数
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence <= 0.7  # 1.0 - 0.3 = 0.7
        assert need_llm is True

    def test_trigger_special_keywords(self):
        """特殊关键词触发 LLM"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.GRASP,
            verb="拿起",
            args={"object": "易碎的玻璃杯"}  # 包含 "易碎"
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert need_llm is True  # 特殊关键词触发

    def test_wait_intent_high_confidence(self):
        """等待类意图：无必需参数，高置信度"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.WAIT,
            verb="等待",
            args={"condition": "门打开"}
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        # 等待类在 INDEX 中，required_args 为空，所以高置信度
        assert confidence == 1.0
        assert need_llm is False

    def test_locate_intent_with_object(self):
        """定位类意图：有 object 参数"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.LOCATE,
            verb="找到",
            args={"object": "红色盒子"}
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence == 1.0
        assert "vlm_object_search" in perceptions
        assert need_llm is False

    def test_move_intent_missing_location(self):
        """移动类意图：缺少 location 参数"""
        intent = AbstractIntent(
            seq=1,
            type=IntentType.MOVE,
            verb="移动",
            args={}  # 缺少 location
        )
        confidence, perceptions, need_llm = calc_confidence_and_trigger(intent)

        assert confidence < 1.0
        assert need_llm is True


class TestWorldContextInjectorNode:
    """Test cases for WorldContextInjectorNode"""

    def test_extract_entities_from_intents(self):
        """Test entity extraction from intent args"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="去桌子上拿红色盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.LOCATE, verb="找", args={"object": "红色盒子", "location": "桌子"}),
                AbstractIntent(seq=2, type=IntentType.GRASP, verb="拿", args={"object": "红色盒子"})
            ],
            parse_confidence=0.9
        )

        entities = node._extract_entities(intent_seq)

        assert "红色盒子" in entities
        assert "桌子" in entities

    def test_basic_execution_without_ports(self):
        """Test basic execution without RAG/perception ports"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="拿盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.GRASP, verb="拿", args={"object": "盒子"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {},
            "Physical_Snapshot": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert isinstance(exec_res, AlignedIntentSequence)
        assert len(exec_res.intents) == 1
        assert "盒子" in exec_res.aligned_entities

    def test_none_intent_sequence_returns_none(self):
        """Test that None intent sequence returns None"""
        node = WorldContextInjectorNode()
        shared = {
            "abstract_intent_sequence": None,
            "ports": {},
            "Physical_Snapshot": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        assert exec_res is None

    def test_post_stores_result_in_shared(self):
        """Test that post() stores result in shared state"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="test",
            intents=[AbstractIntent(seq=1, type=IntentType.LOCATE, verb="test", args={"object": "test"})],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {},
            "Physical_Snapshot": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)
        result = node.post(shared, prep_res, exec_res)

        assert "aligned_intent_sequence" in shared
        assert shared["aligned_intent_sequence"] == exec_res
        assert "context_selection" in shared
        assert result == "default"

    def test_concurrent_execution(self):
        """Test that RAG and perception branches execute concurrently"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="拿红色盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.LOCATE, verb="找", args={"object": "红色盒子"}),
                AbstractIntent(seq=2, type=IntentType.GRASP, verb="拿", args={"object": "红色盒子"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {},
            "Physical_Snapshot": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        # Should complete without error even with multiple RAGs and perceptions
        assert isinstance(exec_res, AlignedIntentSequence)
        assert "红色盒子" in exec_res.aligned_entities
        # Verify context_selection is populated
        assert exec_res.context_selection is not None


class TestTwoBranchConcurrency:
    """测试两分支并发执行"""

    def test_branch1_serial_execution(self):
        """分支1：置信度 → 感知 串行执行"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="拿红色盒子",
            intents=[
                AbstractIntent(seq=1, type=IntentType.GRASP, verb="拿", args={"object": "红色盒子"})
            ],
            parse_confidence=0.9
        )

        # Test _compute_context_selection directly
        context_sel = node._compute_context_selection(intent_seq, None)

        # High confidence case should use rule-based selection
        assert context_sel.reasoning == "规则表快速选择（高置信度）"
        assert "gripper_feedback" in context_sel.selected_perceptions or \
               "vlm_object_search" in context_sel.selected_perceptions

    def test_branch2_rag_concurrent(self):
        """分支2：RAG 并发查询"""
        node = WorldContextInjectorNode()
        entities = ["红色盒子", "桌子"]

        # Test _branch2_rag_query directly (without actual RAG ports)
        rag_results = node._branch2_rag_query(entities, {})

        # Should return empty results when no ports available
        assert isinstance(rag_results, dict)

    def test_two_branches_parallel(self):
        """两分支并行执行"""
        node = WorldContextInjectorNode()
        intent_seq = AbstractIntentSequence(
            raw_input="去桌子上拿红色盒子给我",
            intents=[
                AbstractIntent(seq=1, type=IntentType.LOCATE, verb="找", args={"object": "红色盒子", "location": "桌子"}),
                AbstractIntent(seq=2, type=IntentType.MOVE, verb="去", args={"location": "桌子"}),
                AbstractIntent(seq=3, type=IntentType.GRASP, verb="拿", args={"object": "红色盒子"}),
                AbstractIntent(seq=4, type=IntentType.DELIVER, verb="给", args={"object": "红色盒子", "recipient": "我"})
            ],
            parse_confidence=0.9
        )
        shared = {
            "abstract_intent_sequence": intent_seq,
            "ports": {},
            "Physical_Snapshot": {}
        }

        prep_res = node.prep(shared)
        exec_res = node.exec(prep_res)

        # Both branches should complete
        assert isinstance(exec_res, AlignedIntentSequence)
        assert len(exec_res.intents) == 4
        assert "红色盒子" in exec_res.aligned_entities
        assert "桌子" in exec_res.aligned_entities
