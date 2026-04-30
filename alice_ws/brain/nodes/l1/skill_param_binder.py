# brain/nodes/l1/skill_param_binder.py
"""Skill 参数绑定节点

将 SkillDAG 中的占位符参数 ($item, $recipient 等) 替换为实际实体值。
同时从知识库查询 Skill 所需的配置参数 (object_height, object_policy, vlm_config 等)。
"""
from typing import Any, Dict, List, Optional
from pocketflow import Node

from brain.schemas.task_dag import TaskDAG, TaskNode
from brain.schemas.skill_dag import SkillDAG, SkillNode
from brain.knowledge import (
    get_knowledge_query_service,
    QueryDomain,
    KnowledgeQueryService,
)


# Skill 参数与知识库查询的映射关系
# 注意: key 使用小写，与 SkillType 枚举值一致
SKILL_PARAM_KNOWLEDGE_MAP = {
    # NAV skill
    "nav": {
        "target": {"domain": QueryDomain.LOCATION, "field": "position"},
    },
    # LOCALIZE skill
    "localize": {
        "object_height": {"domain": QueryDomain.OBJECT, "field": "height"},
        "vlm_config": {"domain": QueryDomain.VLM, "field": None},
    },
    # GRASP skill
    "grasp": {
        "object_policy": {"domain": QueryDomain.GRASP_POLICY, "field": "policy_id"},
    },
    # TALK skill
    "talk": {
        "template_id": {"domain": QueryDomain.SPEECH, "field": "text"},
    },
    # TURN_OFF_LIGHT skill
    "turn_off_light": {
        "switch_id": {"domain": QueryDomain.SWITCH, "field": "position"},
    },
}


class SkillParamBinderNode(Node):
    """Skill 参数绑定节点

    职责：
    1. 从 TaskNode.objects 和 aligned_entities 获取实体信息
    2. 将 SkillNode.params 中的占位符替换为实际值
    3. 从知识库查询派生参数 (位置坐标、物体高度、抓取策略、VLM 配置等)
    4. 从知识库查询 Skill 配置参数 (object_height, object_policy 等)
    """

    def __init__(self, knowledge_service: Optional[KnowledgeQueryService] = None):
        super().__init__()
        self._knowledge = knowledge_service or get_knowledge_query_service()

    def prep(self, shared):
        """准备输入数据"""
        task_dag = shared.get("task_dag")
        aligned_task_dag = shared.get("aligned_task_dag")
        session_context = shared.get("Session_Context", {})
        current_entities = session_context.get("current_entities", {})
        return task_dag, aligned_task_dag, current_entities

    def exec(self, inputs):
        """执行参数绑定"""
        task_dag, aligned_task_dag, current_entities = inputs

        if task_dag is None:
            return {"error": "task_dag 为空"}

        results = []
        for task_id, task_node in task_dag.nodes.items():
            if task_node.skill_dag is None:
                continue

            # 构建参数映射表 (包含知识库派生参数)
            param_map = self._build_param_map(task_node, aligned_task_dag, current_entities)

            # 绑定参数
            bound_count = self._bind_params(task_node.skill_dag, param_map)

            # 从知识库补充 Skill 配置参数 (处理 _bind_params 未覆盖的剩余占位符)
            kb_bound_count = self._bind_knowledge_params(task_node.skill_dag)

            results.append({
                "task_id": task_id,
                "bound_count": bound_count,
                "kb_bound_count": kb_bound_count,
                "param_map": param_map,
            })

        return {"binding_results": results}

    def _build_param_map(self, task_node: TaskNode, aligned_task_dag, current_entities: Dict) -> Dict[str, Any]:
        """构建参数映射表

        三阶段构建：
        1. 基础参数：从 TaskNode.objects、aligned_entities、current_entities 获取实体原始名称
        2. 知识库派生参数：用实体名称查询知识库，生成 $xxx_area, $xxx_height 等派生参数
        3. 位置参数：从 aligned_entities 或知识库获取位置坐标
        """
        param_map = {}

        # ========== 阶段1: 基础参数 ==========
        # 从 TaskNode.objects 获取基础参数
        objects = task_node.objects or {}
        for key, value in objects.items():
            param_map[f"${key}"] = value

        # 从 aligned_task_dag 获取对齐后的实体信息
        if aligned_task_dag and hasattr(aligned_task_dag, 'aligned_entities'):
            aligned_entities = aligned_task_dag.aligned_entities or {}
            for name, entity in aligned_entities.items():
                if hasattr(entity, 'world_id') and entity.world_id:
                    if f"${name}" not in param_map:
                        param_map[f"${name}"] = entity.world_id
                if hasattr(entity, 'position') and entity.position:
                    param_map[f"${name}_location"] = entity.position

        # 从 current_entities 补充 (EntityLinkerNode 输出)
        for name, entity_info in current_entities.items():
            if isinstance(entity_info, dict):
                # EntityLinkerNode 输出格式: {raw_name, world_id, position, ...}
                raw_name = entity_info.get("raw_name", name)
                if "world_id" in entity_info and f"${name}" not in param_map:
                    param_map[f"${name}"] = entity_info["world_id"] or raw_name
                if "position" in entity_info and entity_info["position"] and f"${name}_location" not in param_map:
                    param_map[f"${name}_location"] = entity_info["position"]
            elif f"${name}" not in param_map:
                param_map[f"${name}"] = entity_info

        # ========== 阶段2: 知识库派生参数 ==========
        self._derive_knowledge_params(param_map, aligned_task_dag, current_entities)

        return param_map

    def _derive_knowledge_params(self, param_map: Dict[str, Any], aligned_task_dag, current_entities: Dict):
        """从知识库查询派生参数

        根据实体名称查询知识库，生成模板所需的派生参数：
        - $item_area / $item_location → 物品所在区域坐标 (从位置知识库)
        - $item_height → 物体高度 (从物体知识库)
        - $item_policy → 抓取策略 (从抓取策略知识库)
        - $vlm_config → VLM 配置 (从 VLM 知识库)
        - $recipient_workstation / $person_workstation → 人的工位坐标 (从位置知识库)
        - $destination → 目的地坐标 (从位置知识库)
        """
        # --- 物品相关派生参数 ---
        item_name = self._resolve_entity_name("item", param_map, current_entities)
        if item_name:
            # $item_area: 物品所在区域坐标
            if "$item_area" not in param_map:
                # 没有 item_area，尝试从 TaskNode.objects 中查找位置相关的实体
                # 优先查找 source_location, from_location, location 等键
                location_keys = ["source_location", "from_location", "source", "from", "location", "area"]
                location_name = None
                for key in location_keys:
                    if f"${key}" in param_map:
                        location_name = param_map[f"${key}"]
                        break

                # 如果找到位置名称，查询坐标
                if location_name and isinstance(location_name, str):
                    loc = self._query_location(location_name)
                    if loc:
                        param_map["$item_area"] = loc
                else:
                    # 没有找到位置信息，尝试用物品名查位置（兜底方案）
                    loc = self._query_location(item_name)
                    if loc:
                        param_map["$item_area"] = loc
            elif isinstance(param_map.get("$item_area"), str):
                # item_area 是位置名称字符串，解析为坐标
                loc = self._query_location(param_map["$item_area"])
                if loc:
                    param_map["$item_area"] = loc

            # $item_height: 物体高度
            if "$item_height" not in param_map:
                result = self._knowledge.query_exact(QueryDomain.OBJECT, item_name, field="height")
                if result.success and result.value is not None:
                    param_map["$item_height"] = result.value

            # $item_policy: 抓取策略
            if "$item_policy" not in param_map:
                result = self._knowledge.query_exact(QueryDomain.GRASP_POLICY, item_name, field="policy_id")
                if result.success and result.value is not None:
                    param_map["$item_policy"] = result.value

        # --- VLM 配置 (grasp) ---
        if "$vlm_config" not in param_map and item_name:
            loader = self._knowledge._loader
            vlm_config = loader.build_vlm_config(entity=item_name, successor_context="grasp")
            if vlm_config:
                param_map["$vlm_config"] = vlm_config

        # --- VLM 配置 (release) + 放置面实体 ---
        if "$release_surface" not in param_map:
            param_map["$release_surface"] = "桌面空白区域"
        if "$vlm_release_config" not in param_map:
            loader = self._knowledge._loader
            vlm_release_config = loader.build_vlm_config(
                entity=param_map["$release_surface"],
                successor_context="release",
            )
            if vlm_release_config:
                param_map["$vlm_release_config"] = vlm_release_config

        # --- 人/接收者相关派生参数 ---
        recipient_name = self._resolve_entity_name("recipient", param_map, current_entities)
        if recipient_name:
            # $recipient_workstation: 接收者工位坐标
            if "$recipient_workstation" not in param_map:
                loc = self._query_location(recipient_name)
                if loc:
                    param_map["$recipient_workstation"] = loc
            # 同时设置 $recipient_location
            if "$recipient_location" not in param_map and "$recipient_workstation" in param_map:
                param_map["$recipient_location"] = param_map["$recipient_workstation"]

        # $person_workstation (NOTIFY/GUIDE 模板使用)
        person_name = self._resolve_entity_name("person", param_map, current_entities)
        if not person_name:
            person_name = recipient_name
        if person_name and "$person_workstation" not in param_map:
            loc = self._query_location(person_name)
            if loc:
                param_map["$person_workstation"] = loc

        # --- 目的地/位置 (NAV target 需要坐标) ---
        for key in ["destination", "location"]:
            name = self._resolve_entity_name(key, param_map, current_entities)
            if name and f"${key}" in param_map and isinstance(param_map[f"${key}"], str):
                loc = self._query_location(name)
                if loc:
                    param_map[f"${key}"] = loc

        # --- 开关 ---
        switch_name = self._resolve_entity_name("switch", param_map, current_entities)
        if switch_name and "$switch" not in param_map:
            param_map["$switch"] = switch_name

    def _resolve_entity_name(self, key: str, param_map: Dict, current_entities: Dict) -> Optional[str]:
        """从 param_map 或 current_entities 中解析实体的原始名称"""
        # 先从 param_map 中获取
        val = param_map.get(f"${key}")
        if isinstance(val, str):
            return val

        # 从 current_entities 中获取 raw_name
        entity_info = current_entities.get(key)
        if isinstance(entity_info, dict):
            return entity_info.get("raw_name") or entity_info.get("world_id")
        if isinstance(entity_info, str):
            return entity_info

        return None

    def _query_location(self, name: str) -> Optional[List[float]]:
        """查询位置坐标 (精确查询，失败则模糊查询)"""
        result = self._knowledge.query_exact(QueryDomain.LOCATION, name, field="position")
        if result.success and result.value is not None:
            return result.value

        # 精确查询失败，尝试模糊查询
        hits = self._knowledge.query_fuzzy(QueryDomain.LOCATION, name, k=1)
        if hits and hits[0].score > 0:
            metadata = hits[0].metadata or {}
            return metadata.get("position")

        return None

    def _bind_params(self, skill_dag: SkillDAG, param_map: Dict[str, Any]) -> int:
        """将占位符参数替换为实际值

        Returns:
            绑定的参数数量
        """
        bound_count = 0

        for skill_node in skill_dag.nodes.values():
            new_params = {}
            for param_key, param_value in skill_node.params.items():
                if isinstance(param_value, str) and param_value.startswith("$"):
                    # 尝试替换占位符
                    if param_value in param_map:
                        new_params[param_key] = param_map[param_value]
                        bound_count += 1
                    else:
                        # 保留占位符，标记为未绑定
                        new_params[param_key] = param_value
                else:
                    new_params[param_key] = param_value
            skill_node.params = new_params

        return bound_count

    def _bind_knowledge_params(self, skill_dag: SkillDAG) -> int:
        """从知识库查询并绑定 Skill 配置参数

        根据 SKILL_PARAM_KNOWLEDGE_MAP 定义的映射关系，
        从知识库查询 object_height, object_policy, vlm_config 等参数。

        Returns:
            绑定的参数数量
        """
        bound_count = 0

        for skill_node in skill_dag.nodes.values():
            # 获取 skill_type 的字符串值 (枚举 -> 字符串)
            skill_type_str = skill_node.skill_type.value if hasattr(skill_node.skill_type, 'value') else str(skill_node.skill_type)
            if skill_type_str not in SKILL_PARAM_KNOWLEDGE_MAP:
                continue

            param_mapping = SKILL_PARAM_KNOWLEDGE_MAP[skill_type_str]

            for param_name, query_config in param_mapping.items():
                # 跳过已有值的参数
                if param_name in skill_node.params:
                    existing = skill_node.params[param_name]
                    # 如果不是占位符，跳过
                    if not (isinstance(existing, str) and existing.startswith("$")):
                        continue

                # 获取查询键 (通常是实体名称)
                query_key = self._get_query_key(skill_node, param_name)
                if not query_key:
                    continue

                # 执行知识库查询
                result = self._knowledge.query_exact(
                    domain=query_config["domain"],
                    key=query_key,
                    field=query_config.get("field"),
                )

                if result.success and result.value is not None:
                    skill_node.params[param_name] = result.value
                    bound_count += 1

        return bound_count

    def _get_query_key(self, skill_node: SkillNode, param_name: str) -> Optional[str]:
        """获取知识库查询的键

        根据参数名称和 Skill 类型，确定用于查询知识库的键。
        """
        params = skill_node.params
        skill_type = skill_node.skill_type.value if hasattr(skill_node.skill_type, 'value') else str(skill_node.skill_type)

        # 对于 NAV，target 参数本身就是查询键
        if skill_type == "nav" and param_name == "target":
            target = params.get("target")
            if isinstance(target, str) and not target.startswith("$"):
                return target
            # 如果是占位符，尝试从 entity 获取
            return params.get("entity")

        # 对于 LOCALIZE，使用 entity 作为查询键
        if skill_type == "localize":
            return params.get("entity")

        # 对于 GRASP，使用 entity 作为查询键
        if skill_type == "grasp":
            return params.get("entity")

        # 对于 TALK，使用 template_id 作为查询键
        if skill_type == "talk" and param_name == "template_id":
            return params.get("template_id")

        # 对于 TURN_OFF_LIGHT，使用 switch_id 或 target 作为查询键
        if skill_type == "turn_off_light":
            return params.get("switch_id") or params.get("target")

        return None

    def post(self, shared, prep_res, exec_res):
        """后处理"""
        if "error" in exec_res:
            shared["param_bind_error"] = exec_res["error"]
            return "error"

        # 记录绑定结果
        shared["param_binding_results"] = exec_res.get("binding_results", [])
        return "default"
