# brain/nodes/l1/skill_dag_builder.py
"""Skill DAG 构建节点

将 Task 分解为 Skill DAG，采用 模板 + 按需 LLM 策略。
"""
from typing import Any, Dict, List, Optional
from pocketflow import Node

from brain.schemas.task_dag import TaskNode, TaskType
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
from brain.config.skill_templates import SkillTemplateLibrary, SkillTemplate


class SkillDAGBuilderNode(Node):
    """Skill DAG 构建节点

    职责：
    1. 根据 TaskNode 的 task_type 查找匹配模板
    2. 计算模板置信度
    3. 置信度 >= 0.7 时直接使用模板 (0 次 LLM)
    4. 置信度 < 0.7 时调用 LLM 调整 (1 次 LLM)
    5. 生成 SkillDAG 并附加到 TaskNode
    """

    def __init__(self, llm_client=None, confidence_threshold: float = 0.7):
        super().__init__()
        self.template_library = SkillTemplateLibrary()
        self.llm_client = llm_client
        self.confidence_threshold = confidence_threshold

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        aligned_task_dag = shared.get("aligned_task_dag")
        llm = shared.get("ports", {}).get("llm")
        if llm is not None:
            self.llm_client = llm
        return task_dag, aligned_task_dag

    def exec(self, inputs):
        """执行 Skill DAG 构建"""
        task_dag, aligned_task_dag = inputs

        if task_dag is None:
            return {"error": "task_dag 为空"}

        results = []
        # 遍历所有 Task，为每个 Task 构建 Skill DAG
        for task_id, task_node in task_dag.nodes.items():
            skill_dag = self._build_skill_dag_for_task(task_node, aligned_task_dag)
            results.append({
                "task_id": task_id,
                "skill_dag": skill_dag,
                "template_used": skill_dag.template_used if skill_dag else None,
                "llm_adjusted": skill_dag.llm_adjusted if skill_dag else False,
                "confidence": skill_dag.confidence if skill_dag else 0.0,
            })

        return {"task_skill_dags": results}

    def _build_skill_dag_for_task(self, task_node: TaskNode, aligned_task_dag=None) -> Optional[SkillDAG]:
        """为单个 Task 构建 Skill DAG"""
        # Step 1: 模板匹配
        template = self.template_library.get_best_template(task_node.task_type)
        if template is None:
            # 没有匹配模板，需要 LLM
            if self.llm_client:
                return self._build_with_llm(task_node)
            return None

        # Step 2: 计算置信度
        template_confidence = self._calculate_confidence(task_node, template)

        # Step 3: 判断是否需要 LLM 调整
        if self._should_use_llm(task_node, template_confidence):
            if self.llm_client:
                return self._adjust_with_llm(task_node, template)
            # 没有 LLM 客户端，降低置信度但仍使用模板
            template_confidence *= 0.8

        # Step 4: 从模板生成 SkillDAG
        skill_dag = self._create_skill_dag_from_template(task_node, template)
        skill_dag.confidence = template_confidence
        skill_dag.template_used = template.name
        skill_dag.llm_adjusted = False

        return skill_dag

    def _calculate_confidence(self, task_node: TaskNode, template: SkillTemplate) -> float:
        """计算模板匹配置信度"""
        base_confidence = template.confidence

        # 根据 Task 的解析置信度调整
        if task_node.confidence > 0:
            base_confidence *= (0.5 + 0.5 * task_node.confidence)

        # 检查必要参数是否存在
        required_params = self._get_required_params(template)
        available_params = set(task_node.objects.keys())
        param_coverage = len(required_params & available_params) / max(len(required_params), 1)
        base_confidence *= (0.7 + 0.3 * param_coverage)

        return min(base_confidence, 1.0)

    def _get_required_params(self, template: SkillTemplate) -> set:
        """获取模板所需的参数名"""
        params = set()
        for step in template.skills:
            for param_value in step.params.values():
                if param_value.startswith("$"):
                    # 提取参数名 (去掉 $ 前缀和 _location 后缀)
                    param_name = param_value[1:]
                    if param_name.endswith("_location"):
                        param_name = param_name[:-9]
                    params.add(param_name)
        return params

    def _should_use_llm(self, task_node: TaskNode, template_confidence: float) -> bool:
        """判断是否需要 LLM 调整"""
        # 1. 模板置信度低
        if template_confidence < self.confidence_threshold:
            return True

        # 2. Task 包含特殊修饰词
        special_modifiers = ["小心", "快速", "轻轻", "慢慢", "仔细", "立刻", "马上"]
        if any(m in task_node.raw_text for m in special_modifiers):
            return True

        return False

    def _create_skill_dag_from_template(self, task_node: TaskNode, template: SkillTemplate) -> SkillDAG:
        """从模板创建 SkillDAG (参数占位符暂不替换，由 SkillParamBinder 处理)"""
        skill_dag = SkillDAG(task_id=task_node.task_id)

        # 解析依赖关系
        dep_edges = self.template_library.parse_dependencies(template.dependencies)

        # 创建 SkillNode
        for idx, step in enumerate(template.skills):
            skill_id = f"S{idx + 1}"

            # 查找该 Skill 的依赖
            dependencies = [from_id for from_id, to_id in dep_edges if to_id == skill_id]

            skill_node = SkillNode(
                skill_id=skill_id,
                skill_type=step.skill_type,
                params=dict(step.params),  # 保留占位符，后续绑定
                dependencies=dependencies,
            )
            skill_dag.nodes[skill_id] = skill_node

        # 添加边
        skill_dag.edges = dep_edges

        return skill_dag

    def _build_with_llm(self, task_node: TaskNode) -> Optional[SkillDAG]:
        """使用 LLM 从头构建 SkillDAG (无模板时)"""
        # TODO: 实现 LLM 构建逻辑
        return None

    def _adjust_with_llm(self, task_node: TaskNode, template: SkillTemplate) -> SkillDAG:
        """使用 LLM 调整模板生成的 SkillDAG"""
        # 先生成基础 SkillDAG
        skill_dag = self._create_skill_dag_from_template(task_node, template)
        skill_dag.template_used = template.name
        skill_dag.llm_adjusted = True

        # TODO: 调用 LLM 进行调整
        # 目前直接返回模板结果
        return skill_dag

    def post(self, shared, prep_res, exec_res):
        """后处理：将 SkillDAG 附加到 TaskNode"""
        if "error" in exec_res:
            shared["skill_dag_build_error"] = exec_res["error"]
            return "error"

        task_dag = shared.get("task_dag")
        if task_dag is None:
            return "error"

        # 将 SkillDAG 附加到对应的 TaskNode
        for result in exec_res.get("task_skill_dags", []):
            task_id = result["task_id"]
            skill_dag = result["skill_dag"]
            if task_id in task_dag.nodes and skill_dag:
                task_dag.nodes[task_id].skill_dag = skill_dag

        shared["task_dag"] = task_dag
        return "default"
