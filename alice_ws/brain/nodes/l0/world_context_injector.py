# brain/nodes/l0/world_context_injector.py
from __future__ import annotations
import json
from concurrent.futures import ThreadPoolExecutor
from typing import Any, Dict, List, Tuple
from pocketflow import Node
from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.schemas.context_selection import AlignedEntity, AlignedTaskDAG, ContextSelection
from brain.config.rag_library import RAG_LIBRARY, get_rag_library_prompt
from brain.config.perception_library import (
    PERCEPTION_LIBRARY,
    get_perception_library_prompt,
    calc_confidence_and_trigger,
)
from brain.llm.ports import ChatMessage, LlmPort


CONTEXT_SELECT_SYSTEM_PROMPT = """你是一个机器人上下文配置选择器。根据当前要执行的任务，选择需要激活的 RAG 知识库和感知配置。

{rag_library}

{perception_library}

根据任务内容，选择需要的配置。可以选择多个，也可以不选。

输出严格 JSON 格式：
{{
  "selected_rags": ["semantic_rag", "ontology_rag"],
  "selected_perceptions": ["vlm_object_search"],
  "reasoning": "需要定位红色盒子，需要语义匹配和视觉搜索"
}}

仅输出 JSON，不要输出其它文字。"""


class WorldContextInjectorNode(Node):
    """
    L0: 世界模型注入节点

    两分支并发执行：
    - 分支1（串行）：置信度计算 → ContextSelection → 感知并发激活
    - 分支2（并发）：RAG 并发查询
    """

    def prep(self, shared):
        task_dag = shared.get("task_dag")
        ports = shared.get("ports", {})
        llm = ports.get("llm")
        topic_bus = ports.get("topic_bus")
        physical_snapshot = shared.get("Physical_Snapshot", {})
        return task_dag, ports, llm, topic_bus, physical_snapshot

    def exec(self, inputs):
        task_dag, ports, llm, topic_bus, physical_snapshot = inputs

        if not isinstance(task_dag, TaskDAG):
            return None

        # 提取所有需要对齐的实体
        entities_to_align = self._extract_entities(task_dag)

        # ========== 两分支并发执行 ==========
        with ThreadPoolExecutor(max_workers=2) as executor:
            # 分支1：置信度 → 感知（内部串行）
            branch1_future = executor.submit(
                self._branch1_confidence_and_perception,
                task_dag, llm, topic_bus, physical_snapshot
            )

            # 分支2：RAG 并发查询
            branch2_future = executor.submit(
                self._branch2_rag_query,
                entities_to_align, ports
            )

            # 等待两个分支完成
            context_sel, perception_results = branch1_future.result()
            rag_results = branch2_future.result()

        # ========== 结果融合对齐 ==========
        aligned_entities = self._merge_results(
            entities_to_align, rag_results, perception_results
        )

        return AlignedTaskDAG(
            dag=task_dag,
            aligned_entities=aligned_entities,
            context_selection=context_sel
        )

    # ==================== 分支1：置信度 → 感知（串行） ====================

    def _branch1_confidence_and_perception(
        self,
        task_dag: TaskDAG,
        llm: LlmPort,
        topic_bus,
        physical_snapshot: Dict
    ) -> Tuple[ContextSelection, Dict[str, Any]]:
        """
        分支1：串行执行
        1. 置信度计算
        2. 根据 need_llm 决定用规则表还是 LLM
        3. 得到 ContextSelection
        4. 根据 selected_perceptions 并发激活感知
        """
        # Step 1-3: 置信度计算 + 上下文选择
        context_sel = self._compute_context_selection(task_dag, llm)

        # Step 4: 感知并发激活
        perception_results = self._concurrent_perception_fetch(
            context_sel.selected_perceptions,
            topic_bus,
            physical_snapshot
        )

        return context_sel, perception_results

    def _compute_context_selection(
        self,
        task_dag: TaskDAG,
        llm: LlmPort
    ) -> ContextSelection:
        """计算置信度并选择上下文配置"""
        all_perceptions = set()
        need_llm_review = False
        trigger_reasons = []

        for task_id, node in task_dag.nodes.items():
            # 基于 TaskType 计算置信度
            confidence, perceptions, need_llm = self._calc_task_confidence(node)

            if need_llm:
                need_llm_review = True
                trigger_reasons.append(f"{node.task_type.value}: confidence={confidence:.2f}")
            else:
                all_perceptions.update(perceptions)

        # 决策分支
        if need_llm_review and isinstance(llm, LlmPort):
            return self._llm_select(llm, task_dag, trigger_reasons)
        else:
            return self._rule_based_select(task_dag, all_perceptions)

    def _calc_task_confidence(self, node: TaskNode) -> Tuple[float, List[str], bool]:
        """基于 TaskType 计算置信度和感知配置"""
        task_type = node.task_type
        perceptions = []
        confidence = 0.8

        # 根据任务类型选择感知配置
        if task_type in [TaskType.DELIVERY, TaskType.TRANSPORT]:
            perceptions = ["vlm_object_search", "gripper_feedback"]
            confidence = 0.85
        elif task_type == TaskType.ARRANGE:
            perceptions = ["vlm_object_search"]
            confidence = 0.8
        elif task_type == TaskType.INVENTORY:
            perceptions = ["vlm_object_search"]
            confidence = 0.9
        elif task_type == TaskType.MAINTENANCE:
            perceptions = ["vlm_object_search", "navigation_safety"]
            confidence = 0.75
        elif task_type == TaskType.GUIDE:
            perceptions = ["navigation_safety", "vlm_object_search"]
            confidence = 0.8
        elif task_type == TaskType.PATROL:
            perceptions = ["navigation_safety"]
            confidence = 0.9
        elif task_type == TaskType.STANDBY:
            perceptions = []
            confidence = 0.95

        # 低置信度时需要 LLM 复核
        need_llm = confidence < 0.8 or node.confidence < 0.5

        return confidence, perceptions, need_llm

    def _llm_select(
        self,
        llm: LlmPort,
        task_dag: TaskDAG,
        trigger_reasons: list
    ) -> ContextSelection:
        """LLM 复核选择（精确路径）"""
        system_prompt = CONTEXT_SELECT_SYSTEM_PROMPT.format(
            rag_library=get_rag_library_prompt(),
            perception_library=get_perception_library_prompt()
        )

        tasks_desc = json.dumps(
            [node.model_dump() for node in task_dag.nodes.values()],
            ensure_ascii=False
        )
        user_msg = f"当前任务列表：{tasks_desc}\n\n触发 LLM 复核原因：{trigger_reasons}"

        try:
            res = llm.chat([
                ChatMessage(role="system", content=system_prompt),
                ChatMessage(role="user", content=user_msg)
            ], temperature=0.2)

            data = json.loads(res.content.strip())
            return ContextSelection(
                selected_rags=data.get("selected_rags", []),
                selected_perceptions=data.get("selected_perceptions", []),
                reasoning=f"LLM复核: {data.get('reasoning', '')}"
            )
        except Exception:
            return self._fallback_select(task_dag)

    def _rule_based_select(
        self,
        task_dag: TaskDAG,
        perceptions: set
    ) -> ContextSelection:
        """规则表选择（快速路径）"""
        rags = set()
        for node in task_dag.nodes.values():
            if node.task_type in [TaskType.DELIVERY, TaskType.TRANSPORT, TaskType.GUIDE]:
                rags.add("semantic_rag")
            if node.task_type in [TaskType.TRANSPORT, TaskType.ARRANGE]:
                rags.add("ontology_rag")

        return ContextSelection(
            selected_rags=list(rags),
            selected_perceptions=list(perceptions),
            reasoning="规则表快速选择（高置信度）"
        )

    def _fallback_select(self, task_dag: TaskDAG) -> ContextSelection:
        """回退选择"""
        rags = set()
        perceptions = set()

        for node in task_dag.nodes.values():
            if node.task_type in [TaskType.DELIVERY, TaskType.TRANSPORT]:
                rags.add("semantic_rag")
                perceptions.add("vlm_object_search")
            elif node.task_type == TaskType.GUIDE:
                perceptions.add("navigation_safety")

        return ContextSelection(
            selected_rags=list(rags),
            selected_perceptions=list(perceptions),
            reasoning="fallback selection"
        )

    def _concurrent_perception_fetch(
        self,
        selected_perceptions: List[str],
        topic_bus,
        physical_snapshot: Dict
    ) -> Dict[str, Any]:
        """并发获取多个感知配置的数据"""
        if not selected_perceptions:
            return {}

        results = {}

        def fetch_single_perception(perc_name: str):
            cfg = PERCEPTION_LIBRARY.get(perc_name, {})
            data = {"topics": {}, "inject": {}}

            # 获取 topic 数据
            if topic_bus:
                for topic in cfg.get("topics", []):
                    try:
                        msg = topic_bus.take(topic)
                        if msg:
                            data["topics"][topic] = msg
                    except Exception:
                        pass

            # 获取注入数据
            for inject_key in cfg.get("inject", []):
                if inject_key == "physical_snapshot":
                    data["inject"][inject_key] = physical_snapshot
                elif inject_key == "vlm_snapshot":
                    data["inject"][inject_key] = {}

            return perc_name, data

        with ThreadPoolExecutor(max_workers=len(selected_perceptions)) as executor:
            futures = [executor.submit(fetch_single_perception, name) for name in selected_perceptions]
            for f in futures:
                name, data = f.result()
                results[name] = data

        return results

    # ==================== 分支2：RAG 并发查询 ====================

    def _branch2_rag_query(
        self,
        entities: List[str],
        ports: Dict
    ) -> Dict[str, Any]:
        """
        分支2：RAG 并发查询
        查询所有 RAG 库（不依赖置信度结果）
        """
        all_rag_names = list(RAG_LIBRARY.keys())
        return self._concurrent_rag_query(all_rag_names, entities, ports)

    def _concurrent_rag_query(
        self,
        selected_rags: List[str],
        entities: List[str],
        ports: Dict
    ) -> Dict[str, Any]:
        """并发查询多个 RAG 库"""
        if not selected_rags or not entities:
            return {}

        results = {}

        def query_single_rag(rag_name: str):
            cfg = RAG_LIBRARY.get(rag_name, {})
            port_key = cfg.get("port_key")
            rag_port = ports.get(port_key)
            if rag_port is None:
                return rag_name, []

            hits = []
            for entity in entities:
                try:
                    entity_hits = rag_port.search(entity, k=3)
                    hits.extend([(entity, h) for h in entity_hits])
                except Exception:
                    pass
            return rag_name, hits

        with ThreadPoolExecutor(max_workers=len(selected_rags)) as executor:
            futures = [executor.submit(query_single_rag, name) for name in selected_rags]
            for f in futures:
                name, hits = f.result()
                results[name] = hits

        return results

    # ==================== 公共方法 ====================

    def _extract_entities(self, task_dag: TaskDAG) -> List[str]:
        """从 TaskDAG 中提取所有需要对齐的实体名称"""
        entities = set()
        for node in task_dag.nodes.values():
            for key in ["item", "object", "target", "location", "destination", "recipient"]:
                if key in node.objects:
                    val = node.objects[key]
                    if isinstance(val, str):
                        entities.add(val)
                    elif isinstance(val, list):
                        for v in val:
                            if isinstance(v, str):
                                entities.add(v)
        return list(entities)

    def _merge_results(
        self,
        entities: List[str],
        rag_results: Dict,
        perception_results: Dict
    ) -> Dict[str, AlignedEntity]:
        """融合 RAG 和感知结果，生成对齐后的实体"""
        aligned = {}

        for entity_name in entities:
            sources = []
            properties = {}
            world_id = None
            position = None
            confidence = 0.0

            # 从 RAG 结果中提取
            for rag_name, hits in rag_results.items():
                for ent, hit in hits:
                    if ent == entity_name:
                        sources.append(f"rag:{rag_name}")
                        if hasattr(hit, "metadata"):
                            properties.update(hit.metadata)
                        if hasattr(hit, "score"):
                            confidence = max(confidence, hit.score)

            # 从感知结果中提取
            for perc_name, data in perception_results.items():
                inject_data = data.get("inject", {})
                if "physical_snapshot" in inject_data:
                    ps = inject_data["physical_snapshot"]
                    if isinstance(ps, dict) and ps.get("grasped_object") == entity_name:
                        sources.append(f"perception:{perc_name}")
                        world_id = ps.get("grasped_object")

            aligned[entity_name] = AlignedEntity(
                raw_name=entity_name,
                world_id=world_id,
                position=position,
                properties=properties,
                confidence=confidence,
                sources=sources
            )

        return aligned

    def post(self, shared, prep_res, exec_res):
        shared["aligned_task_dag"] = exec_res
        # 同时保存 context_selection 供后续节点使用
        if exec_res:
            shared["context_selection"] = exec_res.context_selection
        return "default"
