# tests/test_dag_visual.py
"""
L0 Task DAG Visual Test
========================
This test provides semantic visualization of the Task DAG functionality.

Test Coverage:
  1. TaskDAG Schema Operations (add/remove/update nodes, dependencies)
  2. TaskDAGParserNode (natural language → TaskDAG)
  3. DAG Execution Tracking (status transitions, ready tasks)
  4. DAG Replan Support (subgraph extraction, replacement)
  5. DAG Visualization (ASCII, Mermaid)

Run with: pytest tests/test_dag_visual.py -v -s
"""
import time
import pytest
from tests.utils import FlowVisualizer, Colors, NodeStatus
from brain.schemas.instruction import Instruction
from brain.schemas.task_dag import (
    TaskDAG, TaskNode, TaskType, TaskStatus,
    VersionedTaskDAG, ReplanRecord, DAGSnapshot
)
from brain.nodes.l0.task_dag_parser import TaskDAGParserNode


# ═══════════════════════════════════════════════════════════════════════════
# DAG Visualization Helpers
# ═══════════════════════════════════════════════════════════════════════════

def visualize_task_dag(dag: TaskDAG, title: str = "Task DAG"):
    """Visualize a TaskDAG with colored output."""
    print(f"\n{Colors.BOLD}📊 {title}:{Colors.END}")
    if dag is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}raw_input{Colors.END}: \"{dag.raw_input[:50]}{'...' if len(dag.raw_input) > 50 else ''}\"")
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


def visualize_dag_progress(dag: TaskDAG, title: str = "Execution Progress"):
    """Visualize DAG execution progress with progress bar."""
    print(f"\n{Colors.BOLD}📈 {title}:{Colors.END}")
    progress = dag.get_progress()
    total = progress["total"]
    if total == 0:
        print(f"  {Colors.GRAY}(No tasks){Colors.END}")
        return

    completed = progress["completed"]
    failed = progress["failed"]
    skipped = progress["skipped"]
    running = progress["running"]
    pending = progress["pending"] + progress["ready"]

    # Progress bar
    bar_len = 30
    completed_len = int((completed / total) * bar_len)
    failed_len = int((failed / total) * bar_len)
    running_len = int((running / total) * bar_len)
    pending_len = bar_len - completed_len - failed_len - running_len

    bar = (f"{Colors.GREEN}{'█' * completed_len}{Colors.END}"
           f"{Colors.RED}{'█' * failed_len}{Colors.END}"
           f"{Colors.BLUE}{'█' * running_len}{Colors.END}"
           f"{Colors.GRAY}{'░' * pending_len}{Colors.END}")

    print(f"  [{bar}] {completed}/{total}")
    print(f"  {Colors.GREEN}✓ Completed: {completed}{Colors.END}  "
          f"{Colors.RED}✗ Failed: {failed}{Colors.END}  "
          f"{Colors.BLUE}● Running: {running}{Colors.END}  "
          f"{Colors.GRAY}○ Pending: {pending}{Colors.END}")


def visualize_replan_history(versioned_dag: VersionedTaskDAG, title: str = "Replan History"):
    """Visualize replan history of a versioned DAG."""
    print(f"\n{Colors.BOLD}📜 {title}:{Colors.END}")
    print(f"  {Colors.CYAN}Current Version{Colors.END}: v{versioned_dag.version}")
    print(f"  {Colors.CYAN}Snapshots{Colors.END}: {len(versioned_dag.snapshots)}")
    print(f"  {Colors.CYAN}Replans{Colors.END}: {len(versioned_dag.replan_history)}")

    if versioned_dag.replan_history:
        print(f"\n  {Colors.BOLD}History:{Colors.END}")
        for record in versioned_dag.replan_history:
            print(f"    {Colors.YELLOW}v{record.version}{Colors.END} [{record.timestamp[:19]}]")
            print(f"      Reason: {record.reason}")
            print(f"      Affected: {', '.join(record.affected_tasks)}")


# ═══════════════════════════════════════════════════════════════════════════
# Test Class: TaskDAG Schema Operations
# ═══════════════════════════════════════════════════════════════════════════

class TestTaskDAGSchemaVisual:
    """Visual tests for TaskDAG schema operations."""

    def test_dag_creation_and_structure(self):
        """
        Test Case: Create a multi-task DAG with dependencies
        Expected: DAG structure is valid, topological order correct
        """
        viz = FlowVisualizer("DAG Creation and Structure")
        viz.print_header()

        # ═══════════════════════════════════════════════════════════════
        # SETUP: Create a diamond-shaped DAG
        #   T1 (fetch item)
        #   ├── T2 (check quality)
        #   └── T3 (prepare packaging)
        #   └── T4 (deliver) depends on T2 and T3
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📋 SETUP: Creating Diamond DAG{Colors.END}")
        viz.print_separator()

        dag = TaskDAG(
            raw_input="先拿红色盒子，检查质量和准备包装，然后送给顾客",
            nodes={},
            edges=[],
            parse_confidence=0.85
        )

        # Add nodes
        t1 = TaskNode(
            task_id="T1", task_type=TaskType.DELIVERY,
            verb="拿取", objects={"item": "红色盒子"},
            dependencies=[], raw_text="拿红色盒子", confidence=0.9
        )
        t2 = TaskNode(
            task_id="T2", task_type=TaskType.INVENTORY,
            verb="检查", objects={"target": "质量"},
            dependencies=["T1"], raw_text="检查质量", confidence=0.85
        )
        t3 = TaskNode(
            task_id="T3", task_type=TaskType.ARRANGE,
            verb="准备", objects={"target": "包装"},
            dependencies=["T1"], raw_text="准备包装", confidence=0.85
        )
        t4 = TaskNode(
            task_id="T4", task_type=TaskType.DELIVERY,
            verb="送给", objects={"recipient": "顾客"},
            dependencies=["T2", "T3"], raw_text="送给顾客", confidence=0.9
        )

        # Add nodes to DAG
        print(f"\n{Colors.BOLD}🔹 Adding Nodes:{Colors.END}")
        for node in [t1, t2, t3, t4]:
            result = dag.add_node(node)
            status = "✓" if result else "✗"
            color = Colors.GREEN if result else Colors.RED
            print(f"  {color}{status}{Colors.END} add_node({node.task_id}): {node.task_type.value}")

        # Visualize the DAG
        visualize_task_dag(dag, "Created DAG")
        visualize_dag_structure(dag, "Topological Structure")

        # Validate structure
        print(f"\n{Colors.BOLD}🔹 Structure Validation:{Colors.END}")
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure is valid")
        viz.print_assertion(len(dag.nodes) == 4, "Has 4 nodes")
        viz.print_assertion(len(dag.edges) == 4, "Has 4 edges (T1→T2, T1→T3, T2→T4, T3→T4)")

        if errors:
            for err in errors:
                print(f"  {Colors.RED}Error: {err}{Colors.END}")

        # Check topological levels
        levels = dag._topological_levels()
        print(f"\n{Colors.BOLD}🔹 Topological Levels:{Colors.END}")
        viz.print_assertion(len(levels) == 3, "Has 3 levels")
        viz.print_assertion(levels[0] == ["T1"], "Level 0: [T1]")
        viz.print_assertion(set(levels[1]) == {"T2", "T3"}, "Level 1: [T2, T3]")
        viz.print_assertion(levels[2] == ["T4"], "Level 2: [T4]")

        assert is_valid
        assert len(dag.nodes) == 4

        viz.print_summary(passed=True)

    def test_dag_node_operations(self):
        """
        Test Case: Add, update, and remove nodes
        Expected: Operations succeed with proper validation
        """
        viz = FlowVisualizer("DAG Node Operations")
        viz.print_header()

        # Create initial DAG
        dag = TaskDAG(raw_input="测试节点操作", nodes={}, edges=[], parse_confidence=0.8)

        # ═══════════════════════════════════════════════════════════════
        # TEST 1: Add nodes
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 TEST 1: Add Nodes{Colors.END}")
        viz.print_separator()

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取",
                      objects={"item": "苹果"}, dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.TRANSPORT, verb="搬运",
                      objects={"item": "苹果", "dest": "厨房"}, dependencies=["T1"])

        result1 = dag.add_node(t1)
        result2 = dag.add_node(t2)

        viz.print_assertion(result1, "Add T1 succeeded")
        viz.print_assertion(result2, "Add T2 (depends on T1) succeeded")

        # Try to add node with non-existent dependency
        t_bad = TaskNode(task_id="T_BAD", task_type=TaskType.DELIVERY, verb="失败",
                         objects={}, dependencies=["T999"])
        result_bad = dag.add_node(t_bad)
        viz.print_assertion(not result_bad, "Add node with invalid dependency rejected")

        visualize_task_dag(dag, "After Adding Nodes")

        # ═══════════════════════════════════════════════════════════════
        # TEST 2: Update node
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 TEST 2: Update Node{Colors.END}")
        viz.print_separator()

        old_verb = dag.nodes["T1"].verb
        dag.update_node("T1", verb="获取", objects={"item": "红苹果"})
        new_verb = dag.nodes["T1"].verb

        print(f"  {Colors.CYAN}T1.verb{Colors.END}: \"{old_verb}\" → \"{new_verb}\"")
        viz.print_assertion(new_verb == "获取", "Verb updated successfully")
        viz.print_assertion(dag.nodes["T1"].objects["item"] == "红苹果", "Objects updated")

        # ═══════════════════════════════════════════════════════════════
        # TEST 3: Add/Remove dependency
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 TEST 3: Dependency Operations{Colors.END}")
        viz.print_separator()

        # Add T3 without dependency
        t3 = TaskNode(task_id="T3", task_type=TaskType.ARRANGE, verb="整理",
                      objects={}, dependencies=[])
        dag.add_node(t3)

        # Add dependency T1 → T3
        result_add_dep = dag.add_dependency("T3", "T1")
        viz.print_assertion(result_add_dep, "Add dependency T1→T3 succeeded")
        viz.print_assertion("T1" in dag.nodes["T3"].dependencies, "T3 now depends on T1")

        # Remove dependency
        result_remove_dep = dag.remove_dependency("T3", "T1")
        viz.print_assertion(result_remove_dep, "Remove dependency T1→T3 succeeded")
        viz.print_assertion("T1" not in dag.nodes["T3"].dependencies, "T3 no longer depends on T1")

        # ═══════════════════════════════════════════════════════════════
        # TEST 4: Remove node
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 TEST 4: Remove Node{Colors.END}")
        viz.print_separator()

        # Cannot remove T1 because T2 depends on it
        result_remove_t1 = dag.remove_node("T1")
        viz.print_assertion(not result_remove_t1, "Cannot remove T1 (T2 depends on it)")

        # Can remove T3 (no dependents)
        result_remove_t3 = dag.remove_node("T3")
        viz.print_assertion(result_remove_t3, "Remove T3 succeeded (no dependents)")
        viz.print_assertion("T3" not in dag.nodes, "T3 removed from nodes")

        visualize_task_dag(dag, "Final DAG State")

        assert len(dag.nodes) == 2
        viz.print_summary(passed=True)

    def test_dag_cycle_detection(self):
        """
        Test Case: Detect and prevent cycles in DAG
        Expected: Cycle creation is rejected
        """
        viz = FlowVisualizer("DAG Cycle Detection")
        viz.print_header()

        # Create a simple chain: T1 → T2 → T3
        dag = TaskDAG(raw_input="测试循环检测", nodes={}, edges=[], parse_confidence=0.8)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="步骤1", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.DELIVERY, verb="步骤2", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.DELIVERY, verb="步骤3", dependencies=["T2"])

        dag.add_node(t1)
        dag.add_node(t2)
        dag.add_node(t3)

        print(f"\n{Colors.BOLD}📋 Initial Chain: T1 → T2 → T3{Colors.END}")
        visualize_dag_structure(dag, "Before Cycle Attempt")

        # Try to create cycle: T3 → T1
        print(f"\n{Colors.BOLD}🔹 Attempting to add cycle: T1 depends on T3{Colors.END}")
        viz.print_separator()

        result = dag.add_dependency("T1", "T3")
        viz.print_assertion(not result, "Cycle T3→T1 rejected")
        viz.print_assertion(not dag._has_cycle(), "DAG remains acyclic")

        # Verify structure is still valid
        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "DAG structure remains valid")

        visualize_dag_structure(dag, "After Cycle Rejection")

        assert not dag._has_cycle()
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test Class: TaskDAGParserNode
# ═══════════════════════════════════════════════════════════════════════════

class TestTaskDAGParserVisual:
    """Visual tests for TaskDAGParserNode."""

    def test_parser_fallback_single_task(self):
        """
        Test Case: Parse simple instruction without LLM (fallback mode)
        Expected: Single-task DAG with DELIVERY type
        """
        viz = FlowVisualizer("Parser Fallback - Single Task")
        viz.print_header()

        # ═══════════════════════════════════════════════════════════════
        # SETUP
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📋 SETUP{Colors.END}")
        viz.print_separator()

        instruction = Instruction(
            type="voice",
            content="帮我拿红色盒子",
            timestamp=time.time(),
            session_id="dag-test-001"
        )
        viz.print_input("User Instruction", {
            "type": instruction.type.value,
            "content": instruction.content
        })

        shared = {
            "current_instruction": instruction,
            "ports": {},  # No LLM - triggers fallback
        }

        # ═══════════════════════════════════════════════════════════════
        # EXECUTE: TaskDAGParserNode
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 EXECUTE: TaskDAGParserNode{Colors.END}")
        viz.print_separator()
        viz.print_node_execution("TaskDAGParserNode", NodeStatus.RUNNING)

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # ═══════════════════════════════════════════════════════════════
        # VISUALIZE RESULT
        # ═══════════════════════════════════════════════════════════════
        visualize_task_dag(dag, "Parsed TaskDAG")
        visualize_dag_structure(dag, "DAG Structure")

        # ═══════════════════════════════════════════════════════════════
        # ASSERTIONS
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG is not None")
        viz.print_assertion(isinstance(dag, TaskDAG), "Result is TaskDAG")
        viz.print_assertion(len(dag.nodes) == 1, "Has exactly 1 node (fallback)")
        viz.print_assertion("T1" in dag.nodes, "Node ID is T1")
        viz.print_assertion(dag.nodes["T1"].task_type == TaskType.DELIVERY, "Task type is DELIVERY")
        viz.print_assertion(dag.parse_confidence == 0.3, "Low confidence (fallback)")
        viz.print_assertion("task_dag" in shared, "Stored in shared state")

        assert dag is not None
        assert len(dag.nodes) == 1

        viz.print_summary(passed=True)

    def test_parser_multi_task_instruction(self):
        """
        Test Case: Complex instruction that would produce multi-task DAG
        Note: Without LLM, fallback produces single task
        """
        viz = FlowVisualizer("Parser - Multi-Task Instruction")
        viz.print_header()

        instruction = Instruction(
            type="voice",
            content="先去货架拿红色盒子，然后检查一下质量，最后送到收银台",
            timestamp=time.time(),
            session_id="dag-test-002"
        )
        viz.print_input("User Instruction", {"content": instruction.content})

        shared = {
            "current_instruction": instruction,
            "ports": {},
        }

        # Execute parser
        print(f"\n{Colors.BOLD}🔹 Pipeline Execution:{Colors.END}")
        viz.print_separator()

        parser = TaskDAGParserNode()
        prep_result = parser.prep(shared)
        dag = parser.exec(prep_result)
        parser.post(shared, prep_result, dag)

        viz.print_node_execution("TaskDAGParserNode", NodeStatus.SUCCESS)

        # Visualize
        visualize_task_dag(dag, "Parsed TaskDAG (Fallback)")

        # Show what LLM would produce
        print(f"\n{Colors.BOLD}📝 Expected with LLM:{Colors.END}")
        print(f"  {Colors.GRAY}T1: DELIVERY - 拿取红色盒子 (dependencies: []){Colors.END}")
        print(f"  {Colors.GRAY}T2: INVENTORY - 检查质量 (dependencies: [T1]){Colors.END}")
        print(f"  {Colors.GRAY}T3: TRANSPORT - 送到收银台 (dependencies: [T2]){Colors.END}")

        # Assertions
        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag is not None, "DAG produced")
        viz.print_assertion(dag.raw_input == instruction.content, "raw_input preserved")

        assert dag is not None
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test Class: DAG Execution Tracking
# ═══════════════════════════════════════════════════════════════════════════

class TestDAGExecutionVisual:
    """Visual tests for DAG execution tracking."""

    def test_execution_flow_linear(self):
        """
        Test Case: Execute a linear DAG (T1 → T2 → T3)
        Expected: Status transitions and ready task detection work correctly
        """
        viz = FlowVisualizer("Execution Flow - Linear DAG")
        viz.print_header()

        # ═══════════════════════════════════════════════════════════════
        # SETUP: Create linear DAG
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📋 SETUP: Linear DAG T1 → T2 → T3{Colors.END}")
        viz.print_separator()

        dag = TaskDAG(raw_input="线性任务流", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取",
                      objects={"item": "盒子"}, dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查",
                      objects={"target": "质量"}, dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.TRANSPORT, verb="送到",
                      objects={"dest": "收银台"}, dependencies=["T2"])

        dag.add_node(t1)
        dag.add_node(t2)
        dag.add_node(t3)

        visualize_task_dag(dag, "Initial DAG")
        visualize_dag_progress(dag, "Initial Progress")

        # ═══════════════════════════════════════════════════════════════
        # STEP 1: Get ready tasks (should be T1)
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STEP 1: Check Ready Tasks{Colors.END}")
        viz.print_separator()

        ready = dag.get_ready_tasks()
        print(f"  {Colors.CYAN}Ready tasks{Colors.END}: {ready}")
        viz.print_assertion(ready == ["T1"], "Only T1 is ready")

        # ═══════════════════════════════════════════════════════════════
        # STEP 2: Execute T1
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STEP 2: Execute T1{Colors.END}")
        viz.print_separator()

        dag.mark_running("T1")
        print(f"  {Colors.BLUE}● T1 RUNNING{Colors.END}")
        viz.print_assertion(dag.nodes["T1"].status == TaskStatus.RUNNING, "T1 is running")

        dag.mark_completed("T1", result={"item_id": "box_001"})
        print(f"  {Colors.GREEN}✓ T1 COMPLETED{Colors.END}")

        ready = dag.get_ready_tasks()
        print(f"  {Colors.CYAN}Ready tasks{Colors.END}: {ready}")
        viz.print_assertion("T2" in ready, "T2 is now ready")

        visualize_dag_progress(dag, "After T1 Completed")

        # ═══════════════════════════════════════════════════════════════
        # STEP 3: Execute T2
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STEP 3: Execute T2{Colors.END}")
        viz.print_separator()

        dag.mark_running("T2")
        dag.mark_completed("T2", result={"quality": "good"})
        print(f"  {Colors.GREEN}✓ T2 COMPLETED{Colors.END}")

        ready = dag.get_ready_tasks()
        viz.print_assertion("T3" in ready, "T3 is now ready")

        # ═══════════════════════════════════════════════════════════════
        # STEP 4: Execute T3
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}🔹 STEP 4: Execute T3{Colors.END}")
        viz.print_separator()

        dag.mark_running("T3")
        dag.mark_completed("T3", result={"delivered": True})
        print(f"  {Colors.GREEN}✓ T3 COMPLETED{Colors.END}")

        # ═══════════════════════════════════════════════════════════════
        # FINAL: Check completion
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📊 Final State:{Colors.END}")
        visualize_task_dag(dag, "Completed DAG")
        visualize_dag_progress(dag, "Final Progress")

        viz.print_assertion(dag.is_completed(), "DAG is fully completed")
        viz.print_assertion(dag.get_ready_tasks() == [], "No more ready tasks")

        assert dag.is_completed()
        viz.print_summary(passed=True)

    def test_execution_flow_parallel(self):
        """
        Test Case: Execute a DAG with parallel tasks
        T1 → [T2, T3] → T4
        Expected: T2 and T3 can run in parallel after T1
        """
        viz = FlowVisualizer("Execution Flow - Parallel DAG")
        viz.print_header()

        # Create diamond DAG
        dag = TaskDAG(raw_input="并行任务流", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查A", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.INVENTORY, verb="检查B", dependencies=["T1"])
        t4 = TaskNode(task_id="T4", task_type=TaskType.TRANSPORT, verb="送出", dependencies=["T2", "T3"])

        for node in [t1, t2, t3, t4]:
            dag.add_node(node)

        print(f"\n{Colors.BOLD}📋 Diamond DAG: T1 → [T2, T3] → T4{Colors.END}")
        visualize_dag_structure(dag, "DAG Structure")

        # Execute T1
        print(f"\n{Colors.BOLD}🔹 Execute T1:{Colors.END}")
        dag.mark_running("T1")
        dag.mark_completed("T1")

        ready = dag.get_ready_tasks()
        print(f"  {Colors.CYAN}Ready tasks after T1{Colors.END}: {ready}")
        viz.print_assertion(set(ready) == {"T2", "T3"}, "T2 and T3 are both ready (parallel)")

        # Execute T2 and T3 in parallel
        print(f"\n{Colors.BOLD}🔹 Execute T2 and T3 (parallel):{Colors.END}")
        dag.mark_running("T2")
        dag.mark_running("T3")
        visualize_dag_progress(dag, "Both Running")

        dag.mark_completed("T2")
        ready = dag.get_ready_tasks()
        viz.print_assertion("T4" not in ready, "T4 not ready (T3 still running)")

        dag.mark_completed("T3")
        ready = dag.get_ready_tasks()
        viz.print_assertion("T4" in ready, "T4 is now ready")

        # Execute T4
        dag.mark_running("T4")
        dag.mark_completed("T4")

        visualize_dag_progress(dag, "Final Progress")
        viz.print_assertion(dag.is_completed(), "DAG completed")

        assert dag.is_completed()
        viz.print_summary(passed=True)

    def test_execution_failure_propagation(self):
        """
        Test Case: Task failure propagates to downstream tasks
        Expected: Downstream tasks are marked as SKIPPED
        """
        viz = FlowVisualizer("Execution - Failure Propagation")
        viz.print_header()

        # Create chain: T1 → T2 → T3
        dag = TaskDAG(raw_input="失败传播测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.TRANSPORT, verb="送出", dependencies=["T2"])

        for node in [t1, t2, t3]:
            dag.add_node(node)

        print(f"\n{Colors.BOLD}📋 Chain: T1 → T2 → T3{Colors.END}")

        # Execute T1 successfully
        dag.mark_running("T1")
        dag.mark_completed("T1")
        print(f"  {Colors.GREEN}✓ T1 completed{Colors.END}")

        # T2 fails
        print(f"\n{Colors.BOLD}🔹 T2 Fails:{Colors.END}")
        dag.mark_running("T2")
        dag.mark_failed("T2", "检查失败：物品损坏")
        print(f"  {Colors.RED}✗ T2 failed: 检查失败：物品损坏{Colors.END}")

        # Check propagation
        visualize_task_dag(dag, "After Failure")
        visualize_dag_progress(dag, "Progress After Failure")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(dag.nodes["T2"].status == TaskStatus.FAILED, "T2 is FAILED")
        viz.print_assertion(dag.nodes["T3"].status == TaskStatus.SKIPPED, "T3 is SKIPPED (propagated)")
        viz.print_assertion(dag.nodes["T2"].error_msg == "检查失败：物品损坏", "Error message preserved")
        viz.print_assertion(dag.is_completed(), "DAG is completed (with failures)")

        assert dag.nodes["T3"].status == TaskStatus.SKIPPED
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test Class: DAG Replan Support
# ═══════════════════════════════════════════════════════════════════════════

class TestDAGReplanVisual:
    """Visual tests for DAG replan functionality."""

    def test_subgraph_extraction(self):
        """
        Test Case: Extract failed subgraph for replan
        Expected: Failed and skipped tasks are extracted correctly
        """
        viz = FlowVisualizer("Replan - Subgraph Extraction")
        viz.print_header()

        # Create DAG: T1 → T2 → T3 → T4
        dag = TaskDAG(raw_input="子图提取测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="步骤1", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="步骤2", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.ARRANGE, verb="步骤3", dependencies=["T2"])
        t4 = TaskNode(task_id="T4", task_type=TaskType.TRANSPORT, verb="步骤4", dependencies=["T3"])

        for node in [t1, t2, t3, t4]:
            dag.add_node(node)

        # Execute T1, T2 succeeds, T3 fails
        dag.mark_completed("T1")
        dag.mark_completed("T2")
        dag.mark_failed("T3", "步骤3执行失败")

        print(f"\n{Colors.BOLD}📋 Original DAG (T3 failed):{Colors.END}")
        visualize_task_dag(dag, "Original DAG")

        # Extract failed subgraph
        print(f"\n{Colors.BOLD}🔹 Extract Failed Subgraph:{Colors.END}")
        viz.print_separator()

        failed_subgraph = dag.get_failed_subgraph()
        visualize_task_dag(failed_subgraph, "Failed Subgraph")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(len(failed_subgraph.nodes) == 2, "Subgraph has 2 nodes (T3, T4)")
        viz.print_assertion("T3" in failed_subgraph.nodes, "T3 (failed) in subgraph")
        viz.print_assertion("T4" in failed_subgraph.nodes, "T4 (skipped) in subgraph")
        viz.print_assertion("T1" not in failed_subgraph.nodes, "T1 (completed) not in subgraph")
        viz.print_assertion("T2" not in failed_subgraph.nodes, "T2 (completed) not in subgraph")

        assert len(failed_subgraph.nodes) == 2
        viz.print_summary(passed=True)

    def test_upstream_downstream_tasks(self):
        """
        Test Case: Get upstream and downstream tasks
        Expected: Correct task relationships identified
        """
        viz = FlowVisualizer("Replan - Upstream/Downstream")
        viz.print_header()

        # Create diamond DAG
        dag = TaskDAG(raw_input="上下游任务测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="入口", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="分支A", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.INVENTORY, verb="分支B", dependencies=["T1"])
        t4 = TaskNode(task_id="T4", task_type=TaskType.TRANSPORT, verb="汇合", dependencies=["T2", "T3"])
        t5 = TaskNode(task_id="T5", task_type=TaskType.DELIVERY, verb="出口", dependencies=["T4"])

        for node in [t1, t2, t3, t4, t5]:
            dag.add_node(node)

        print(f"\n{Colors.BOLD}📋 Diamond DAG:{Colors.END}")
        print(f"  T1 → [T2, T3] → T4 → T5")
        visualize_dag_structure(dag, "DAG Structure")

        # Test upstream
        print(f"\n{Colors.BOLD}🔹 Upstream Tasks:{Colors.END}")
        viz.print_separator()

        upstream_t4 = dag.get_upstream_tasks("T4")
        upstream_t5 = dag.get_upstream_tasks("T5")

        print(f"  {Colors.CYAN}Upstream of T4{Colors.END}: {upstream_t4}")
        print(f"  {Colors.CYAN}Upstream of T5{Colors.END}: {upstream_t5}")

        viz.print_assertion(upstream_t4 == {"T1", "T2", "T3"}, "T4 upstream: T1, T2, T3")
        viz.print_assertion(upstream_t5 == {"T1", "T2", "T3", "T4"}, "T5 upstream: all previous")

        # Test downstream
        print(f"\n{Colors.BOLD}🔹 Downstream Tasks:{Colors.END}")
        viz.print_separator()

        downstream_t1 = dag.get_downstream_tasks("T1")
        downstream_t2 = dag.get_downstream_tasks("T2")

        print(f"  {Colors.CYAN}Downstream of T1{Colors.END}: {downstream_t1}")
        print(f"  {Colors.CYAN}Downstream of T2{Colors.END}: {downstream_t2}")

        viz.print_assertion(downstream_t1 == {"T2", "T3", "T4", "T5"}, "T1 downstream: all following")
        viz.print_assertion(downstream_t2 == {"T4", "T5"}, "T2 downstream: T4, T5")

        assert upstream_t4 == {"T1", "T2", "T3"}
        viz.print_summary(passed=True)

    def test_subgraph_replacement(self):
        """
        Test Case: Replace failed subgraph with new plan
        Expected: DAG structure updated correctly
        """
        viz = FlowVisualizer("Replan - Subgraph Replacement")
        viz.print_header()

        # Create original DAG: T1 → T2 → T3
        dag = TaskDAG(raw_input="子图替换测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.TRANSPORT, verb="送出", dependencies=["T2"])

        for node in [t1, t2, t3]:
            dag.add_node(node)

        # T1 completes, T2 fails
        dag.mark_completed("T1")
        dag.mark_failed("T2", "检查失败")

        print(f"\n{Colors.BOLD}📋 Original DAG (T2 failed):{Colors.END}")
        visualize_task_dag(dag, "Before Replacement")

        # Create replacement subgraph: T2_NEW → T2_RETRY
        print(f"\n{Colors.BOLD}🔹 Creating Replacement Subgraph:{Colors.END}")
        viz.print_separator()

        new_dag = TaskDAG(raw_input="替换方案", nodes={}, edges=[], parse_confidence=0.8)
        t2_new = TaskNode(task_id="T2_NEW", task_type=TaskType.ARRANGE, verb="重新整理",
                         dependencies=[], raw_text="重新整理物品")
        t2_retry = TaskNode(task_id="T2_RETRY", task_type=TaskType.INVENTORY, verb="再次检查",
                           dependencies=["T2_NEW"], raw_text="再次检查")

        new_dag.add_node(t2_new)
        new_dag.add_node(t2_retry)

        visualize_task_dag(new_dag, "Replacement Subgraph")

        # Perform replacement
        print(f"\n{Colors.BOLD}🔹 Performing Replacement:{Colors.END}")
        viz.print_separator()

        old_task_ids = {"T2", "T3"}
        result = dag.replace_subgraph(old_task_ids, new_dag, connect_to=["T1"])

        viz.print_assertion(result, "Replacement succeeded")

        visualize_task_dag(dag, "After Replacement")
        visualize_dag_structure(dag, "New Structure")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion("T2" not in dag.nodes, "T2 removed")
        viz.print_assertion("T3" not in dag.nodes, "T3 removed")
        viz.print_assertion("T2_NEW" in dag.nodes, "T2_NEW added")
        viz.print_assertion("T2_RETRY" in dag.nodes, "T2_RETRY added")
        viz.print_assertion("T1" in dag.nodes["T2_NEW"].dependencies, "T2_NEW depends on T1")

        is_valid, errors = dag.validate_structure()
        viz.print_assertion(is_valid, "New DAG structure is valid")

        assert result
        assert is_valid
        viz.print_summary(passed=True)

    def test_versioned_dag_replan(self):
        """
        Test Case: Use VersionedTaskDAG for replan with history
        Expected: Version tracking and snapshots work correctly
        """
        viz = FlowVisualizer("Replan - Versioned DAG")
        viz.print_header()

        # Create initial DAG
        dag = TaskDAG(raw_input="版本化DAG测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查", dependencies=["T1"])

        dag.add_node(t1)
        dag.add_node(t2)

        # Wrap in VersionedTaskDAG
        versioned = VersionedTaskDAG(dag=dag)

        print(f"\n{Colors.BOLD}📋 Initial VersionedTaskDAG:{Colors.END}")
        visualize_replan_history(versioned, "Initial State")

        # Create snapshot
        print(f"\n{Colors.BOLD}🔹 Create Snapshot:{Colors.END}")
        viz.print_separator()

        snapshot = versioned.create_snapshot("Initial state before execution")
        print(f"  {Colors.GREEN}✓{Colors.END} Snapshot created: v{snapshot.version}")

        # Simulate failure and replan
        versioned.dag.mark_completed("T1")
        versioned.dag.mark_failed("T2", "检查失败")

        print(f"\n{Colors.BOLD}🔹 Simulate Failure and Replan:{Colors.END}")
        viz.print_separator()

        # Create replacement
        new_dag = TaskDAG(raw_input="替换方案", nodes={}, edges=[], parse_confidence=0.8)
        t2_alt = TaskNode(task_id="T2_ALT", task_type=TaskType.INVENTORY, verb="替代检查",
                         dependencies=[])
        new_dag.add_node(t2_alt)

        # Perform replan
        result = versioned.replan_failed_subgraph(new_dag, "T2检查失败，使用替代方案")

        viz.print_assertion(result, "Replan succeeded")

        visualize_replan_history(versioned, "After Replan")
        visualize_task_dag(versioned.dag, "Current DAG")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(versioned.version == 2, "Version incremented to 2")
        viz.print_assertion(len(versioned.snapshots) == 2, "2 snapshots (initial + before replan)")
        viz.print_assertion(len(versioned.replan_history) == 1, "1 replan record")
        viz.print_assertion("T2_ALT" in versioned.dag.nodes, "New task added")

        assert versioned.version == 2
        viz.print_summary(passed=True)

    def test_reset_failed_tasks(self):
        """
        Test Case: Reset failed tasks for retry
        Expected: Failed and skipped tasks reset to PENDING
        """
        viz = FlowVisualizer("Replan - Reset Failed Tasks")
        viz.print_header()

        # Create DAG with failure
        dag = TaskDAG(raw_input="重置测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="步骤1", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="步骤2", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.TRANSPORT, verb="步骤3", dependencies=["T2"])

        for node in [t1, t2, t3]:
            dag.add_node(node)

        # Simulate partial execution with failure
        dag.mark_completed("T1")
        dag.mark_failed("T2", "临时错误")

        print(f"\n{Colors.BOLD}📋 Before Reset:{Colors.END}")
        visualize_task_dag(dag, "DAG with Failure")
        visualize_dag_progress(dag, "Progress")

        # Reset failed tasks
        print(f"\n{Colors.BOLD}🔹 Reset Failed Tasks:{Colors.END}")
        viz.print_separator()

        reset_ids = dag.reset_failed_tasks()
        print(f"  {Colors.CYAN}Reset tasks{Colors.END}: {reset_ids}")

        visualize_task_dag(dag, "After Reset")
        visualize_dag_progress(dag, "Progress After Reset")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(set(reset_ids) == {"T2", "T3"}, "T2 and T3 were reset")
        viz.print_assertion(dag.nodes["T2"].status == TaskStatus.READY, "T2 is READY (deps satisfied)")
        viz.print_assertion(dag.nodes["T3"].status == TaskStatus.PENDING, "T3 is PENDING")
        viz.print_assertion(dag.nodes["T2"].error_msg is None, "Error message cleared")

        assert set(reset_ids) == {"T2", "T3"}
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test Class: DAG Visualization
# ═══════════════════════════════════════════════════════════════════════════

class TestDAGVisualizationVisual:
    """Visual tests for DAG visualization methods."""

    def test_ascii_visualization(self):
        """
        Test Case: Generate ASCII visualization of DAG
        Expected: Readable ASCII representation
        """
        viz = FlowVisualizer("Visualization - ASCII")
        viz.print_header()

        # Create a complex DAG
        dag = TaskDAG(raw_input="先拿红色盒子，同时检查质量和准备包装，最后送给顾客",
                      nodes={}, edges=[], parse_confidence=0.85)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取",
                      objects={"item": "红色盒子"}, dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查",
                      objects={"target": "质量"}, dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.ARRANGE, verb="准备",
                      objects={"target": "包装"}, dependencies=["T1"])
        t4 = TaskNode(task_id="T4", task_type=TaskType.DELIVERY, verb="送给",
                      objects={"recipient": "顾客"}, dependencies=["T2", "T3"])

        for node in [t1, t2, t3, t4]:
            dag.add_node(node)

        # Simulate partial execution
        dag.mark_completed("T1")
        dag.mark_running("T2")

        print(f"\n{Colors.BOLD}📋 ASCII Visualization:{Colors.END}")
        viz.print_separator()
        print(dag.to_ascii())

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        ascii_output = dag.to_ascii()
        viz.print_assertion("TaskDAG:" in ascii_output, "Contains header")
        viz.print_assertion("层级" in ascii_output, "Contains level info")
        viz.print_assertion("T1" in ascii_output, "Contains T1")
        viz.print_assertion("✓" in ascii_output, "Contains completed icon")
        viz.print_assertion("●" in ascii_output, "Contains running icon")

        assert "TaskDAG:" in ascii_output
        viz.print_summary(passed=True)

    def test_mermaid_visualization(self):
        """
        Test Case: Generate Mermaid diagram of DAG
        Expected: Valid Mermaid syntax
        """
        viz = FlowVisualizer("Visualization - Mermaid")
        viz.print_header()

        # Create DAG
        dag = TaskDAG(raw_input="Mermaid测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="拿取", dependencies=[])
        t2 = TaskNode(task_id="T2", task_type=TaskType.INVENTORY, verb="检查", dependencies=["T1"])
        t3 = TaskNode(task_id="T3", task_type=TaskType.TRANSPORT, verb="送出", dependencies=["T2"])

        for node in [t1, t2, t3]:
            dag.add_node(node)

        # Set different statuses
        dag.nodes["T1"].status = TaskStatus.COMPLETED
        dag.nodes["T2"].status = TaskStatus.RUNNING
        dag.nodes["T3"].status = TaskStatus.READY

        print(f"\n{Colors.BOLD}📋 Mermaid Diagram:{Colors.END}")
        viz.print_separator()
        mermaid = dag.to_mermaid()
        print(mermaid)

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion("graph TD" in mermaid, "Contains graph directive")
        viz.print_assertion("T1[" in mermaid, "Contains T1 node")
        viz.print_assertion("T1 --> T2" in mermaid, "Contains T1→T2 edge")
        viz.print_assertion("T2 --> T3" in mermaid, "Contains T2→T3 edge")
        viz.print_assertion("fill:#90EE90" in mermaid, "Contains completed style (green)")
        viz.print_assertion("fill:#87CEEB" in mermaid, "Contains running style (blue)")

        assert "graph TD" in mermaid
        viz.print_summary(passed=True)

    def test_dag_clone(self):
        """
        Test Case: Deep clone a DAG
        Expected: Clone is independent of original
        """
        viz = FlowVisualizer("Visualization - DAG Clone")
        viz.print_header()

        # Create original DAG
        original = TaskDAG(raw_input="克隆测试", nodes={}, edges=[], parse_confidence=0.9)

        t1 = TaskNode(task_id="T1", task_type=TaskType.DELIVERY, verb="原始任务", dependencies=[])
        original.add_node(t1)

        print(f"\n{Colors.BOLD}📋 Original DAG:{Colors.END}")
        visualize_task_dag(original, "Original")

        # Clone
        print(f"\n{Colors.BOLD}🔹 Clone DAG:{Colors.END}")
        viz.print_separator()

        cloned = original.clone()

        # Modify clone
        cloned.nodes["T1"].verb = "修改后的任务"
        cloned.nodes["T1"].status = TaskStatus.COMPLETED

        print(f"\n{Colors.BOLD}📋 After Modifying Clone:{Colors.END}")
        visualize_task_dag(original, "Original (unchanged)")
        visualize_task_dag(cloned, "Clone (modified)")

        print(f"\n{Colors.BOLD}Assertions:{Colors.END}")
        viz.print_assertion(original.nodes["T1"].verb == "原始任务", "Original unchanged")
        viz.print_assertion(cloned.nodes["T1"].verb == "修改后的任务", "Clone modified")
        viz.print_assertion(original.nodes["T1"].status == TaskStatus.PENDING, "Original status unchanged")
        viz.print_assertion(cloned.nodes["T1"].status == TaskStatus.COMPLETED, "Clone status modified")

        assert original.nodes["T1"].verb == "原始任务"
        assert cloned.nodes["T1"].verb == "修改后的任务"
        viz.print_summary(passed=True)
