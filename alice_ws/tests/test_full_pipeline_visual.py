# tests/test_full_pipeline_visual.py
"""
L0-L1-L2-L3 完整流水线可视化测试
================================
测试从用户输入到 Skill 执行的完整流水线。

完整流水线架构:
  [L0] TaskDAGParser → WorldContextInjector (置信度+并发)
      ↓
  [L1] EntityLinker → IntentRefiner → SkillDAGBuilder → SkillParamBinder
      ↓
  [L2] SkillDAGValidator → SafetyValidator (静态验证)
      ↓
  [L3] SkillScheduler → RuntimePreconditionChecker → SkillExecutor → FeedbackHandler

关键特性:
  1. L0: 自然语言解析 + 世界模型注入 (置信度触发机制)
  2. L1: 实体链接 + 意图精炼 + Skill DAG 构建 (0-1 次 LLM)
  3. L2: 静态验证 (DAG 结构、参数完整性、安全约束)
  4. L3: 运行时调度与执行 (状态机管理、前置条件检查、反馈处理)

运行: pytest tests/test_full_pipeline_visual.py -v -s
"""
import time
import pytest
from typing import Dict, List, Any, Optional

from tests.utils import FlowVisualizer, Colors, NodeStatus

# L0 层
from brain.schemas.instruction import Instruction, InstructionType
from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType, TaskStatus
from brain.schemas.context_selection import ContextSelection, AlignedTaskDAG, AlignedEntity
from brain.nodes.l0.task_dag_parser import TaskDAGParserNode
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode

# L1 层
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode
from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode

# L2 层
from brain.nodes.l2.skill_dag_validator import SkillDAGValidatorNode, ValidationResult
from brain.nodes.l2.safety_validator import SafetyValidatorNode

# L3 层
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType, SkillStatus
from brain.schemas.state import BrainState, BrainStatus
from brain.nodes.l3.skill_scheduler import SkillSchedulerNode
from brain.nodes.l3.skill_executor import SkillExecutorNode


class TestFullPipelineVisual:
    """L0-L1-L2-L3 完整流水线可视化测试"""

    def _print_full_pipeline_diagram(self):
        """打印完整流水线架构图"""
        print(f"\n{Colors.BOLD}📊 L0-L1-L2-L3 完整流水线架构:{Colors.END}")
        print(f"{Colors.GRAY}{'═'*80}{Colors.END}")
        print(f"""
  {Colors.CYAN}用户输入: "把红色盒子拿给小明"{Colors.END}
      │
      ▼
  ┌─────────────────────────────────────────���───────────────────────────────────┐
  │ {Colors.BLUE}[L0]{Colors.END} 自然语言解析 + 世界模型注入                                           │
  │                                                                             │
  │  ┌─────────────────────────┐    ┌─────────────────────────────────────────┐ │
  │  │ {Colors.YELLOW}TaskDAGParserNode{Colors.END}      │    │ {Colors.YELLOW}WorldContextInjectorNode{Colors.END}              │ │
  │  │  • 指令 → TaskDAG       │ →  │  • 置信度触发机制                       │ │
  │  │  • LLM 解析任务结构     │    │  • 分支1: 置信度→感知 (串行)            │ │
  │  │                         │    │  • 分支2: RAG并发查询                   │ │
  │  └─────────────────────────┘    │  • 结果融合 → AlignedTaskDAG            │ │
  │                                 └─────────────────────────────────────────┘ │
  │  输出: TaskDAG + AlignedTaskDAG                                             │
  └─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
  ┌─────────────────────────────────────────────────────────────────────────────┐
  │ {Colors.BLUE}[L1]{Colors.END} 实体链接 + 意图精炼 + Skill DAG 构建 (0-1 次 LLM)                     │
  │                                                                             │
  │  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐  ┌───────────────┐ │
  │  │{Colors.YELLOW}EntityLinker{Colors.END}   │→ │{Colors.YELLOW}IntentRefiner{Colors.END}  │→ │{Colors.YELLOW}SkillDAGBuilder{Colors.END}│→ │{Colors.YELLOW}ParamBinder{Colors.END}    │ │
  │  │ • 实体→世界ID │  │ • 意图消歧    │  │ • 模板匹配    │  │ • $item→实体 │ │
  │  │ • 位置注入    │  │ • 上下文补全  │  │ • 置信度>=0.7 │  │ • 位置注入   │ │
  │  └───────────────┘  └───────────────┘  │   直接用模板  │  └───────────────┘ │
  │                                        │ • 置信度<0.7  │                    │
  │                                        │   LLM 调整    │                    │
  │                                        └───────────────┘                    │
  │  输出: TaskNode.skill_dag (SkillDAG)                                        │
  └─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
  ┌─────────────────────────────────────────────────────────────────────────────┐
  │ {Colors.BLUE}[L2]{Colors.END} 静态验证层 (0 次 LLM)                                                 │
  │                                                                             │
  │  ┌───────────────────────────────┐    ┌───────────────────────────────┐     │
  │  │ {Colors.YELLOW}SkillDAGValidatorNode{Colors.END}        │    │ {Colors.YELLOW}SafetyValidatorNode{Colors.END}          │     │
  │  │  • DAG 结构验证 (无环)        │ →  │  • 静态安全约束              │     │
  │  │  • 参数完整性检查             │    │  • 物体重量/可抓取性         │     │
  │  │  • 依赖关系验证               │    │  • 目标位置有效性            │     │
  │  │  • 占位符绑定检查             │    │                              │     │
  │  └───────────────────────────────┘    └───────────────────────────────┘     │
  │                                                                             │
  │  输出: valid | invalid_structure | missing_params | safety_violation        │
  └─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
  ┌─────────────────────────────────────────────────────────────────────────────┐
  │ {Colors.BLUE}[L3]{Colors.END} 执行调度层 (0 次 LLM)                                                 │
  │                                                                             │
  │  ┌─────────────────┐  ┌─────────────────┐  ┌─────────────────┐              │
  │  │ {Colors.YELLOW}SkillScheduler{Colors.END}  │→ │ {Colors.YELLOW}RuntimeChecker{Colors.END}   │→ │ {Colors.YELLOW}SkillExecutor{Colors.END}   │              │
  │  │ • 获取 ready    │  │ • 动态前置条件 │  │ • Skill→Action │              │
  │  │ • 状态机管理    │  │ • gripper_empty│  │ • 发送Controller│              │
  │  └─────────────────┘  └─────────────────┘  └─────────────────┘              │
  │           │                                         │                       │
  │           └─────────────────────────────────────────┘                       │
  │                              ↓                                              │
  │                    ┌─────────────────┐                                      │
  │                    │ {Colors.YELLOW}FeedbackHandler{Colors.END} │                                      │
  │                    │ • 处理反馈      │                                      │
  │                    │ • Skill 级重试  │                                      │
  │                    └─────────────────┘                                      │
  └─────────────────────────────────────────────────────────────────────────────┘
      │
      ▼
  {Colors.GREEN}任务完成{Colors.END}
""")
        print(f"{Colors.GRAY}{'═'*80}{Colors.END}")

    def _visualize_task_dag(self, task_dag: TaskDAG, indent: int = 4):
        """可视化 Task DAG"""
        prefix = " " * indent
        print(f"\n{prefix}{Colors.BOLD}Task DAG 结构:{Colors.END}")
        print(f"{prefix}{Colors.GRAY}{'─'*50}{Colors.END}")

        if not task_dag or not task_dag.nodes:
            print(f"{prefix}  {Colors.GRAY}(空){Colors.END}")
            return

        print(f"{prefix}  raw_input: \"{task_dag.raw_input}\"")
        print(f"{prefix}  parse_confidence: {task_dag.parse_confidence:.2f}")
        print(f"{prefix}  tasks:")

        for task_id, node in task_dag.nodes.items():
            status_icon = self._status_icon(node.status)
            deps_str = f" ← [{', '.join(node.dependencies)}]" if node.dependencies else ""
            print(f"{prefix}    {status_icon} [{task_id}] {Colors.CYAN}{node.task_type.value}{Colors.END}: {node.verb}{deps_str}")
            if node.objects:
                obj_str = ", ".join(f"{k}={v}" for k, v in node.objects.items())
                print(f"{prefix}         objects: {obj_str}")

    def _visualize_skill_dag(self, skill_dag: SkillDAG, indent: int = 4):
        """可视化 Skill DAG"""
        prefix = " " * indent
        print(f"\n{prefix}{Colors.BOLD}Skill DAG 结构:{Colors.END}")
        print(f"{prefix}{Colors.GRAY}{'─'*50}{Colors.END}")

        if not skill_dag or not skill_dag.nodes:
            print(f"{prefix}  {Colors.GRAY}(空){Colors.END}")
            return

        # 按层级显示
        levels = skill_dag._topological_levels()
        for level_idx, level_nodes in enumerate(levels):
            print(f"{prefix}  层级 {level_idx}:")
            for skill_id in level_nodes:
                node = skill_dag.nodes[skill_id]
                status_icon = skill_dag._status_icon(node.status)
                deps_str = f" ← [{', '.join(node.dependencies)}]" if node.dependencies else ""
                print(f"{prefix}    {status_icon} [{skill_id}] {Colors.CYAN}{node.skill_type.value}{Colors.END}{deps_str}")
                if node.params:
                    params_str = ", ".join(f"{k}={v}" for k, v in node.params.items())
                    print(f"{prefix}         params: {params_str}")

        # 显示边
        if skill_dag.edges:
            edge_strs = [f"{f}→{t}" for f, t in skill_dag.edges]
            print(f"{prefix}  依赖关系: {', '.join(edge_strs)}")

    def _status_icon(self, status) -> str:
        """状态图标"""
        icons = {
            TaskStatus.PENDING: "○",
            TaskStatus.READY: "◎",
            TaskStatus.RUNNING: "●",
            TaskStatus.COMPLETED: "✓",
            TaskStatus.FAILED: "✗",
            TaskStatus.SKIPPED: "⊘",
        }
        return icons.get(status, "?")

    # ==================== L0 层测试 ====================

    def test_l0_task_dag_parser_visual(self):
        """L0: TaskDAGParser 可视化测试 - 自然语言解析"""
        viz = FlowVisualizer("L0 TaskDAGParser - 自然语言解析")
        viz.print_header()

        print(f"\n{Colors.BOLD}📥 输入:{Colors.END}")
        instruction = Instruction(
            type=InstructionType.TEXT,
            content="把红色盒子拿给小明",
            timestamp=time.time(),
            session_id="test_session_001",
        )
        print(f"  Instruction: \"{instruction.content}\"")

        # 执行解析 (无 LLM，使用 fallback)
        print(f"\n{Colors.BOLD}🔄 执行 TaskDAGParserNode (fallback 模式)...{Colors.END}")
        parser = TaskDAGParserNode()
        shared = {"current_instruction": instruction, "ports": {}}

        prep_res = parser.prep(shared)
        exec_res = parser.exec(prep_res)
        parser.post(shared, prep_res, exec_res)

        # 可视化结果
        task_dag = shared.get("task_dag")
        print(f"\n{Colors.BOLD}📤 输出:{Colors.END}")
        self._visualize_task_dag(task_dag)

        # 验证
        print(f"\n{Colors.BOLD}✅ 验证:{Colors.END}")
        has_task_dag = task_dag is not None
        viz.print_assertion(has_task_dag, "TaskDAG 已创建")

        if has_task_dag:
            has_nodes = len(task_dag.nodes) > 0
            viz.print_assertion(has_nodes, f"TaskDAG 包含 {len(task_dag.nodes)} 个任务")

        viz.print_summary(has_task_dag)
        assert has_task_dag

    def test_l0_world_context_injector_visual(self):
        """L0: WorldContextInjector 可视化测试 - 世界模型注入"""
        viz = FlowVisualizer("L0 WorldContextInjector - 世界模型注入")
        viz.print_header()

        # 准备 TaskDAG
        task_dag = TaskDAG(
            raw_input="把红色盒子拿给小明",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿给",
                    objects={"item": "红色盒子", "recipient": "小明"},
                    raw_text="把红色盒子拿给小明",
                    confidence=0.85,
                )
            },
            edges=[],
            parse_confidence=0.85,
        )

        print(f"\n{Colors.BOLD}📥 输入 TaskDAG:{Colors.END}")
        self._visualize_task_dag(task_dag)

        # 执行世界模型注入
        print(f"\n{Colors.BOLD}🔄 执行 WorldContextInjectorNode...{Colors.END}")
        injector = WorldContextInjectorNode()
        shared = {
            "task_dag": task_dag,
            "ports": {},
            "Physical_Snapshot": {
                "objects": {"box_001": {"position": [1.5, 2.0, 0.8], "type": "box"}},
                "grasped_object": None,
            },
        }

        prep_res = injector.prep(shared)
        exec_res = injector.exec(prep_res)
        injector.post(shared, prep_res, exec_res)

        # 可视化结果
        aligned_dag = shared.get("aligned_task_dag")
        print(f"\n{Colors.BOLD}📤 输出:{Colors.END}")
        if aligned_dag:
            print(f"  AlignedTaskDAG 创建成功")
            if aligned_dag.context_selection:
                ctx = aligned_dag.context_selection
                print(f"  ContextSelection:")
                print(f"    selected_rags: {ctx.selected_rags}")
                print(f"    selected_perceptions: {ctx.selected_perceptions}")
                print(f"    reasoning: {ctx.reasoning}")
            if aligned_dag.aligned_entities:
                print(f"  AlignedEntities: {list(aligned_dag.aligned_entities.keys())}")

        # 验证
        print(f"\n{Colors.BOLD}✅ 验证:{Colors.END}")
        has_aligned = aligned_dag is not None
        viz.print_assertion(has_aligned, "AlignedTaskDAG 已创建")

        if has_aligned:
            has_ctx = aligned_dag.context_selection is not None
            viz.print_assertion(has_ctx, "ContextSelection 已生成")

        viz.print_summary(has_aligned)
        assert has_aligned

    # ==================== L1 层测试 ====================

    def test_l1_skill_dag_builder_visual(self):
        """L1: SkillDAGBuilder 可视化测试 - 模板匹配与 Skill DAG 构建"""
        viz = FlowVisualizer("L1 SkillDAGBuilder - 模板匹配与 Skill DAG 构建")
        viz.print_header()

        # 准备测试数据: TaskDAG
        task_dag = TaskDAG(
            raw_input="把红色盒子拿给小明",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿给",
                    objects={"item": "红色盒子", "recipient": "小明"},
                    raw_text="把红色盒子拿给小明",
                    confidence=0.85,
                )
            },
            edges=[],
            parse_confidence=0.85,
        )

        print(f"\n{Colors.BOLD}📥 输入 TaskDAG:{Colors.END}")
        self._visualize_task_dag(task_dag)

        # 执行 SkillDAGBuilder
        print(f"\n{Colors.BOLD}🔄 执行 SkillDAGBuilderNode...{Colors.END}")
        builder = SkillDAGBuilderNode(llm_client=None, confidence_threshold=0.7)
        shared = {"task_dag": task_dag}

        prep_res = builder.prep(shared)
        exec_res = builder.exec(prep_res)
        builder.post(shared, prep_res, exec_res)

        # 可视化结果
        print(f"\n{Colors.BOLD}📤 输出 Skill DAG:{Colors.END}")
        if "task_skill_dags" in exec_res:
            for result in exec_res["task_skill_dags"]:
                task_id = result["task_id"]
                skill_dag = result["skill_dag"]
                print(f"\n  {Colors.YELLOW}Task {task_id} → Skill DAG:{Colors.END}")
                print(f"    template_used: {result['template_used']}")
                print(f"    llm_adjusted: {result['llm_adjusted']}")
                print(f"    confidence: {result['confidence']:.2f}")

                if skill_dag:
                    self._visualize_skill_dag(skill_dag)

        # 验证
        print(f"\n{Colors.BOLD}✅ 验证:{Colors.END}")
        task_node = shared["task_dag"].nodes["T1"]
        has_skill_dag = task_node.skill_dag is not None
        viz.print_assertion(has_skill_dag, "TaskNode.skill_dag 已填充")

        if has_skill_dag:
            skill_dag = task_node.skill_dag
            viz.print_assertion(len(skill_dag.nodes) > 0, f"Skill DAG 包含 {len(skill_dag.nodes)} 个节点")
            viz.print_assertion(skill_dag.template_used is not None, f"使用模板: {skill_dag.template_used}")
            viz.print_assertion(not skill_dag.llm_adjusted, "未使用 LLM 调整 (高置信度)")

        viz.print_summary(has_skill_dag)
        assert has_skill_dag

    # ==================== L2 层测试 ====================

    def test_l2_skill_dag_validator_visual(self):
        """L2: SkillDAGValidator 可视化测试 - DAG 结构与参数验证"""
        viz = FlowVisualizer("L2 SkillDAGValidator - DAG 结构与参数验证")
        viz.print_header()

        print(f"\n{Colors.BOLD}🔍 L2 静态验证测试场景:{Colors.END}")
        print(f"{Colors.GRAY}{'─'*60}{Colors.END}")

        # 场景1: 有效的 Skill DAG
        print(f"\n  {Colors.YELLOW}场景1: 有效的 Skill DAG{Colors.END}")
        valid_skill_dag = SkillDAG(
            task_id="T1",
            nodes={
                "S1": SkillNode(
                    skill_id="S1",
                    skill_type=SkillType.LOCATE,
                    params={"target": "box_001"},
                    dependencies=[],
                ),
                "S2": SkillNode(
                    skill_id="S2",
                    skill_type=SkillType.NAVIGATE,
                    params={"target": [1.5, 2.0, 0.0]},
                    dependencies=["S1"],
                ),
                "S3": SkillNode(
                    skill_id="S3",
                    skill_type=SkillType.PICK,
                    params={"object": "box_001"},
                    dependencies=["S2"],
                ),
            },
            edges=[("S1", "S2"), ("S2", "S3")],
            template_used="standard_delivery",
            confidence=0.9,
        )

        task_dag_valid = TaskDAG(
            raw_input="拿盒子",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿",
                    objects={"item": "box_001"},
                    skill_dag=valid_skill_dag,
                )
            },
        )

        self._visualize_skill_dag(valid_skill_dag, indent=4)

        validator = SkillDAGValidatorNode()
        shared = {"task_dag": task_dag_valid, "Physical_Snapshot": {"objects": {}}}
        prep_res = validator.prep(shared)
        exec_res = validator.exec(prep_res)
        validator.post(shared, prep_res, exec_res)

        result1 = exec_res.get("results", [{}])[0].get("result", "unknown")
        print(f"\n    验证结果: {Colors.GREEN if result1 == 'valid' else Colors.RED}{result1}{Colors.END}")
        viz.print_assertion(result1 == "valid", "有效 DAG 验证通过")

        # 场景2: 缺少参数的 Skill DAG
        print(f"\n  {Colors.YELLOW}场景2: 缺少参数的 Skill DAG{Colors.END}")
        invalid_skill_dag = SkillDAG(
            task_id="T2",
            nodes={
                "S1": SkillNode(
                    skill_id="S1",
                    skill_type=SkillType.PICK,
                    params={},  # 缺少 object 参数
                    dependencies=[],
                ),
            },
            edges=[],
        )

        task_dag_invalid = TaskDAG(
            raw_input="拿东西",
            nodes={
                "T2": TaskNode(
                    task_id="T2",
                    task_type=TaskType.DELIVERY,
                    verb="拿",
                    objects={},
                    skill_dag=invalid_skill_dag,
                )
            },
        )

        self._visualize_skill_dag(invalid_skill_dag, indent=4)

        shared2 = {"task_dag": task_dag_invalid, "Physical_Snapshot": {"objects": {}}}
        prep_res2 = validator.prep(shared2)
        exec_res2 = validator.exec(prep_res2)

        result2 = exec_res2.get("results", [{}])[0].get("result", "unknown")
        errors2 = exec_res2.get("results", [{}])[0].get("errors", [])
        print(f"\n    验证结果: {Colors.RED}{result2}{Colors.END}")
        if errors2:
            print(f"    错误: {errors2[0]}")
        viz.print_assertion(result2 == "missing_params", "缺少参数检测正确")

        all_passed = result1 == "valid" and result2 == "missing_params"
        viz.print_summary(all_passed)
        assert all_passed

    # ==================== L3 层测试 ====================

    def test_l3_skill_scheduler_visual(self):
        """L3: SkillScheduler 可视化测试 - Skill 调度"""
        viz = FlowVisualizer("L3 SkillScheduler - Skill 调度")
        viz.print_header()

        print(f"\n{Colors.BOLD}🎛️ L3 Skill 调度测试:{Colors.END}")
        print(f"{Colors.GRAY}{'─'*60}{Colors.END}")

        # 准备带 SkillDAG 的 TaskDAG
        skill_dag = SkillDAG(
            task_id="T1",
            nodes={
                "S1": SkillNode(
                    skill_id="S1",
                    skill_type=SkillType.LOCATE,
                    params={"target": "box_001"},
                    dependencies=[],
                    status=SkillStatus.PENDING,
                ),
                "S2": SkillNode(
                    skill_id="S2",
                    skill_type=SkillType.NAVIGATE,
                    params={"target": [1.5, 2.0, 0.0]},
                    dependencies=["S1"],
                    status=SkillStatus.PENDING,
                ),
                "S3": SkillNode(
                    skill_id="S3",
                    skill_type=SkillType.PICK,
                    params={"object": "box_001"},
                    dependencies=["S2"],
                    status=SkillStatus.PENDING,
                ),
            },
            edges=[("S1", "S2"), ("S2", "S3")],
        )

        task_dag = TaskDAG(
            raw_input="拿盒子",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿",
                    objects={"item": "box_001"},
                    skill_dag=skill_dag,
                    status=TaskStatus.PENDING,
                )
            },
        )

        print(f"\n  {Colors.YELLOW}初始状态:{Colors.END}")
        self._visualize_skill_dag(skill_dag, indent=4)

        # 执行调度
        scheduler = SkillSchedulerNode()
        shared = {
            "task_dag": task_dag,
            "Global_State": {"brain_state": BrainState(status=BrainStatus.IDLE)},
        }

        print(f"\n  {Colors.YELLOW}第一轮调度:{Colors.END}")
        prep_res = scheduler.prep(shared)
        exec_res = scheduler.exec(prep_res)
        scheduler.post(shared, prep_res, exec_res)

        action = exec_res.get("action")
        scheduled = exec_res.get("scheduled", [])
        print(f"    action: {action}")
        print(f"    scheduled_skills: {[s['skill_id'] for s in scheduled]}")

        # 验证 S1 被调度
        s1_scheduled = any(s["skill_id"] == "S1" for s in scheduled)
        viz.print_assertion(s1_scheduled, "S1 (无依赖) 被调度")
        viz.print_assertion(action == "execute", "action = execute")

        # 模拟 S1 完成
        print(f"\n  {Colors.YELLOW}模拟 S1 完成后:{Colors.END}")
        skill_dag.mark_completed("S1", {"found": True})
        self._visualize_skill_dag(skill_dag, indent=4)

        # 检查 ready_skills
        print(f"\n  {Colors.YELLOW}检查 ready_skills:{Colors.END}")
        ready_skills = skill_dag.get_ready_skills()
        print(f"    ready_skills: {ready_skills}")

        # 验证 S2 变为 ready
        s2_ready = "S2" in ready_skills
        viz.print_assertion(s2_ready, "S2 (S1 完成后) 变为 ready")

        # 模拟 S2, S3 完成
        print(f"\n  {Colors.YELLOW}模拟 S2, S3 完成后:{Colors.END}")
        skill_dag.mark_completed("S2", {"arrived": True})
        skill_dag.mark_completed("S3", {"picked": True})
        self._visualize_skill_dag(skill_dag, indent=4)

        # 检查 DAG 完成状态
        dag_completed = skill_dag.is_completed()
        viz.print_assertion(dag_completed, "Skill DAG 全部完成")

        all_passed = s1_scheduled and s2_ready and dag_completed
        viz.print_summary(all_passed)
        assert all_passed

    # ==================== 完整流水线测试 ====================

    def test_full_l0_l1_l2_l3_pipeline_visual(self):
        """完整 L0-L1-L2-L3 流水线可视化测试"""
        viz = FlowVisualizer("完整 L0-L1-L2-L3 流水线")
        viz.print_header()
        self._print_full_pipeline_diagram()

        print(f"\n{Colors.BOLD}🚀 完整流水线执行:{Colors.END}")
        print(f"{Colors.GRAY}{'═'*75}{Colors.END}")

        # 统计变量
        llm_calls = {"L0": 0, "L1": 0, "L2": 0, "L3": 0}

        # ═══════════════════════════════════════════════════════════════
        # Step 1: L0 - TaskDAGParser
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 1]{Colors.END} L0 TaskDAGParser - 自然语言解析")
        instruction = Instruction(
            type=InstructionType.TEXT,
            content="把红色盒子拿给小明",
            timestamp=time.time(),
            session_id="test_session_001",
        )
        print(f"    输入: \"{instruction.content}\"")

        # 使用预构建的 TaskDAG (模拟 LLM 解析结果)
        task_dag = TaskDAG(
            raw_input="把红色盒子拿给小明",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿给",
                    objects={"item": "红色盒子", "recipient": "小明"},
                    raw_text="把红色盒子拿给小明",
                    confidence=0.85,
                )
            },
            edges=[],
            parse_confidence=0.85,
        )
        print(f"    ✓ TaskDAG 创建完成")
        print(f"      tasks: {list(task_dag.nodes.keys())}")
        print(f"      parse_confidence: {task_dag.parse_confidence:.2f}")

        # ═══════════════════════════════════════════════════════════════
        # Step 2: L0 - WorldContextInjector
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 2]{Colors.END} L0 WorldContextInjector - 世界模型注入")
        injector = WorldContextInjectorNode()
        shared = {
            "task_dag": task_dag,
            "ports": {},
            "Physical_Snapshot": {
                "objects": {
                    "box_001": {"position": [1.5, 2.0, 0.8], "type": "box", "color": "red"},
                    "person_xiaoming": {"position": [5.0, 3.0, 0.0], "type": "person"},
                },
                "grasped_object": None,
            },
        }

        prep_res = injector.prep(shared)
        exec_res = injector.exec(prep_res)
        injector.post(shared, prep_res, exec_res)

        aligned_dag = shared.get("aligned_task_dag")
        if aligned_dag:
            print(f"    ✓ AlignedTaskDAG 创建完成")
            if aligned_dag.context_selection:
                ctx = aligned_dag.context_selection
                print(f"      selected_perceptions: {ctx.selected_perceptions}")
                print(f"      reasoning: {ctx.reasoning[:50]}...")

        # ═══════════════════════════════════════════════════════════════
        # Step 3: L1 - SkillDAGBuilder
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 3]{Colors.END} L1 SkillDAGBuilder - 模板匹配")
        builder = SkillDAGBuilderNode(llm_client=None, confidence_threshold=0.7)

        prep_res = builder.prep(shared)
        exec_res = builder.exec(prep_res)
        builder.post(shared, prep_res, exec_res)

        skill_dag = shared["task_dag"].nodes["T1"].skill_dag
        if skill_dag:
            print(f"    ✓ Skill DAG 构建完成")
            print(f"      template: {skill_dag.template_used}")
            print(f"      confidence: {skill_dag.confidence:.2f}")
            print(f"      llm_adjusted: {skill_dag.llm_adjusted}")
            print(f"      skills: {list(skill_dag.nodes.keys())}")
            if skill_dag.llm_adjusted:
                llm_calls["L1"] += 1
            self._visualize_skill_dag(skill_dag, indent=6)
        else:
            print(f"    ⚠ Skill DAG 为空")

        # ═══════════════════════════════════════════════════════════════
        # Step 4: L1 - SkillParamBinder
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 4]{Colors.END} L1 SkillParamBinder - 参数绑定")
        if skill_dag:
            binder = SkillParamBinderNode()
            shared["Session_Context"] = {
                "current_entities": {
                    "item": {"world_id": "box_001", "position": [1.5, 2.0, 0.8]},
                    "recipient": {"world_id": "person_xiaoming", "position": [5.0, 3.0, 0.0]},
                }
            }
            prep_res = binder.prep(shared)
            exec_res = binder.exec(prep_res)
            binder.post(shared, prep_res, exec_res)

            bound_count = exec_res.get("binding_results", [{}])[0].get("bound_count", 0)
            print(f"    ✓ 参数绑定完成")
            print(f"      bound_count: {bound_count}")
        else:
            print(f"    ⊘ 跳过 (无 Skill DAG)")

        # ═══════════════════════════════════════════════════════════════
        # Step 5: L2 - SkillDAGValidator
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 5]{Colors.END} L2 SkillDAGValidator - 静态验证")
        validation_result = "skipped"
        if skill_dag:
            validator = SkillDAGValidatorNode()
            shared["Physical_Snapshot"] = {
                "objects": {
                    "box_001": {"weight": 0.5, "type": "box"},
                },
                "bounds": {"min_x": -10, "max_x": 10, "min_y": -10, "max_y": 10},
            }
            prep_res = validator.prep(shared)
            exec_res = validator.exec(prep_res)
            validator.post(shared, prep_res, exec_res)

            validation_result = exec_res.get("results", [{}])[0].get("result", "unknown")
            all_valid = exec_res.get("all_valid", False)
            print(f"    ✓ 验证完成")
            print(f"      result: {validation_result}")
            print(f"      all_valid: {all_valid}")

            if validation_result != "valid":
                errors = exec_res.get("results", [{}])[0].get("errors", [])
                print(f"      errors: {errors}")
        else:
            print(f"    ⊘ 跳过 (无 Skill DAG)")

        # ═══════════════════════════════════════════════════════════════
        # Step 6: L3 - SkillScheduler
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 6]{Colors.END} L3 SkillScheduler - 调度")
        action = "skipped"
        scheduled = []
        if skill_dag and validation_result == "valid":
            scheduler = SkillSchedulerNode()
            shared["Global_State"] = {"brain_state": BrainState(status=BrainStatus.IDLE)}

            prep_res = scheduler.prep(shared)
            exec_res = scheduler.exec(prep_res)
            scheduler.post(shared, prep_res, exec_res)

            action = exec_res.get("action")
            scheduled = exec_res.get("scheduled", [])
            print(f"    ✓ 调度完成")
            print(f"      action: {action}")
            print(f"      scheduled: {[s['skill_id'] for s in scheduled]}")
        else:
            print(f"    ⊘ 跳过 (验证未通过)")

        # ═══════════════════════════════════════════════════════════════
        # Step 7: 模拟执行
        # ═══════════════════════════════════════════════════════════════
        print(f"\n  {Colors.BLUE}[Step 7]{Colors.END} 模拟 Skill 执行")
        if skill_dag and scheduled:
            print(f"    模拟执行 Skill 序列...")
            for skill_id in skill_dag.nodes.keys():
                skill_dag.mark_running(skill_id)
                print(f"      [{skill_id}] RUNNING...")
                skill_dag.mark_completed(skill_id, {"success": True})
                print(f"      [{skill_id}] COMPLETED ✓")

            print(f"\n    ✓ 所有 Skill 执行完成")
            print(f"      is_completed: {skill_dag.is_completed()}")
            print(f"      has_failed: {skill_dag.has_failed()}")
        else:
            print(f"    ⊘ 跳过")

        # ═══════════════════════════════════════════════════════════════
        # 总结
        # ═══════════════════════════════════════════════════════════════
        print(f"\n{Colors.BOLD}📊 流水线执行总结:{Colors.END}")
        print(f"{Colors.GRAY}{'═'*75}{Colors.END}")
        print(f"  输入: \"{task_dag.raw_input}\"")
        print(f"\n  {Colors.CYAN}各层执行结果:{Colors.END}")
        print(f"    L0 TaskDAG 解析: ✓")
        print(f"    L0 世界模型注入: {'✓' if aligned_dag else '✗'}")
        print(f"    L1 Skill DAG 构建: {'✓' if skill_dag else '✗'}")
        if skill_dag:
            print(f"       - 模板: {skill_dag.template_used}")
            print(f"       - Skill 数量: {len(skill_dag.nodes)}")
            print(f"       - LLM 调用: {'是' if skill_dag.llm_adjusted else '否'}")
        print(f"    L2 静态验证: {validation_result}")
        print(f"    L3 调度: {action}")
        if skill_dag:
            print(f"    执行结果: {'完成' if skill_dag.is_completed() else '未完成'}")

        # LLM 调用统计
        print(f"\n  {Colors.CYAN}LLM 调用统计:{Colors.END}")
        print(f"    L0: {llm_calls['L0']} 次 (TaskDAG 解析)")
        print(f"    L1: {llm_calls['L1']} 次 (Skill DAG 调整)")
        print(f"    L2: {llm_calls['L2']} 次 (纯规则验证)")
        print(f"    L3: {llm_calls['L3']} 次 (执行调度)")
        total_llm = sum(llm_calls.values())
        print(f"    总计: {total_llm} 次")

        all_passed = (
            skill_dag is not None
            and validation_result == "valid"
            and action == "execute"
            and skill_dag.is_completed()
        )

        viz.print_summary(all_passed)
        assert all_passed

    # ==================== 多任务流水线测试 ====================

    def test_multi_task_pipeline_visual(self):
        """多任务 L0-L1-L2-L3 流水线可视化测试"""
        viz = FlowVisualizer("多任务 L0-L1-L2-L3 流水线")
        viz.print_header()

        print(f"\n{Colors.BOLD}🚀 多任务流水线执行:{Colors.END}")
        print(f"{Colors.GRAY}{'═'*75}{Colors.END}")

        # 创建多任务 TaskDAG
        print(f"\n  {Colors.BLUE}[Step 1]{Colors.END} 创建多任务 TaskDAG")
        task_dag = TaskDAG(
            raw_input="先把红色盒子拿给小明，然后把蓝色杯子放到厨房",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿给",
                    objects={"item": "红色盒子", "recipient": "小明"},
                    raw_text="把红色盒子拿给小明",
                    confidence=0.85,
                    dependencies=[],
                ),
                "T2": TaskNode(
                    task_id="T2",
                    task_type=TaskType.TRANSPORT,
                    verb="放到",
                    objects={"item": "蓝色杯子", "destination": "厨房"},
                    raw_text="把蓝色杯子放到厨房",
                    confidence=0.80,
                    dependencies=["T1"],
                ),
            },
            edges=[("T1", "T2")],
            parse_confidence=0.82,
        )

        print(f"    输入: \"{task_dag.raw_input}\"")
        self._visualize_task_dag(task_dag)

        # L1: 为每个 Task 构建 Skill DAG
        print(f"\n  {Colors.BLUE}[Step 2]{Colors.END} L1 为每个 Task 构建 Skill DAG")
        builder = SkillDAGBuilderNode(llm_client=None, confidence_threshold=0.7)
        shared = {"task_dag": task_dag}

        prep_res = builder.prep(shared)
        exec_res = builder.exec(prep_res)
        builder.post(shared, prep_res, exec_res)

        for task_id, node in task_dag.nodes.items():
            if node.skill_dag:
                print(f"\n    {Colors.YELLOW}Task {task_id} Skill DAG:{Colors.END}")
                print(f"      template: {node.skill_dag.template_used}")
                print(f"      skills: {list(node.skill_dag.nodes.keys())}")

        # L2: 验证所有 Skill DAG
        print(f"\n  {Colors.BLUE}[Step 3]{Colors.END} L2 验证所有 Skill DAG")
        validator = SkillDAGValidatorNode()
        shared["Physical_Snapshot"] = {"objects": {}}

        prep_res = validator.prep(shared)
        exec_res = validator.exec(prep_res)
        validator.post(shared, prep_res, exec_res)

        all_valid = exec_res.get("all_valid", False)
        print(f"    all_valid: {all_valid}")

        # L3: 调度执行
        print(f"\n  {Colors.BLUE}[Step 4]{Colors.END} L3 调度执行")
        scheduler = SkillSchedulerNode()
        shared["Global_State"] = {"brain_state": BrainState(status=BrainStatus.IDLE)}

        # 获取 ready tasks
        ready_tasks = task_dag.get_ready_tasks()
        print(f"    ready_tasks: {ready_tasks}")

        # 模拟执行 T1
        if "T1" in ready_tasks:
            print(f"\n    {Colors.YELLOW}执行 Task T1:{Colors.END}")
            t1_skill_dag = task_dag.nodes["T1"].skill_dag
            if t1_skill_dag:
                for skill_id in t1_skill_dag.nodes.keys():
                    t1_skill_dag.mark_running(skill_id)
                    t1_skill_dag.mark_completed(skill_id, {"success": True})
                    print(f"      [{skill_id}] COMPLETED ✓")
            task_dag.mark_completed("T1", {"delivered": True})
            print(f"    Task T1 完成")

        # 检查 T2 是否 ready
        ready_tasks = task_dag.get_ready_tasks()
        print(f"\n    T1 完成后 ready_tasks: {ready_tasks}")

        # 模拟执行 T2
        if "T2" in ready_tasks:
            print(f"\n    {Colors.YELLOW}执行 Task T2:{Colors.END}")
            t2_skill_dag = task_dag.nodes["T2"].skill_dag
            if t2_skill_dag:
                for skill_id in t2_skill_dag.nodes.keys():
                    t2_skill_dag.mark_running(skill_id)
                    t2_skill_dag.mark_completed(skill_id, {"success": True})
                    print(f"      [{skill_id}] COMPLETED ✓")
            task_dag.mark_completed("T2", {"transported": True})
            print(f"    Task T2 完成")

        # 总结
        print(f"\n{Colors.BOLD}📊 多任务流水线执行总结:{Colors.END}")
        print(f"{Colors.GRAY}{'─'*60}{Colors.END}")
        print(f"  总任务数: {len(task_dag.nodes)}")
        print(f"  完成任务数: {sum(1 for n in task_dag.nodes.values() if n.status == TaskStatus.COMPLETED)}")
        print(f"  DAG 完成: {task_dag.is_completed()}")

        progress = task_dag.get_progress()
        print(f"  进度统计: {progress}")

        all_passed = task_dag.is_completed()
        viz.print_summary(all_passed)
        assert all_passed
