#!/usr/bin/env python
"""
Standalone runner for L0 TaskDAGParser LLM tests.

Usage:
    # Using DashScope/Qwen (default)
    export DASHSCOPE_API_KEY=sk-your-api-key
    python tests/run_l0_llm_test.py

    # Using OpenAI
    export OPENAI_API_KEY=sk-your-api-key
    python tests/run_l0_llm_test.py --provider openai

Or run specific test:
    python tests/run_l0_llm_test.py single
    python tests/run_l0_llm_test.py serial
    python tests/run_l0_llm_test.py parallel
    python tests/run_l0_llm_test.py diamond
    python tests/run_l0_llm_test.py types
    python tests/run_l0_llm_test.py complex
    python tests/run_l0_llm_test.py all

Providers:
    --provider qwen    : Use DashScope/Qwen (default)
    --provider openai  : Use OpenAI API
"""
import os
import sys
import time

# Add project root to path
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

# Load .env file if exists
from brain.config.env import load_dotenv
load_dotenv()

from tests.utils import FlowVisualizer, Colors, NodeStatus
from brain.schemas.instruction import Instruction
from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType, TaskStatus
from brain.nodes.l0.task_dag_parser import TaskDAGParserNode


def get_llm_client(provider: str = "qwen"):
    """Get LLM client based on provider."""
    if provider == "openai":
        from brain.llm.openai_client import OpenAIChatClient
        if not os.getenv("OPENAI_API_KEY"):
            print(f"{Colors.RED}Error: OPENAI_API_KEY not set!{Colors.END}")
            sys.exit(1)
        return OpenAIChatClient.from_env()
    else:
        from brain.llm.qwen_client import QwenChatClient
        if not (os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY")):
            print(f"{Colors.RED}Error: DASHSCOPE_API_KEY not set!{Colors.END}")
            sys.exit(1)
        return QwenChatClient.from_env()


def visualize_task_dag(dag: TaskDAG, title: str = "Task DAG"):
    """Visualize a TaskDAG with colored output."""
    print(f"\n{Colors.BOLD}📊 {title}:{Colors.END}")
    if dag is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}raw_input{Colors.END}: \"{dag.raw_input[:80]}\"")
    print(f"  {Colors.CYAN}confidence{Colors.END}: {dag.parse_confidence}")
    print(f"  {Colors.CYAN}nodes{Colors.END}: {len(dag.nodes)} task(s)")
    print(f"  {Colors.CYAN}edges{Colors.END}: {len(dag.edges)} dependency(s)")

    for task_id, node in dag.nodes.items():
        deps_str = f" ← [{', '.join(node.dependencies)}]" if node.dependencies else ""
        print(f"    ○ {Colors.YELLOW}[{task_id}]{Colors.END} {node.task_type.value}: {node.verb}{deps_str}")
        if node.objects:
            print(f"       {Colors.GRAY}objects: {node.objects}{Colors.END}")
        if node.raw_text:
            print(f"       {Colors.GRAY}raw_text: \"{node.raw_text}\"{Colors.END}")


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
            print(f"    ○ [{task_id}] {node.task_type.value}: {node.verb}")
        if level_idx < len(levels) - 1:
            print(f"      {Colors.YELLOW}↓{Colors.END}")


def run_test(llm_client, content: str, test_name: str):
    """Run a single test case."""
    print(f"\n{'='*70}")
    print(f"{Colors.BOLD}Test: {test_name}{Colors.END}")
    print(f"{'='*70}")

    instruction = Instruction(
        type="voice",
        content=content,
        timestamp=time.time(),
        session_id=f"llm-test-{test_name}"
    )
    print(f"\n{Colors.CYAN}Input:{Colors.END} \"{content}\"")

    shared = {
        "current_instruction": instruction,
        "ports": {"llm": llm_client},
    }

    print(f"\n{Colors.BOLD}🔹 Calling LLM...{Colors.END}")
    start_time = time.time()

    parser = TaskDAGParserNode()
    prep_result = parser.prep(shared)
    dag = parser.exec(prep_result)

    elapsed = time.time() - start_time
    print(f"  {Colors.GREEN}✓ LLM call completed in {elapsed:.2f}s{Colors.END}")

    visualize_task_dag(dag, "LLM Parsed TaskDAG")
    visualize_dag_structure(dag, "DAG Structure")

    # Validate
    is_valid, errors = dag.validate_structure()
    print(f"\n{Colors.BOLD}Validation:{Colors.END}")
    if is_valid:
        print(f"  {Colors.GREEN}✓ DAG structure is valid{Colors.END}")
    else:
        print(f"  {Colors.RED}✗ DAG structure is invalid{Colors.END}")
        for err in errors:
            print(f"    {Colors.RED}Error: {err}{Colors.END}")

    return dag, is_valid


def test_single_task(llm_client):
    """Test single task parsing."""
    return run_test(llm_client, "帮我拿红色盒子", "Single Delivery Task")


def test_serial_dependencies(llm_client):
    """Test serial dependencies."""
    return run_test(
        llm_client,
        "先去货架拿红色盒子，然后检查一下质量，最后送到收银台",
        "Serial Dependencies"
    )


def test_parallel_tasks(llm_client):
    """Test parallel tasks."""
    return run_test(
        llm_client,
        "同时检查货架A和货架B的库存",
        "Parallel Tasks"
    )


def test_diamond_dag(llm_client):
    """Test diamond DAG structure."""
    return run_test(
        llm_client,
        "先拿红色盒子，然后同时检查质量和准备包装，最后送给顾客",
        "Diamond DAG"
    )


def test_various_types(llm_client):
    """Test various task types."""
    test_cases = [
        ("把蓝色杯子从桌子搬到厨房", "TRANSPORT"),
        ("整理一下货架上的商品", "ARRANGE"),
        ("清理一下地面", "MAINTENANCE"),
        ("带顾客去收银台", "GUIDE"),
        ("巡视一下仓库", "PATROL"),
        ("在门口等待", "STANDBY"),
    ]

    print(f"\n{'='*70}")
    print(f"{Colors.BOLD}Test: Various Task Types{Colors.END}")
    print(f"{'='*70}")

    all_passed = True
    for content, expected_type in test_cases:
        dag, is_valid = run_test(llm_client, content, f"Type: {expected_type}")
        if not is_valid:
            all_passed = False

    return None, all_passed


def test_complex_instruction(llm_client):
    """Test complex instruction."""
    return run_test(
        llm_client,
        "去仓库拿三个红色盒子，检查它们的质量，把合格的送到收银台，不合格的放回仓库",
        "Complex Instruction"
    )


def parse_args():
    """Parse command line arguments."""
    provider = "qwen"
    test_arg = "all"

    args = sys.argv[1:]
    i = 0
    while i < len(args):
        if args[i] == "--provider" and i + 1 < len(args):
            provider = args[i + 1]
            i += 2
        elif not args[i].startswith("--"):
            test_arg = args[i]
            i += 1
        else:
            i += 1

    return provider, test_arg


def main():
    provider, test_arg = parse_args()

    print(f"\n{Colors.BOLD}{'='*70}{Colors.END}")
    print(f"{Colors.BOLD}L0 TaskDAGParser LLM Integration Test{Colors.END}")
    print(f"{Colors.BOLD}{'='*70}{Colors.END}")

    llm_client = get_llm_client(provider)
    print(f"\n{Colors.GREEN}✓ LLM client initialized (provider: {provider}){Colors.END}")

    tests = {
        "single": test_single_task,
        "serial": test_serial_dependencies,
        "parallel": test_parallel_tasks,
        "diamond": test_diamond_dag,
        "types": test_various_types,
        "complex": test_complex_instruction,
    }

    if test_arg == "all":
        for name, test_func in tests.items():
            test_func(llm_client)
    elif test_arg in tests:
        tests[test_arg](llm_client)
    else:
        print(f"{Colors.RED}Unknown test: {test_arg}{Colors.END}")
        print(f"Available tests: {', '.join(tests.keys())}, all")
        sys.exit(1)

    print(f"\n{Colors.BOLD}{'='*70}{Colors.END}")
    print(f"{Colors.GREEN}All tests completed!{Colors.END}")
    print(f"{Colors.BOLD}{'='*70}{Colors.END}")


if __name__ == "__main__":
    main()
