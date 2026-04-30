"""run_real.py 集成LLM重规划的修改说明

这个文件说明了如何将LLM重规划系统集成到run_real.py中
"""

# ============================================================================
# 修改1: 添加导入
# ============================================================================
# 在文件顶部的导入部分，添加以下导入：

# 原有导入（第52行）：
# from brain.nodes.l3.task_replanner import TaskReplannerNode

# 修改为：
from brain.nodes.l3.llm_task_replanner import LLMTaskReplannerNode
from brain.llm.qwen_client import QwenClient
from brain.integration.replan_helpers import (
    get_skills_from_index,
    build_partial_dispatch,
    apply_param_modifications,
    get_skill_index_by_name,
    build_ros_dispatch_from_index
)
from brain.schemas.replan_decision import ReplanDecision


# ============================================================================
# 修改2: 初始化LLM重规划节点
# ============================================================================
# 在 run_pipeline 函数中，找到第855行：
# replanner_node = TaskReplannerNode()

# 修改为：
def _create_replanner_node(use_llm: bool = True):
    """创建重规划节点（支持LLM或规则）"""
    if use_llm:
        try:
            # 尝试使用LLM重规划
            api_key = os.getenv("QWEN_API_KEY")
            if not api_key:
                logger.warning("QWEN_API_KEY not set, falling back to rule-based replanner")
                from brain.nodes.l3.task_replanner import TaskReplannerNode
                return TaskReplannerNode()

            llm = QwenClient(api_key=api_key)
            logger.info("Using LLM-based task replanner")
            return LLMTaskReplannerNode(llm)
        except Exception as e:
            logger.error(f"Failed to create LLM replanner: {e}, using rule-based")
            from brain.nodes.l3.task_replanner import TaskReplannerNode
            return TaskReplannerNode()
    else:
        from brain.nodes.l3.task_replanner import TaskReplannerNode
        return TaskReplannerNode()

# 使用：
replanner_node = _create_replanner_node(use_llm=True)


# ============================================================================
# 修改3: 处理LLM重规划决策
# ============================================================================
# 在处理feedback的while循环中（第862-942行），修改重规划逻辑：

# 原有代码（第869-933行）：
"""
action = replanner_node.exec({"feedback": fb})
act = action.get("action", "unknown")

if act == "next_task":
    ...
elif act in ("replan_current", "replan_downstream"):
    ...
    # 重新下发整个Task
    dispatch = build_ros_dispatch(tnode.skill_dag, "", tid)
    send_result = client.send(tid, dispatch)
"""

# 修改为：
action = replanner_node.exec({"feedback": fb})
act = action.get("action", "unknown")
decision = action.get("decision")  # 获取LLM决策

if act == "next_task":
    if v:
        _ok(f"Task {fb.task_id} 执行成功")
    completed += 1

elif act == "abort":
    # 新增：处理终止任务
    reason = decision.reason if decision else action.get("context", "")
    _fail(f"Task {fb.task_id} 终止: {reason}")
    completed += 1

elif act == "replan_from_failed":
    # 新增：从失败点继续执行
    replan_count += 1
    _warn(f"Task {fb.task_id} 失败 → {act} (从失败点继续) "
          f"(第 {replan_count}/{MAX_REPLAN} 次重规划)")

    if decision:
        _info(f"  决策理由: {decision.reason}")
        _info(f"  置信度: {decision.confidence:.2f}")

    if replan_count >= MAX_REPLAN:
        _fail(f"重规划次数上限已达，放弃任务 {fb.task_id}")
        completed += 1
    else:
        tnode = task_dag.nodes.get(fb.task_id)
        if tnode and tnode.skill_dag:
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
                    completed += 1
                    continue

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
                    _ok(f"已重新下发 Task {fb.task_id} "
                        f"(从技能索引 {start_index} 开始，共 {len(remaining_skills)} 个技能)")
                else:
                    _fail(f"重新下发 Task {fb.task_id} 失败: {send_result.error}")
                    completed += 1

            except Exception as e:
                _fail(f"处理 replan_from_failed 失败: {e}")
                completed += 1

elif act in ("replan_current", "replan_downstream"):
    # 保留原有逻辑：重新执行整个Task
    replan_count += 1
    _warn(f"Task {fb.task_id} 失败 → {act} "
          f"(第 {replan_count}/{MAX_REPLAN} 次重规划)")

    if decision:
        _info(f"  决策理由: {decision.reason}")

    if replan_count >= MAX_REPLAN:
        _fail(f"重规划次数上限已达，放弃任务 {fb.task_id}")
        completed += 1
    else:
        # 原有的重新下发逻辑
        task_ids = [fb.task_id]
        if act == "replan_downstream":
            for tid, tnode in task_dag.nodes.items():
                if fb.task_id in tnode.dependencies:
                    task_ids.append(tid)

        for tid in task_ids:
            tnode = task_dag.nodes.get(tid)
            if tnode and tnode.skill_dag:
                dispatch = build_ros_dispatch(tnode.skill_dag, "", tid)
                send_result = client.send(tid, dispatch)
                if send_result.success:
                    _ok(f"已重新下发 Task {tid}")
                else:
                    _fail(f"重新下发 Task {tid} 失败: {send_result.error}")
                    completed += 1

elif act == "replan_all":
    _fail(f"Task {fb.task_id} critical 失败，废弃整个 TaskDAG: "
          f"{action.get('reason', '')}")
    break

else:
    _fail(f"未知 replan action: {act}")
    completed += 1


# ============================================================================
# 修改4: 添加配置选项
# ============================================================================
# 在 RunConfig 类中添加配置选项：

@dataclass
class RunConfig:
    """运行配置"""
    instruction: str
    robot_url: Optional[str] = None
    dry_run: bool = False
    verbose: bool = True
    output_dir: str = "./output"
    poll_timeout: float = 60.0
    use_llm_replanner: bool = True  # 新增：是否使用LLM重规划
    # ... 其他配置


# ============================================================================
# 修改5: 命令行参数
# ============================================================================
# 在 main() 函数中添加命令行参数：

parser.add_argument(
    "--use-llm-replanner",
    action="store_true",
    default=True,
    help="使用LLM进行智能重规划（默认启用）"
)

parser.add_argument(
    "--no-llm-replanner",
    action="store_true",
    help="禁用LLM重规划，使用基于规则的方法"
)

# 在创建RunConfig时：
cfg = RunConfig(
    instruction=args.instruction,
    robot_url=args.url,
    dry_run=args.dry_run,
    verbose=args.verbose,
    use_llm_replanner=not args.no_llm_replanner,
    # ... 其他配置
)


# ============================================================================
# 使用示例
# ============================================================================

# 1. 使用LLM重规划（默认）
python -m brain.integration.run_real -i "把杯子拿给张三" -u http://192.168.1.100:8080

# 2. 禁用LLM重规划，使用规则
python -m brain.integration.run_real -i "把杯子拿给张三" --no-llm-replanner

# 3. 设置环境变量
export QWEN_API_KEY="your-api-key"
python -m brain.integration.run_real -i "把杯子拿给张三"


# ============================================================================
# 测试建议
# ============================================================================

# 测试场景1: 硬件故障
# 预期：LLM判断为hardware_failure，返回abort动作，任务终止

# 测试场景2: 临时性定位失败
# 预期：LLM判断为temporary_error，返回replan_from_failed，从Localize重新开始

# 测试场景3: 参数错误
# 预期：LLM判断为parameter_error，返回replan_from_failed + param_modifications

# 测试场景4: 抓取失败
# 预期：LLM判断为temporary_error，返回replan_from_failed，从Grasp开始，不重复前面的技能
