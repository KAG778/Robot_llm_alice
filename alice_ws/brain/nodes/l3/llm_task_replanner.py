"""基于LLM的智能Task重规划器

使用LLM分析失败信息，做出智能的重规划决策
"""
import logging
from typing import Any, Dict, Optional
from pocketflow import Node

from brain.llm.ports import LlmPort, ChatMessage
from brain.llm.structured_output import StructuredOutputParser
from brain.schemas.replan_decision import ReplanDecision
from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback

logger = logging.getLogger(__name__)


class LLMTaskReplannerNode(Node):
    """基于LLM的Task重规划器

    职责：
    1. 接收技能执行失败的反馈
    2. 调用LLM分析错误信息和上下文
    3. 返回结构化的重规划决策
    """

    def __init__(self, llm: LlmPort):
        super().__init__()
        self.llm = llm
        self.parser = StructuredOutputParser(llm, max_retries=2, temperature=0.3)

    def exec(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """执行LLM重规划决策

        Args:
            inputs: {"feedback": SkillDAGFeedback, "task_dag": TaskDAG (optional)}

        Returns:
            {"decision": ReplanDecision, "action": str, "task_id": str}
        """
        feedback = inputs.get("feedback")
        task_dag = inputs.get("task_dag")

        if not isinstance(feedback, SkillDAGFeedback):
            raise ValueError("Missing or invalid feedback")

        # 成功: 直接返回
        if feedback.code == 1:
            logger.info(f"Task {feedback.task_id} completed successfully")
            return {
                "decision": None,
                "action": "next_task",
                "task_id": feedback.task_id,
            }

        # 失败: 调用LLM分析
        logger.warning(
            f"Task {feedback.task_id} failed, "
            f"failed_skill={feedback.failed_skill}, "
            f"severity={feedback.severity}"
        )

        try:
            decision = self._analyze_failure_with_llm(feedback, task_dag)
            logger.info(
                f"LLM decision: {decision.action} "
                f"(category={decision.error_category}, "
                f"confidence={decision.confidence:.2f})"
            )

            return {
                "decision": decision,
                "action": decision.action,
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }

        except Exception as e:
            logger.error(f"LLM analysis failed: {e}, falling back to rule-based")
            # Fallback到基于规则的决策
            return self._fallback_decision(feedback)

    def _analyze_failure_with_llm(
        self,
        feedback: SkillDAGFeedback,
        task_dag: Optional[Any]
    ) -> ReplanDecision:
        """使用LLM分析失败信息并做出决策"""

        system_prompt = self._build_system_prompt()
        user_prompt = self._build_user_prompt(feedback, task_dag)
        examples = self._build_examples()

        decision = self.parser.parse(
            output_type=ReplanDecision,
            system_prompt=system_prompt,
            user_prompt=user_prompt,
            examples=examples,
        )

        return decision

    def _build_system_prompt(self) -> str:
        """构建系统提示词"""
        return """你是一个机器人任务重规划专家。当机器人执行技能失败时，你需要分析失败原因并决定如何处理。

## 你的职责
1. 分析错误信息，判断错误类型
2. 根据错误类型决定重规划策略
3. 给出清晰的决策理由

## 错误类型分类
- **hardware_failure**: 硬件故障（相机未打开、传感器故障、夹爪故障等）
  → 应该终止任务，因为硬件问题无法通过重试解决

- **temporary_error**: 临时性错误（定位失败、检测失败、抓取失败等）
  → 可以重试或从失败点继续，因为可能是环境因素导致

- **environment_changed**: 环境变化（地图变化、障碍物出现等）
  → 需要重新规划，因为原计划已不适用

- **parameter_error**: 参数错误（目标超出范围、坐标错误等）
  → 需要调整参数后重试

- **system_error**: 系统错误（其他未分类错误）
  → 根据具体情况判断

## 重规划动作
- **abort**: 终止任务（用于硬件故障等无法恢复的错误）
- **replan_from_failed**: 从失败的技能点继续执行（最优选择，避免重复已完成的工作）
- **replan_current**: 重新执行当前Task的所有技能
- **replan_downstream**: 重新执行当前Task及所有后续Task
- **replan_all**: 重新规划整个任务（用于严重的环境变化）

## 决策原则
1. **优先考虑从失败点继续**：如果错误是临时性的，应该使用 replan_from_failed
2. **硬件问题立即终止**：不要浪费时间重试无法解决的问题
3. **参数问题需要修改参数**：设置 should_modify_params=true 并给出建议
4. **给出高置信度**：只有在不确定时才降低置信度
"""

    def _build_user_prompt(
        self,
        feedback: SkillDAGFeedback,
        task_dag: Optional[Any]
    ) -> str:
        """构建用户提示词"""

        # 获取任务上下文
        task_context = ""
        if task_dag and feedback.task_id in task_dag.nodes:
            task_node = task_dag.nodes[feedback.task_id]
            if task_node.skill_dag:
                skills = [
                    f"{i+1}. {node.skill_type.value if hasattr(node.skill_type, 'value') else str(node.skill_type)}"
                    for i, node in enumerate(task_node.skill_dag.nodes.values())
                ]
                task_context = f"\n\n当前Task的技能序列：\n" + "\n".join(skills)

        # 构建错误信息
        error_info = feedback.vlm_summary or '无'
        if feedback.error_type:
            error_info = f"{feedback.error_type}: {error_info}"

        prompt = f"""请分析以下机器人任务失败信息，并给出重规划决策。

## 失败信息
- Task ID: {feedback.task_id}
- 失败的技能: {feedback.failed_skill}
- 错误类型: {feedback.error_type or '未知'}
- 错误信息: {error_info}
- 严重程度: {feedback.severity}
- 重试历史: {len(feedback.retry_history) if feedback.retry_history else 0} 次
{task_context}

## 分析要求
1. 首先判断这是什么类型的错误
2. 根据错误类型选择合适的重规划动作
3. 如果选择 replan_from_failed，需要指定从哪个技能索引开始（0表示从失败的技能重新开始）
4. 如果需要修改参数，给出具体的修改建议
5. 给出你的决策理由和置信度

请严格按照YAML格式输出你的决策。
"""
        return prompt

    def _build_examples(self) -> str:
        """构建示例"""
        return """## 示例1: 硬件故障
输入: 失败技能=Localize, 错误信息="相机未打开，无法获取图像"
输出:
```yaml
# 推理过程：
# 1. 错误信息明确指出"相机未打开"，这是硬件问题
# 2. 硬件问题无法通过重试解决，需要人工干预
# 3. 应该立即终止任务，避免浪费时间

error_category: hardware_failure
action: abort
reason: 相机硬件未就绪，需要人工检查并重启相机设备后才能继续
should_modify_params: false
param_modifications: null
start_from_skill_index: null
confidence: 0.95
```

## 示例2: 临时性定位失败
输入: 失败技能=Localize, 错误信息="AMCL粒子滤波器发散，粒子分布过于分散"
输出:
```yaml
# 推理过程：
# 1. 粒子滤波发散是临时性问题，可能是环境特征不明显
# 2. 机器人移动后可能会恢复定位
# 3. 应该从Localize技能重新开始，而不是重新执行整个Task

error_category: temporary_error
action: replan_from_failed
reason: 粒子滤波发散是临时性定位问题，机器人移动到特征更明显的区域后可能恢复
should_modify_params: false
param_modifications: null
start_from_skill_index: 0
confidence: 0.85
```

## 示例3: 参数错误
输入: 失败技能=Nav, 错误信息="目标坐标(5.20, 3.10)超出已知地图边界"
输出:
```yaml
# 推理过程：
# 1. 目标坐标超出地图范围，这是参数错误
# 2. 需要调整目标坐标到地图范围内
# 3. 从Nav技能重新开始，使用修正后的坐标

error_category: parameter_error
action: replan_from_failed
reason: 目标坐标超出地图边界，需要调整到有效范围内
should_modify_params: true
param_modifications:
  target: [4.5, 2.8]
start_from_skill_index: 0
confidence: 0.90
```
"""

    def _fallback_decision(self, feedback: SkillDAGFeedback) -> Dict[str, Any]:
        """Fallback到基于规则的决策"""
        severity = feedback.severity or "minor"

        if severity == "minor":
            action = "replan_current"
        elif severity == "major":
            action = "replan_downstream"
        else:
            action = "replan_all"

        logger.info(f"Using fallback decision: {action}")

        return {
            "decision": None,
            "action": action,
            "task_id": feedback.task_id,
            "context": feedback.vlm_summary or "",
        }

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        # 将决策结果保存到shared
        shared["replan_decision"] = exec_res.get("decision")
        shared["replan_action"] = exec_res.get("action")

        return exec_res.get("action", "default")
