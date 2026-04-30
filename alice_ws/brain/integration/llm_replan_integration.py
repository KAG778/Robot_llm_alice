"""LLM重规划集成的辅助函数

这些函数将被插入到run_real.py中
"""
import logging

logger = logging.getLogger(__name__)


def _create_replanner_node(use_llm: bool = True):
    """创建重规划节点（支持LLM或规则）

    Args:
        use_llm: 是否使用LLM重规划

    Returns:
        重规划节点实例
    """
    if use_llm:
        try:
            # 尝试使用LLM重规划
            import os
            api_key = os.getenv("QWEN_API_KEY") or os.getenv("DASHSCOPE_API_KEY")
            if not api_key:
                logger.warning("QWEN_API_KEY/DASHSCOPE_API_KEY not set, falling back to rule-based replanner")
                from brain.nodes.l3.task_replanner import TaskReplannerNode
                return TaskReplannerNode()

            from brain.llm.qwen_client import QwenChatClient
            from brain.nodes.l3.llm_task_replanner import LLMTaskReplannerNode

            llm = QwenChatClient.from_env()
            logger.info("✓ Using LLM-based task replanner")
            return LLMTaskReplannerNode(llm)
        except Exception as e:
            logger.error(f"Failed to create LLM replanner: {e}, using rule-based")
            from brain.nodes.l3.task_replanner import TaskReplannerNode
            return TaskReplannerNode()
    else:
        from brain.nodes.l3.task_replanner import TaskReplannerNode
        return TaskReplannerNode()


def _handle_replan_from_failed(
    fb,
    decision,
    action,
    task_dag,
    client,
    replan_count,
    MAX_REPLAN,
    v,
    _ok,
    _fail,
    _info,
    _warn
):
    """处理从失败点继续的重规划

    Returns:
        (should_continue, completed_increment)
    """
    from brain.integration.replan_helpers import (
        get_skills_from_index,
        build_partial_dispatch,
        apply_param_modifications,
        get_skill_index_by_name,
    )

    _warn(f"Task {fb.task_id} 失败 → replan_from_failed (从失败点继续) "
          f"(第 {replan_count}/{MAX_REPLAN} 次重规划)")

    if decision:
        _info(f"  决策理由: {decision.reason}")
        _info(f"  置信度: {decision.confidence:.2f}")

    if replan_count >= MAX_REPLAN:
        _fail(f"重规划次数上限已达，放弃任务 {fb.task_id}")
        return False, 1

    tnode = task_dag.nodes.get(fb.task_id)
    if not tnode or not tnode.skill_dag:
        _fail(f"Task {fb.task_id} 节点或skill_dag不存在")
        return False, 1

    try:
        # 确定从哪个技能开始
        if decision and decision.start_from_skill_index is not None:
            start_index = decision.start_from_skill_index
        else:
            # Fallback: 从失败的技能开始
            start_index = get_skill_index_by_name(
                tnode.skill_dag,
                fb.failed_skill
            ) or 0

        # 获取剩余技能
        remaining_skills = get_skills_from_index(
            tnode.skill_dag,
            start_index
        )

        if not remaining_skills:
            _fail(f"无法获取剩余技能，从索引 {start_index} 开始")
            return False, 1

        # 应用参数修改（如果有）
        if decision and decision.should_modify_params and decision.param_modifications:
            _info(f"  应用参数修改: {decision.param_modifications}")
            apply_param_modifications(
                remaining_skills[0],
                decision.param_modifications
            )

        # 构建部分dispatch
        dispatch = build_partial_dispatch(
            remaining_skills,
            fb.task_id,
            action.get("context", "")
        )

        # 重新下发
        send_result = client.send(fb.task_id, dispatch)
        if send_result.success:
            _ok(f"✓ 已重新下发 Task {fb.task_id} "
                f"(从技能索引 {start_index} 开始，共 {len(remaining_skills)} 个技能)")
            return True, 0
        else:
            _fail(f"✗ 重新下发 Task {fb.task_id} 失败: {send_result.error}")
            return False, 1

    except Exception as e:
        _fail(f"✗ 处理 replan_from_failed 失败: {e}")
        logger.exception("replan_from_failed error")
        return False, 1
