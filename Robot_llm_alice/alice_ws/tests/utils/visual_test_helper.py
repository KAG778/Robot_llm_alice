# tests/utils/visual_test_helper.py
"""Test visualization utilities for L0/L0.5/L1 pipeline testing."""
from typing import Any, Dict, List, Optional
from dataclasses import dataclass
from enum import Enum


class Colors:
    """ANSI color codes for terminal output."""
    HEADER = '\033[95m'
    BLUE = '\033[94m'
    CYAN = '\033[96m'
    GREEN = '\033[92m'
    YELLOW = '\033[93m'
    RED = '\033[91m'
    BOLD = '\033[1m'
    UNDERLINE = '\033[4m'
    END = '\033[0m'
    GRAY = '\033[90m'


class NodeStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    SUCCESS = "success"
    FAILED = "failed"


@dataclass
class NodeTrace:
    """Trace information for a single node execution."""
    node_name: str
    input_data: Dict[str, Any]
    output_data: Any
    status: NodeStatus
    duration_ms: float = 0.0


class FlowVisualizer:
    """Visualize the flow of data through L0/L0.5/L1 pipeline."""

    def __init__(self, test_name: str):
        self.test_name = test_name
        self.traces: List[NodeTrace] = []

    def add_trace(self, trace: NodeTrace):
        """Add a node execution trace."""
        self.traces.append(trace)

    def print_header(self):
        """Print test header."""
        print(f"\n{'='*70}")
        print(f"{Colors.BOLD}{Colors.HEADER}🧪 TEST: {self.test_name}{Colors.END}")
        print(f"{'='*70}")

    def print_input(self, label: str, data: Any):
        """Print input data with formatting."""
        print(f"\n{Colors.CYAN}📥 {label}:{Colors.END}")
        self._print_data(data, indent=2)

    def print_output(self, label: str, data: Any):
        """Print output data with formatting."""
        print(f"\n{Colors.GREEN}📤 {label}:{Colors.END}")
        self._print_data(data, indent=2)

    def print_node_execution(self, node_name: str, status: NodeStatus):
        """Print node execution status."""
        status_icon = {
            NodeStatus.PENDING: "⏳",
            NodeStatus.RUNNING: "🔄",
            NodeStatus.SUCCESS: "✅",
            NodeStatus.FAILED: "❌"
        }
        status_color = {
            NodeStatus.PENDING: Colors.GRAY,
            NodeStatus.RUNNING: Colors.YELLOW,
            NodeStatus.SUCCESS: Colors.GREEN,
            NodeStatus.FAILED: Colors.RED
        }
        icon = status_icon.get(status, "❓")
        color = status_color.get(status, Colors.END)
        print(f"  {icon} {color}{node_name}{Colors.END} → {status.value}")

    def print_flow_diagram(self):
        """Print ASCII flow diagram of the pipeline."""
        print(f"\n{Colors.BOLD}📊 Pipeline Flow:{Colors.END}")
        print(f"{Colors.GRAY}{'─'*50}{Colors.END}")

        nodes = [
            ("L0", "IntentParser", "解析自然语言→抽象意图"),
            ("L0.5", "ContextSelector", "选择RAG/感知源"),
            ("L0.5", "WorldContextInjector", "注入世界上下文"),
            ("L1", "EntityLinker", "实体链接"),
            ("L1", "IntentRefiner", "意图精炼")
        ]

        for i, (layer, name, desc) in enumerate(nodes):
            prefix = "  ┌─" if i == 0 else "  ├─" if i < len(nodes)-1 else "  └─"
            connector = "│" if i < len(nodes)-1 else " "
            print(f"{prefix}[{Colors.BLUE}{layer}{Colors.END}] {Colors.BOLD}{name}{Colors.END}")
            print(f"  {connector}   {Colors.GRAY}{desc}{Colors.END}")
            if i < len(nodes)-1:
                print(f"  │   {Colors.YELLOW}↓{Colors.END}")

    def print_data_flow(self, stage: str, key: str, value: Any):
        """Print data flow between stages."""
        print(f"  {Colors.YELLOW}→{Colors.END} [{stage}] {Colors.CYAN}{key}{Colors.END}: ", end="")
        if isinstance(value, str) and len(value) > 50:
            print(f'"{value[:50]}..."')
        elif isinstance(value, (list, dict)):
            print(f"{type(value).__name__}({len(value)} items)")
        else:
            print(f"{value}")

    def print_assertion(self, condition: bool, message: str):
        """Print assertion result."""
        if condition:
            print(f"  {Colors.GREEN}✓{Colors.END} {message}")
        else:
            print(f"  {Colors.RED}✗{Colors.END} {message}")

    def print_separator(self, char: str = "─", length: int = 50):
        """Print a separator line."""
        print(f"{Colors.GRAY}{char * length}{Colors.END}")

    def print_summary(self, passed: bool):
        """Print test summary."""
        print(f"\n{Colors.GRAY}{'─'*50}{Colors.END}")
        if passed:
            print(f"{Colors.GREEN}{Colors.BOLD}✅ TEST PASSED{Colors.END}")
        else:
            print(f"{Colors.RED}{Colors.BOLD}❌ TEST FAILED{Colors.END}")
        print(f"{'='*70}\n")

    def _print_data(self, data: Any, indent: int = 0):
        """Recursively print data with indentation."""
        prefix = " " * indent
        if data is None:
            print(f"{prefix}{Colors.GRAY}None{Colors.END}")
        elif isinstance(data, dict):
            if not data:
                print(f"{prefix}{Colors.GRAY}{{}}{Colors.END}")
            else:
                for k, v in data.items():
                    if isinstance(v, (dict, list)):
                        print(f"{prefix}{Colors.CYAN}{k}{Colors.END}:")
                        self._print_data(v, indent + 2)
                    else:
                        print(f"{prefix}{Colors.CYAN}{k}{Colors.END}: {v}")
        elif isinstance(data, list):
            if not data:
                print(f"{prefix}{Colors.GRAY}[]{Colors.END}")
            else:
                for i, item in enumerate(data):
                    print(f"{prefix}[{i}]:")
                    self._print_data(item, indent + 2)
        elif hasattr(data, 'model_dump'):
            # Pydantic model
            self._print_data(data.model_dump(), indent)
        elif hasattr(data, '__dict__'):
            self._print_data(vars(data), indent)
        else:
            print(f"{prefix}{data}")


def visualize_intent_sequence(intent_seq, title: str = "Intent Sequence"):
    """Visualize an AbstractIntentSequence."""
    print(f"\n{Colors.BOLD}🎯 {title}:{Colors.END}")
    if intent_seq is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}raw_input{Colors.END}: \"{intent_seq.raw_input}\"")
    print(f"  {Colors.CYAN}confidence{Colors.END}: {intent_seq.parse_confidence}")
    print(f"  {Colors.CYAN}intents{Colors.END}:")

    for intent in intent_seq.intents:
        print(f"    ┌─ seq: {intent.seq}")
        print(f"    │  type: {Colors.YELLOW}{intent.type.value}{Colors.END}")
        print(f"    │  verb: {intent.verb}")
        print(f"    └─ args: {intent.args}")


def visualize_context_selection(ctx_sel, title: str = "Context Selection"):
    """Visualize a ContextSelection."""
    print(f"\n{Colors.BOLD}🔍 {title}:{Colors.END}")
    if ctx_sel is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}RAG sources{Colors.END}: {ctx_sel.selected_rags or '(none)'}")
    print(f"  {Colors.CYAN}Perception sources{Colors.END}: {ctx_sel.selected_perceptions or '(none)'}")
    if ctx_sel.reasoning:
        print(f"  {Colors.CYAN}reasoning{Colors.END}: {ctx_sel.reasoning}")


def visualize_aligned_sequence(aligned_seq, title: str = "Aligned Intent Sequence"):
    """Visualize an AlignedIntentSequence."""
    print(f"\n{Colors.BOLD}🔗 {title}:{Colors.END}")
    if aligned_seq is None:
        print(f"  {Colors.GRAY}(None){Colors.END}")
        return

    print(f"  {Colors.CYAN}intents{Colors.END}: {len(aligned_seq.intents)} item(s)")
    for intent in aligned_seq.intents:
        print(f"    → [{intent.type.value}] {intent.verb} {intent.args}")

    print(f"  {Colors.CYAN}aligned_entities{Colors.END}:")
    if not aligned_seq.aligned_entities:
        print(f"    {Colors.GRAY}(none){Colors.END}")
    else:
        for name, entity in aligned_seq.aligned_entities.items():
            print(f"    {Colors.YELLOW}{name}{Colors.END}:")
            print(f"      world_id: {entity.world_id or '(unknown)'}")
            print(f"      position: {entity.position or '(unknown)'}")
            print(f"      confidence: {entity.confidence}")


def visualize_confidence_trigger(intent, confidence: float, perceptions: list, need_llm: bool):
    """可视化置信度触发机制的决策过程"""
    print(f"\n{Colors.BOLD}📊 置信度触发分析:{Colors.END}")
    print(f"  {Colors.CYAN}意图类型{Colors.END}: {intent.type.value}")
    print(f"  {Colors.CYAN}动词{Colors.END}: {intent.verb}")
    print(f"  {Colors.CYAN}参数{Colors.END}: {intent.args}")
    print(f"  {Colors.GRAY}{'─'*40}{Colors.END}")

    # 置信度条
    bar_len = 20
    filled = int(confidence * bar_len)
    bar = "█" * filled + "░" * (bar_len - filled)
    color = Colors.GREEN if confidence >= 0.7 else Colors.YELLOW if confidence >= 0.5 else Colors.RED
    print(f"  {Colors.CYAN}置信度{Colors.END}: [{color}{bar}{Colors.END}] {confidence:.2f}")

    # 感知配置
    print(f"  {Colors.CYAN}感知配置{Colors.END}: {perceptions or '(无)'}")

    # 决策结果
    if need_llm:
        print(f"  {Colors.YELLOW}⚠ 决策{Colors.END}: 需要 LLM 复核")
    else:
        print(f"  {Colors.GREEN}✓ 决策{Colors.END}: 使用规则表（快速路径）")


def visualize_two_branch_execution(branch1_result: dict, branch2_result: dict):
    """可视化两分支并发执行结果"""
    print(f"\n{Colors.BOLD}🔀 两分支并发执行:{Colors.END}")
    print(f"  {Colors.GRAY}{'─'*50}{Colors.END}")

    # 分支1：置信度 → 感知
    print(f"  {Colors.BLUE}┌─ 分支1: 置信度 → 感知（串行）{Colors.END}")
    ctx_sel = branch1_result.get("context_selection")
    if ctx_sel:
        print(f"  │  {Colors.CYAN}RAGs{Colors.END}: {ctx_sel.selected_rags}")
        print(f"  │  {Colors.CYAN}Perceptions{Colors.END}: {ctx_sel.selected_perceptions}")
        print(f"  │  {Colors.CYAN}Reasoning{Colors.END}: {ctx_sel.reasoning}")
    perc_results = branch1_result.get("perception_results", {})
    print(f"  │  {Colors.CYAN}感知数据{Colors.END}: {len(perc_results)} 项")
    print(f"  └─ {Colors.GREEN}✓ 完成{Colors.END}")

    print(f"  {Colors.GRAY}│{Colors.END}")

    # 分支2：RAG 并发
    print(f"  {Colors.BLUE}┌─ 分支2: RAG 并发查询{Colors.END}")
    rag_results = branch2_result.get("rag_results", {})
    for rag_name, hits in rag_results.items():
        print(f"  │  {Colors.CYAN}{rag_name}{Colors.END}: {len(hits)} 条结果")
    if not rag_results:
        print(f"  │  {Colors.GRAY}(无 RAG 端口){Colors.END}")
    print(f"  └─ {Colors.GREEN}✓ 完成{Colors.END}")

    print(f"  {Colors.GRAY}{'─'*50}{Colors.END}")
    print(f"  {Colors.YELLOW}↓ 结果融合{Colors.END}")
