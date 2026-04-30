# brain/flows/main_flow.py
from pocketflow import Flow
from brain.nodes.l0.task_dag_parser import TaskDAGParserNode
from brain.nodes.l0.infeasible_talk_node import InfeasibleTalkNode
from brain.nodes.l0.world_context_injector import WorldContextInjectorNode
from brain.nodes.l1.entity_linker import EntityLinkerNode
from brain.nodes.l1.intent_refiner import IntentRefinerNode
from brain.nodes.l1.feasibility_checker import FeasibilityCheckerNode
from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
from brain.nodes.l2.conflict_analyzer import ConflictAnalyzerNode
from brain.nodes.l2.safety_validator import SafetyValidatorNode
from brain.nodes.l3.skill_scheduler import SkillSchedulerNode
from brain.nodes.l3.skill_executor import SkillExecutorNode
from brain.nodes.l3.skill_feedback_handler import SkillFeedbackHandlerNode
from brain.nodes.l3.skill_dag_listener import SkillDAGCompletionListenerNode
from brain.nodes.l3.skill_replanner import SkillReplannerNode
from brain.flows.clarification_flow import create_clarification_flow
from brain.flows.safety_flow import create_safety_flow
from brain.flows.replan_flow import create_replan_flow


def create_main_flow():
    """Create L0 → L0.5 → L1 → L2 → L3 main control flow.

    L3 部分使用 SkillScheduler/Executor/Listener/FeedbackHandler 构成执行循环:
      scheduler → executor → listener → feedback_handler → scheduler (loop)
    """

    # L0
    intent_parser = TaskDAGParserNode()
    infeasible_talk = InfeasibleTalkNode()

    # L0.5
    world_injector = WorldContextInjectorNode()

    # L1
    entity_linker = EntityLinkerNode()
    intent_refiner = IntentRefinerNode()
    feasibility_checker = FeasibilityCheckerNode()
    skill_dag_builder = SkillDAGBuilderNode()
    skill_param_binder = SkillParamBinderNode()

    # L2
    conflict = ConflictAnalyzerNode()
    safety = SafetyValidatorNode()

    # L3 执行循环
    scheduler = SkillSchedulerNode()
    executor = SkillExecutorNode()
    listener = SkillDAGCompletionListenerNode()
    feedback_handler = SkillFeedbackHandlerNode()
    replanner = SkillReplannerNode()

    # Side flows
    clarification_flow = create_clarification_flow()
    safety_flow = create_safety_flow()
    replan_flow = create_replan_flow()

    # ═══ L0 → L0.5 → L1 → L2 (不变) ═══
    intent_parser >> world_injector >> entity_linker
    entity_linker >> intent_refiner >> feasibility_checker
    feasibility_checker - "infeasible" >> infeasible_talk
    feasibility_checker >> skill_dag_builder
    skill_dag_builder >> skill_param_binder >> conflict
    conflict - "clarify" >> clarification_flow
    conflict - "override" >> replan_flow
    conflict >> safety
    safety - "clarify" >> clarification_flow
    safety - "invalid" >> safety_flow

    # ═══ L3 执行循环 ═══
    safety >> scheduler                                  # L2 → L3 入口

    # Scheduler 路由
    scheduler - "execute" >> executor                    # 有 skill 可执行 → 发送
    scheduler - "wait" >> listener                       # skill 运行中 → 等待反馈
    scheduler - "task_completed" >> scheduler             # 单个 task 完成 → 检查下一个
    scheduler - "need_skill_dag" >> skill_dag_builder    # 需要构建 SkillDAG → 回 L1
    # scheduler - "completed" → 流程自然结束 (无后继节点)

    # Executor → Listener (发送后等待反馈)
    executor >> listener

    # Listener 路由
    listener - "feedback_received" >> feedback_handler   # 收到反馈 → 处理
    listener - "dag_complete" >> scheduler                # SkillDAG 完成 → 调度下一个
    listener - "timeout" >> listener                      # 超时 → 继续轮询

    # FeedbackHandler 路由
    feedback_handler - "continue" >> scheduler            # skill 完成 → 调度下一个 skill
    feedback_handler - "task_completed" >> scheduler      # task 完成 → 调度下一个 task
    feedback_handler - "retry" >> executor                # 重试 → 重新执行
    feedback_handler - "replan" >> replanner              # 失败 → replan

    # Replanner 路由
    replanner - "retry" >> executor                       # 重试
    replanner - "substitute" >> executor                  # 替换后执行
    replanner - "skip" >> scheduler                       # 跳过 → 调度下一个
    replanner - "escalate" >> replan_flow                 # 上报 L4

    # Replan flow 重入
    replan_flow - "execute" >> executor

    return Flow(start=intent_parser)
