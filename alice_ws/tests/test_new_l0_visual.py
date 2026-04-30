# tests/test_new_l0_visual.py
"""
新 L0 系统可视化测试
====================
测试新的 L0/L0.5 流水线，包含置信度触发机制和两分支并发执行。

新流水线架构:
  [L0] IntentParser → [L0.5] WorldContextInjector(置信度+并发) → [L1] EntityLinker → [L1] IntentRefiner

关键特性:
  1. 置信度触发机制: 高置信度用规则表，低置信度调用 LLM
  2. 两分支并发: 分支1(置信度→感知) 与 分支2(RAG查询) 并行执行
  3. 结果融合: 合并两分支结果生成 AlignedIntentSequence

运行: pytest tests/test_new_l0_visual.py -v -s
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
    visualize_confidence_trigger,
    visualize_two_branch_execution,
)
from brain.schemas.instruction import Instruction
from brain.schemas.abstract_intent import AbstractIntent, AbstractIntentSequence, IntentType
from brain.schemas.context_selection import ContextSelection, AlignedIntentSequence
from brain.nodes.l0.intent_parser import IntentParserNode
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode
from brain.config.perception_library import calc_confidence_and_trigger


class TestNewL0PipelineVisual:
    """新 L0 系统流水线可视化测试"""

    def _print_new_flow_diagram(self):
        """打印新的流水线架构图"""
        print(f"\n{Colors.BOLD}📊 新 L0 流水线架构:{Colors.END}")
        print(f"{Colors.GRAY}{'─'*60}{Colors.END}")
        print(f"""
  {Colors.CYAN}用户输入{Colors.END}
      │
      ▼
  ┌─────────────────────────────────────────┐
  │ {Colors.BLUE}[L0]{Colors.END} IntentParserNode                   │
  │     解析自然语言 → AbstractIntentSequence │
  └─────────────────────────────────────────┘
      │
      ▼
  ┌─────────────────────────────────────────────────────────┐
  │ {Colors.BLUE}[L0.5]{Colors.END} WorldContextInjectorNode                        │
  │                                                         │
  │  ┌─────────────────────┐    ┌─────────────────────┐    │
  │  │ {Colors.YELLOW}分支1: 置信度→感知{Colors.END}  │    │ {Colors.YELLOW}分支2: RAG并发{Colors.END}    │    │
  │  │  calc_confidence()  │    │  query_all_rags()   │    │
  │  │        ↓            │    │        ↓            │    │
  │  │  rule/LLM select    │    │  semantic_rag       │    │
  │  │        ↓            │    │  ontology_rag       │    │
  │  │  perception_fetch() │    │  sop_rag            │    │
  │  └─────────┬───────────┘    └──────────┬──────────┘    │
  │            └──────────┬───────────────┘                │
  │                       ▼                                │
  │              {Colors.GREEN}结果融合 → AlignedIntentSequence{Colors.END}          │
  └─────────────────────────────────────────────────────────┘
      │
      ▼
  ┌─────────────────────────────────────────┐
  │ {Colors.BLUE}[L1]{Colors.END} EntityLinker → IntentRefiner        │
  └─────────────────────────────────────────┘
""")
        print(f"{Colors.GRAY}{'─'*60}{Colors.END}")
