# tests/test_l0_l1_flow_visual.py
"""
L0/L0.5/L1 Pipeline Visual Test
===============================
This test provides semantic visualization of the intent parsing pipeline.

Pipeline Flow:
  [L0] IntentParser → [L0.5] ContextSelector → [L0.5] WorldContextInjector → [L1] EntityLinker → [L1] IntentRefiner

Run with: pytest tests/test_l0_l1_flow_visual.py -v -s
"""
import time
import pytest
from tests.utils import (
    FlowVisualizer,
    Colors,
    NodeStatus,
    visualize_intent_sequence,
    visualize_context_selection,
    visualize_aligned_sequence,
)
from brain.schemas.instruction import Instruction
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.schemas.context_selection import ContextSelection, AlignedIntentSequence, AlignedEntity
from brain.nodes.l0.intent_parser import IntentParserNode
from brain.nodes.l0.context_selector import ContextSelectorNode
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode


class TestL0L1PipelineVisual:
    """Visual tests for the complete L0/L0.5/L1 pipeline."""

    def test_full_pipeline_fetch_object(self):
        """
        Test Case: 去桌子上拿红色盒子给我
        Expected Flow:
          1. IntentParser: Parse to abstract intent sequence
          2. ContextSelector: Select RAG and perception sources
          3. WorldContextInjector: Align entities with world model
          4. EntityLinker: Link entities
          5. IntentRefiner: Produce final Intent
        """
        viz = FlowVisualizer("Full Pipeline - Fetch Object")
        viz.print_header()
        viz.print_flow_diagram()

        # ═══════════════════════════════════════════════════════════════
        # SETUP: Create input instruction
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📋 SETUP{Colors.END}")
        viz.print_separator()

        instruction = Instruction(
            type="voice",
            content="去桌子上拿红色盒子给我",
            timestamp=time.time(),
            session_id="visual-test-001"
        )
        viz.print_input("User Instruction", {
            "type": instruction.type.value,
            "content": instruction.content,
            "session_id": instruction.session_id
        })

        # Initialize shared state
        shared = {
            "current_instruction": instruction,
            "ports": {},  # No LLM for fallback testing
            "Physical_Snapshot": {},
            "Session_Context": {"history_stack": [], "current_entities": {}}
        }

        # ═══════════════════════════════════════════════════════════════
        # STAGE 1: L0 IntentParser
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STAGE 1: L0 IntentParser{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.GRAY}Input: shared['current_instruction']{Colors.END}")
        viz.print_node_execution("IntentParserNode", NodeStatus.RUNNING)

        parser = IntentParserNode()
        parser_prep = parser.prep(shared)
        intent_sequence = parser.exec(parser_prep)
        parser.post(shared, parser_prep, intent_sequence)

        viz.print_node_execution("IntentParserNode", NodeStatus.SUCCESS)
        print(f"  {Colors.GRAY}Output: shared['abstract_intent_sequence']{Colors.END}")
        visualize_intent_sequence(intent_sequence, "Parsed Intent Sequence")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(intent_sequence is not None, "Result is not None")
        viz.print_assertion(isinstance(intent_sequence, AbstractIntentSequence), "Result is AbstractIntentSequence")
        viz.print_assertion(intent_sequence.raw_input == instruction.content, "raw_input matches instruction")
        viz.print_assertion("abstract_intent_sequence" in shared, "Stored in shared state")

        assert intent_sequence is not None
        assert isinstance(intent_sequence, AbstractIntentSequence)

        # ═══════════════════════════════════════════════════════════════
        # STAGE 2: L0.5 ContextSelector
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STAGE 2: L0.5 ContextSelector{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.GRAY}Input: shared['abstract_intent_sequence']{Colors.END}")
        viz.print_node_execution("ContextSelectorNode", NodeStatus.RUNNING)

        selector = ContextSelectorNode()
        selector_prep = selector.prep(shared)
        context_selection = selector.exec(selector_prep)
        selector.post(shared, selector_prep, context_selection)

        viz.print_node_execution("ContextSelectorNode", NodeStatus.SUCCESS)
        print(f"  {Colors.GRAY}Output: shared['context_selection']{Colors.END}")
        visualize_context_selection(context_selection, "Selected Context Sources")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(isinstance(context_selection, ContextSelection), "Result is ContextSelection")
        viz.print_assertion(len(context_selection.selected_rags) > 0, "At least one RAG selected")
        viz.print_assertion(len(context_selection.selected_perceptions) > 0, "At least one perception selected")
        viz.print_assertion("context_selection" in shared, "Stored in shared state")

        assert isinstance(context_selection, ContextSelection)

        # ═══════════════════════════════════════════════════════════════
        # STAGE 3: L0.5 WorldContextInjector
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STAGE 3: L0.5 WorldContextInjector{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.GRAY}Input: shared['abstract_intent_sequence'], shared['context_selection']{Colors.END}")
        viz.print_node_execution("WorldContextInjectorNode", NodeStatus.RUNNING)

        injector = WorldContextInjectorNode()
        injector_prep = injector.prep(shared)
        aligned_sequence = injector.exec(injector_prep)
        injector.post(shared, injector_prep, aligned_sequence)

        viz.print_node_execution("WorldContextInjectorNode", NodeStatus.SUCCESS)
        print(f"  {Colors.GRAY}Output: shared['aligned_intent_sequence']{Colors.END}")
        visualize_aligned_sequence(aligned_sequence, "Aligned Intent Sequence")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(isinstance(aligned_sequence, AlignedIntentSequence), "Result is AlignedIntentSequence")
        viz.print_assertion(len(aligned_sequence.intents) > 0, "Has aligned intents")
        viz.print_assertion("aligned_intent_sequence" in shared, "Stored in shared state")

        assert isinstance(aligned_sequence, AlignedIntentSequence)

        # ═══════════════════════════════════════════════════════════════
        # STAGE 4: L1 EntityLinker
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STAGE 4: L1 EntityLinker{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.GRAY}Input: shared['aligned_intent_sequence'], shared['current_instruction']{Colors.END}")
        viz.print_node_execution("EntityLinkerNode", NodeStatus.RUNNING)

        linker = EntityLinkerNode()
        linker_prep = linker.prep(shared)
        linked_entities = linker.exec(linker_prep)
        linker.post(shared, linker_prep, linked_entities)

        viz.print_node_execution("EntityLinkerNode", NodeStatus.SUCCESS)
        print(f"  {Colors.GRAY}Output: shared['Session_Context']['current_entities']{Colors.END}")
        viz.print_output("Linked Entities", linked_entities)

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(isinstance(linked_entities, dict), "Result is dict")
        viz.print_assertion("current_entities" in shared.get("Session_Context", {}), "Stored in Session_Context")

        assert isinstance(linked_entities, dict)

        # ═══════════════════════════════════════════════════════════════
        # STAGE 5: L1 IntentRefiner
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STAGE 5: L1 IntentRefiner{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.GRAY}Input: shared['aligned_intent_sequence'], shared['current_instruction']{Colors.END}")
        viz.print_node_execution("IntentRefinerNode", NodeStatus.RUNNING)

        refiner = IntentRefinerNode()
        refiner_prep = refiner.prep(shared)
        final_intent = refiner.exec(refiner_prep)
        refiner.post(shared, refiner_prep, final_intent)

        viz.print_node_execution("IntentRefinerNode", NodeStatus.SUCCESS)
        print(f"  {Colors.GRAY}Output: shared['current_intent']{Colors.END}")
        viz.print_output("Final Intent", final_intent.model_dump() if final_intent else None)

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(final_intent is not None, "Result is not None")
        viz.print_assertion(hasattr(final_intent, "intent_type"), "Has intent_type")
        viz.print_assertion(hasattr(final_intent, "slots"), "Has slots")

        assert final_intent is not None

        # ═══════════════════════════════════════════════════════════════
        # SUMMARY: Data Flow Overview
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📊 Data Flow Summary:{Colors.END}")
        viz.print_separator()
        print(f"  {Colors.CYAN}Instruction{Colors.END}: \"{instruction.content}\"")
        print(f"      {Colors.YELLOW}↓{Colors.END}")
        print(f"  {Colors.CYAN}IntentSequence{Colors.END}: {len(intent_sequence.intents)} intent(s), confidence={intent_sequence.parse_confidence}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")
        print(f"  {Colors.CYAN}ContextSelection{Colors.END}: RAGs={context_selection.selected_rags}, Perceptions={context_selection.selected_perceptions}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")
        print(f"  {Colors.CYAN}AlignedSequence{Colors.END}: {len(aligned_sequence.intents)} intent(s), {len(aligned_sequence.aligned_entities)} entity(s)")
        print(f"      {Colors.YELLOW}↓{Colors.END}")
        print(f"  {Colors.CYAN}LinkedEntities{Colors.END}: {linked_entities}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")
        print(f"  {Colors.CYAN}FinalIntent{Colors.END}: type={final_intent.intent_type}, slots={final_intent.slots}")

        viz.print_summary(passed=True)

    def test_stop_command_pipeline(self):
        """
        Test Case: 停
        Expected: Quick path through pipeline
        Note: Without LLM, fallback always returns LOCATE type
        """
        viz = FlowVisualizer("Stop Command Pipeline")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="停",
            timestamp=time.time(),
            session_id="visual-test-002"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {},
            "Physical_Snapshot": {},
            "Session_Context": {"history_stack": [], "current_entities": {}}
        }

        # Run through pipeline with clear variable names
        print(f"\n{Colors.BOLD}Pipeline Execution:{Colors.END}")
        viz.print_separator()

        # L0 IntentParser
        parser = IntentParserNode()
        parser_prep = parser.prep(shared)
        intent_sequence = parser.exec(parser_prep)
        parser.post(shared, parser_prep, intent_sequence)
        viz.print_node_execution("IntentParserNode", NodeStatus.SUCCESS)
        viz.print_data_flow("L0", "intent_type", intent_sequence.intents[0].type.value if intent_sequence else None)

        # L0.5 ContextSelector
        selector = ContextSelectorNode()
        selector_prep = selector.prep(shared)
        context_selection = selector.exec(selector_prep)
        selector.post(shared, selector_prep, context_selection)
        viz.print_node_execution("ContextSelectorNode", NodeStatus.SUCCESS)
        viz.print_data_flow("L0.5", "selected_rags", context_selection.selected_rags)

        # L0.5 WorldContextInjector
        injector = WorldContextInjectorNode()
        injector_prep = injector.prep(shared)
        aligned_sequence = injector.exec(injector_prep)
        injector.post(shared, injector_prep, aligned_sequence)
        viz.print_node_execution("WorldContextInjectorNode", NodeStatus.SUCCESS)

        # L1 EntityLinker
        linker = EntityLinkerNode()
        linker_prep = linker.prep(shared)
        linked_entities = linker.exec(linker_prep)
        linker.post(shared, linker_prep, linked_entities)
        viz.print_node_execution("EntityLinkerNode", NodeStatus.SUCCESS)

        # L1 IntentRefiner
        refiner = IntentRefinerNode()
        refiner_prep = refiner.prep(shared)
        final_intent = refiner.exec(refiner_prep)
        refiner.post(shared, refiner_prep, final_intent)
        viz.print_node_execution("IntentRefinerNode", NodeStatus.SUCCESS)

        viz.print_output("Final Intent", final_intent.model_dump() if final_intent else None)

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(final_intent is not None, "Final intent produced")
        viz.print_assertion(final_intent.intent_type in ["stop", "fetch_object"], "Intent type is valid")

        assert final_intent is not None

        viz.print_summary(passed=True)

    def test_navigation_command_pipeline(self):
        """
        Test Case: 去厨房
        Expected: Shows data flow through pipeline
        Note: Without LLM, fallback returns LOCATE type (not MOVE)
        """
        viz = FlowVisualizer("Navigation Command Pipeline")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="去厨房",
            timestamp=time.time(),
            session_id="visual-test-003"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {},
            "Physical_Snapshot": {},
            "Session_Context": {"history_stack": [], "current_entities": {}}
        }

        # Run through pipeline with data flow visualization
        print(f"\n{Colors.BOLD}Data Flow Trace:{Colors.END}")
        viz.print_separator()

        # L0 IntentParser
        parser = IntentParserNode()
        parser_prep = parser.prep(shared)
        intent_sequence = parser.exec(parser_prep)
        parser.post(shared, parser_prep, intent_sequence)

        print(f"  {Colors.BLUE}[L0]{Colors.END} IntentParser")
        print(f"      Input:  \"{instruction.content}\"")
        print(f"      Output: {intent_sequence.intents[0].type.value} → {intent_sequence.intents[0].verb}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")

        # L0.5 ContextSelector
        selector = ContextSelectorNode()
        selector_prep = selector.prep(shared)
        context_selection = selector.exec(selector_prep)
        selector.post(shared, selector_prep, context_selection)

        print(f"  {Colors.BLUE}[L0.5]{Colors.END} ContextSelector")
        print(f"      RAGs: {context_selection.selected_rags}")
        print(f"      Perceptions: {context_selection.selected_perceptions}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")

        # L0.5 WorldContextInjector
        injector = WorldContextInjectorNode()
        injector_prep = injector.prep(shared)
        aligned_sequence = injector.exec(injector_prep)
        injector.post(shared, injector_prep, aligned_sequence)

        print(f"  {Colors.BLUE}[L0.5]{Colors.END} WorldContextInjector")
        print(f"      Aligned entities: {list(aligned_sequence.aligned_entities.keys())}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")

        # L1 EntityLinker
        linker = EntityLinkerNode()
        linker_prep = linker.prep(shared)
        linked_entities = linker.exec(linker_prep)
        linker.post(shared, linker_prep, linked_entities)

        print(f"  {Colors.BLUE}[L1]{Colors.END} EntityLinker")
        print(f"      Entities: {linked_entities}")
        print(f"      {Colors.YELLOW}↓{Colors.END}")

        # L1 IntentRefiner
        refiner = IntentRefinerNode()
        refiner_prep = refiner.prep(shared)
        final_intent = refiner.exec(refiner_prep)
        refiner.post(shared, refiner_prep, final_intent)

        print(f"  {Colors.BLUE}[L1]{Colors.END} IntentRefiner")
        print(f"      Final: {final_intent.intent_type} (confidence: {final_intent.confidence})")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(len(context_selection.selected_perceptions) > 0, "At least one perception selected")
        viz.print_assertion(final_intent is not None, "Final intent produced")

        assert len(context_selection.selected_perceptions) > 0
        assert final_intent is not None

        viz.print_summary(passed=True)
