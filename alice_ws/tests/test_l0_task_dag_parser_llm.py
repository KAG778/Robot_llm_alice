# tests/test_l0_task_dag_parser_llm.py
"""
L0 TaskDAGParser LLM Integration Test
=====================================
This test validates the TaskDAGParserNode with real LLM calls.

The L0 layer uses a single LLM call to parse natural language instructions
into a Task DAG structure with proper task types and dependencies.

Prerequisites:
  - DASHSCOPE_API_KEY environment variable must be set
  - Or QWEN_API_KEY as an alternative

Run with: pytest tests/test_l0_task_dag_parser_llm.py -v -s

Test Coverage:
  1. Single task parsing (simple instructions)
  2. Multi-task DAG with serial dependencies
  3. Multi-task DAG with parallel tasks
  4. Complex instructions with mixed dependencies
"""
import os
import time
import pytest
from tests.utils import FlowVisualizer, Colors, NodeStatus
from brain.schemas.instruction import Instruction
from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType, TaskStatus
from brain.nodes.l0.task_dag_parser import TaskDAGParserNode
from brain.llm.qwen_client import QwenChatClient


# Skip all tests if no API key is available
def has_llm_api_key():
    return bool(os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY"))


pytestmark = pytest.mark.skipif(
    not has_llm_api_key(),
    reason="DASHSCOPE_API_KEY or QWEN_API_KEY not set"
)


# ===============================================================================
# DAG Visualization Helpers (copied from test_dag_visual.py for consistency)
# ===============================================================================

def visualize_task_dag(dag: TaskDAG, title: str = "Task DAG"):
    """Visualize a TaskDAG with colored output."""
    print(f"\n{Colors.BOLD}📊 {title}:{Colors.END}")
    if dag is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}raw_input{Colors.END}: \"{dag.raw_input[:80]}{'...' if len(dag.raw_input) > 80 else ''}\"")
    print(f"  {Colors.CYAN}confidence{Colors.END}: {dag.parse_confidence}")
    print(f"  {Colors.CYAN}nodes{Colors.END}: {len(dag.nodes)} task(s)")
    print(f"  {Colors.CYAN}edges{Colors.END}: {len(dag.edges)} dependency(s)")

    # Print each task node
    for task_id, node in dag.nodes.items():
        status_icon = _get_status_icon(node.status)
        status_color = _get_status_color(node.status)
        deps_str = f" ← [{', '.join(node.dependencies)}]" if node.dependencies else ""
        print(f"    {status_icon} {status_color}[{task_id}]{Colors.END} {node.task_type.value}: {node.verb}{deps_str}")
        if node.objects:
            print(f"       {Colors.GRAY}objects: {node.objects}{Colors.END}")
        if node.raw_text:
            print(f"       {Colors.GRAY}raw_text: \"{node.raw_text}\"{Colors.END}")


def _get_status_icon(status: TaskStatus) -> str:
    """Get status icon for task status."""
    icons = {
        TaskStatus.PENDING: "○",
        TaskStatus.READY: "◎",
        TaskStatus.RUNNING: "●",
        TaskStatus.COMPLETED: "✓",
        TaskStatus.FAILED: "✗",
        TaskStatus.SKIPPED: "⊘",
    }
    return icons.get(status, "?")


def _get_status_color(status: TaskStatus) -> str:
    """Get color code for task status."""
    colors = {
        TaskStatus.PENDING: Colors.GRAY,
        TaskStatus.READY: Colors.YELLOW,
        TaskStatus.RUNNING: Colors.BLUE,
        TaskStatus.COMPLETED: Colors.GREEN,
        TaskStatus.FAILED: Colors.RED,
        TaskStatus.SKIPPED: Colors.GRAY,
    }
    return colors.get(status, Colors.END)


def visualize_dag_structure(dag: TaskDAG, title: str = "DAG Structure"):
    """Visualize DAG structure with topological levels."""
    print(f"\n{Colors.BOLD}🔗 {title}:{Colors.END}")
    if not dag.nodes:
        print(f"  {Colors.GRAY}(Empty DAG){Colors.END}")
        return

    levels = dag._topological_levels()
    for level_idx, level_nodes in enumerate(levels):
        print(f"  {Colors.CYAN}Level {level_idx}:{Colors.END}")
        for task_id in level_nodes:
            node = dag.nodes[task_id]
            status_icon = _get_status_icon(node.status)
            print(f"    {status_icon} [{task_id}] {node.task_type.value}: {node.verb}")
        if level_idx < len(levels) - 1:
            print(f"      {Colors.YELLOW}↓{Colors.END}")


# ===============================================================================
# Test Class: TaskDAGParser with Real LLM
# ===============================================================================

class TestTaskDAGParserLLM:
    """Tests for TaskDAGParserNode with real LLM calls."""

    @pytest.fixture
    def llm_client(self):
        """Create LLM client from environment."""
        return QwenChatClient.from_env()

    def test_single_task_delivery(self, llm_client):
        """
        Test Case: Simple delivery instruction
        Input: "帮我拿红色盒子"
        Expected: Single DELIVERY task
        """
        viz = FlowVisualizer("LLM Parse - Single Delivery Task")
        viz.print_header()

        # Setup
        instruction = Instruction(
            type="voice",
            content="帮我拿红色盒子",
            timestamp=time.time(),
            session_id="llm-test-001"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode (with LLM){Colors.END}")
        viz.print_separator()
        viz.print_node_execution("TaskDAGParserNode", NodeStatus.RUNNING)

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(isinstance(dag, TaskDAG), "Result is TaskDAG")
        viz.print_assertion(len(dag.nodes) >= 1, "Has at least 1 task")
        viz.print_assertion(dag.parse_confidence > 0.3, "Confidence > 0.3 (LLM parsed)")

        # Check task type
        task_types = [node.task_type for node in dag.nodes.values()]
        print(f"  {Colors.CYAN}Task types found{Colors.END}: {[t.value for t in task_types]}")
        viz.print_assertion(
            TaskType.DELIVERY in task_types or TaskType.TRANSPORT in task_types,
            "Contains DELIVERY or TRANSPORT task"
        )

        assert dag is not None
        assert len(dag.nodes) >= 1

        viz.print_summary(passed=True)

    def test_multi_task_serial_dependencies(self, llm_client):
        """
        Test Case: Multi-step instruction with serial dependencies
        Input: "先去货架拿红色盒子，然后检查一下质量，最后送到收银台"
        Expected: 3 tasks with T1 → T2 → T3 dependencies
        """
        viz = FlowVisualizer("LLM Parse - Serial Dependencies")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="先去货架拿红色盒子，然后检查一下质量，最后送到收银台",
            timestamp=time.time(),
            session_id="llm-test-002"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode (with LLM){Colors.END}")
        viz.print_separator()

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(len(dag.nodes) >= 2, "Has at least 2 tasks")
        viz.print_assertion(len(dag.edges) >= 1, "Has at least 1 dependency edge")
        viz.print_assertion(dag.parse_confidence > 0.3, "Confidence > 0.3 (LLM parsed)")

        # Check for serial structure
        has_dependencies = any(len(node.dependencies) > 0 for node in dag.nodes.values())
        viz.print_assertion(has_dependencies, "At least one task has dependencies (serial)")

        # Validate DAG structure
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure is valid")
        if errors:
            for err in errors:
                print(f"  {Colors.RED}Error: {err}{Colors.END}")

        assert dag is not None
        assert len(dag.nodes) >= 2
        assert is_valid

        viz.print_summary(passed=True)

    def test_parallel_tasks(self, llm_client):
        """
        Test Case: Instruction with parallel tasks
        Input: "同时检查货架A和货架B的库存"
        Expected: 2 parallel tasks (no dependencies between them)
        """
        viz = FlowVisualizer("LLM Parse - Parallel Tasks")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="同时检查货架A和货架B的库存",
            timestamp=time.time(),
            session_id="llm-test-003"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode (with LLM){Colors.END}")
        viz.print_separator()

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(dag.parse_confidence > 0.3, "Confidence > 0.3 (LLM parsed)")

        # Check task types - should be INVENTORY
        task_types = [node.task_type for node in dag.nodes.values()]
        print(f"  {Colors.CYAN}Task types found{Colors.END}: {[t.value for t in task_types]}")

        # Validate DAG structure
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure is valid")

        assert dag is not None
        assert is_valid

        viz.print_summary(passed=True)

    def test_diamond_dag_structure(self, llm_client):
        """
        Test Case: Diamond-shaped DAG (fork and join)
        Input: "先拿红色盒子，然后同时检查质量和准备包装，最后送给顾客"
        Expected: T1 → [T2, T3] → T4 (diamond structure)
        """
        viz = FlowVisualizer("LLM Parse - Diamond DAG")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="先拿红色盒子，然后同时检查质量和准备包装，最后送给顾客",
            timestamp=time.time(),
            session_id="llm-test-004"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode (with LLM){Colors.END}")
        viz.print_separator()

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(len(dag.nodes) >= 3, "Has at least 3 tasks")
        viz.print_assertion(dag.parse_confidence > 0.3, "Confidence > 0.3 (LLM parsed)")

        # Validate DAG structure
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure is valid")

        # Check topological levels
        levels = dag._topological_levels()
        print(f"  {Colors.CYAN}Topological levels{Colors.END}: {len(levels)}")
        for i, level in enumerate(levels):
            print(f"    Level {i}: {level}")

        assert dag is not None
        assert is_valid

        viz.print_summary(passed=True)

    def test_various_task_types(self, llm_client):
        """
        Test Case: Instructions covering different task types
        Tests: TRANSPORT, ARRANGE, MAINTENANCE, GUIDE, PATROL
        """
        viz = FlowVisualizer("LLM Parse - Various Task Types")
        viz.print_header()

        test_cases = [
            ("把蓝色杯子从桌子搬到厨房", "TRANSPORT"),
            ("整理一下货架上的商品", "ARRANGE"),
            ("清理一下地面", "MAINTENANCE"),
            ("带顾客去收银台", "GUIDE"),
            ("巡视一下仓库", "PATROL"),
        ]

        for content, expected_type in test_cases:
            print(f"\n{Colors.BOLD}{'='*60}{Colors.END}")
            print(f"{Colors.CYAN}Testing: {content}{Colors.END}")
            print(f"{Colors.GRAY}Expected type: {expected_type}{Colors.END}")

            instruction = Instruction(
                type="voice",
                content=content,
                timestamp=time.time(),
                session_id=f"llm-test-types-{expected_type.lower()}"
            )

            shared = {
                "current_instruction": instruction,
                "ports": {"llm": llm_client},
            }

            parser = TaskDAGParserNode()
            prep_result = parser.prep(shared)
            dag = parser.exec(prep_result)

            visualize_task_dag(dag, f"Parsed: {content[:30]}...")

            # Assertions
            assert dag is not None, f"DAG should not be None for: {content}"
            assert len(dag.nodes) >= 1, f"Should have at least 1 task for: {content}"

            task_types = [node.task_type.value for node in dag.nodes.values()]
            print(f"  {Colors.CYAN}Actual types{Colors.END}: {task_types}")

            # Validate structure
            is_valid, _ = dag.validate_structure()
            assert is_valid, f"DAG structure should be valid for: {content}"

        viz.print_summary(passed=True)

    def test_complex_multi_step_instruction(self, llm_client):
        """
        Test Case: Complex real-world instruction
        Input: "去仓库拿三个红色盒子，检查它们的质量，把合格的送到收银台，不合格的放回仓库"
        Expected: Multiple tasks with conditional-like structure
        """
        viz = FlowVisualizer("LLM Parse - Complex Instruction")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="去仓库拿三个红色盒子，检查它们的质量，把合格的送到收银台，不合格的放回仓库",
            timestamp=time.time(),
            session_id="llm-test-005"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode (with LLM){Colors.END}")
        viz.print_separator()

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Print Mermaid diagram for complex visualization
        print(f"\n{Colors.BOLD}📋 Mermaid Diagram:{Colors.END}")
        print(dag.to_mermaid())

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(len(dag.nodes) >= 2, "Has at least 2 tasks")
        viz.print_assertion(dag.parse_confidence > 0.3, "Confidence > 0.3 (LLM parsed)")

        # Validate DAG structure
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure is valid")
        if errors:
            for err in errors:
                print(f"  {Colors.RED}Error: {err}{Colors.END}")

        assert dag is not None
        assert is_valid

        viz.print_summary(passed=True)

    def test_standby_instruction(self, llm_client):
        """
        Test Case: Standby/wait instruction
        Input: "在门口等待"
        Expected: STANDBY task
        """
        viz = FlowVisualizer("LLM Parse - Standby Task")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="在门口等待",
            timestamp=time.time(),
            session_id="llm-test-006"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        # Execute
        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)

        visualize_task_dag(dag, "LLM Parsed TaskDAG")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(len(dag.nodes) >= 1, "Has at least 1 task")

        task_types = [node.task_type for node in dag.nodes.values()]
        print(f"  {Colors.CYAN}Task types found{Colors.END}: {[t.value for t in task_types]}")

        assert dag is not None

        viz.print_summary(passed=True)


# ===============================================================================
# Test Class: Edge Cases and Error Handling
# ===============================================================================

class TestTaskDAGParserLLMEdgeCases:
    """Edge case tests for TaskDAGParserNode with LLM."""

    @pytest.fixture
    def llm_client(self):
        """Create LLM client from environment."""
        return QwenChatClient.from_env()

    def test_ambiguous_instruction(self, llm_client):
        """
        Test Case: Ambiguous instruction
        Input: "处理一下那个东西"
        Expected: Should still produce a valid DAG (possibly with lower confidence)
        """
        viz = FlowVisualizer("LLM Parse - Ambiguous Instruction")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="处理一下那个东西",
            timestamp=time.time(),
            session_id="llm-test-edge-001"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)

        visualize_task_dag(dag, "LLM Parsed TaskDAG")

        # Should still produce a valid DAG
        assert dag is not None
        assert len(dag.nodes) >= 1

        is_valid, _ = dag.validate_structure()
        assert is_valid

        viz.print_summary(passed=True)

    def test_long_instruction(self, llm_client):
        """
        Test Case: Long instruction with many steps
        Input: Multi-step complex instruction
        Expected: Should handle gracefully
        """
        viz = FlowVisualizer("LLM Parse - Long Instruction")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="首先去仓库A拿红色盒子，然后去仓库B拿蓝色盒子，接着检查两个盒子的质量，"
                    "把合格的盒子送到收银台，最后回到起点待命",
            timestamp=time.time(),
            session_id="llm-test-edge-002"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm_client},
        }

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)

        visualize_task_dag(dag, "LLM Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # Should produce multiple tasks
        assert dag is not None
        assert len(dag.nodes) >= 2

        is_valid, _ = dag.validate_structure()
        assert is_valid

        viz.print_summary(passed=True)

