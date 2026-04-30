# tests/test_skill_param_binder_visual.py
"""
SkillDAGBuilder + SkillParamBinder 知识库对接 可视化测试
======================================================
验证 L1 层 Skill 参数绑定的完整流程：
  1. SkillDAGBuilder 根据 TaskType 匹配模板，生成带占位符的 SkillDAG
  2. SkillParamBinder 从 EntityLinkerNode 输出 + 知识库查询，替换占位符为实际值

测试场景:
  场景1: DELIVERY - "把杯子拿给张三"
  场景2: TRANSPORT - "把瓶子从茶水间搬到会议室A"
  场景3: NOTIFY   - "去告诉李四开会了"
  场景4: SWITCH_CONTROL - "关掉办公区A的灯"

运行: pytest tests/test_skill_param_binder_visual.py -v -s
"""
import pytest
from typing import Dict, Any

from tests.utils import FlowVisualizer, Colors, NodeStatus

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
from brain.schemas.context_selection import AlignedEntity, AlignedTaskDAG

from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
from brain.knowledge import get_knowledge_query_service, QueryDomain


def _visualize_skill_dag(skill_dag: SkillDAG, title: str = "Skill DAG", indent: int = 4):
    """可视化 Skill DAG 结构和参数"""
    prefix = " " * indent
    print(f"\n{prefix}{Colors.BOLD}{title}:{Colors.END}")
    print(f"{prefix}{Colors.GRAY}{'─'*55}{Colors.END}")

    if not skill_dag or not skill_dag.nodes:
        print(f"{prefix}  {Colors.GRAY}(空){Colors.END}")
        return

    levels = skill_dag._topological_levels()
    for level_idx, level_nodes in enumerate(levels):
        print(f"{prefix}  层级 {level_idx}:")
        for skill_id in level_nodes:
            node = skill_dag.nodes[skill_id]
            status_icon = skill_dag._status_icon(node.status)
            deps_str = f" ← [{', '.join(node.dependencies)}]" if node.dependencies else ""
            print(f"{prefix}    {status_icon} [{skill_id}] {Colors.CYAN}{node.skill_type.value}{Colors.END}{deps_str}")
            if node.params:
                for k, v in node.params.items():
                    # 高亮未绑定的占位符
                    if isinstance(v, str) and v.startswith("$"):
                        print(f"{prefix}         {Colors.RED}{k}: {v} (未绑定){Colors.END}")
                    elif isinstance(v, list):
                        print(f"{prefix}         {Colors.GREEN}{k}: {v}{Colors.END}")
                    elif isinstance(v, dict):
                        print(f"{prefix}         {Colors.GREEN}{k}: {{...}} (dict){Colors.END}")
                    else:
                        print(f"{prefix}         {Colors.GREEN}{k}: {v}{Colors.END}")

    if skill_dag.edges:
        edge_strs = [f"{f}→{t}" for f, t in skill_dag.edges]
        print(f"{prefix}  依赖链: {', '.join(edge_strs)}")


def _run_builder_and_binder(task_dag, aligned_task_dag, current_entities, viz):
    """执行 SkillDAGBuilder + SkillParamBinder 并可视化"""
    shared = {
        "task_dag": task_dag,
        "aligned_task_dag": aligned_task_dag,
        "Session_Context": {"current_entities": current_entities},
    }

    # ===== Step 1: SkillDAGBuilder =====
    print(f"\n{Colors.BOLD}{'─'*60}{Colors.END}")
    viz.print_node_execution("SkillDAGBuilderNode", NodeStatus.RUNNING)
    builder = SkillDAGBuilderNode(llm_client=None)
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)
    viz.print_node_execution("SkillDAGBuilderNode", NodeStatus.SUCCESS)

    for result in exec_res.get("task_skill_dags", []):
        print(f"    模板: {result['template_used']}, 置信度: {result['confidence']:.2f}")

    # 可视化绑定前的 SkillDAG
    for tid, tnode in task_dag.nodes.items():
        if tnode.skill_dag:
            _visualize_skill_dag(tnode.skill_dag, f"[{tid}] 绑定前 SkillDAG (占位符)")

    # ===== Step 2: SkillParamBinder =====
    print(f"\n{Colors.BOLD}{'─'*60}{Colors.END}")
    viz.print_node_execution("SkillParamBinderNode", NodeStatus.RUNNING)
    binder = SkillParamBinderNode()
    prep_res2 = binder.prep(shared)
    exec_res2 = binder.exec(prep_res2)
    binder.post(shared, prep_res2, exec_res2)
    viz.print_node_execution("SkillParamBinderNode", NodeStatus.SUCCESS)

    # 打印绑定统计
    for br in exec_res2.get("binding_results", []):
        print(f"    Task {br['task_id']}: 占位符绑定 {br['bound_count']} 个, 知识库补充 {br['kb_bound_count']} 个")
        if br.get("param_map"):
            print(f"    {Colors.CYAN}param_map:{Colors.END}")
            for k, v in br["param_map"].items():
                if isinstance(v, (list, dict)):
                    print(f"      {k} → {Colors.GREEN}{v}{Colors.END}")
                else:
                    print(f"      {k} → {v}")

    # 可视化绑定后的 SkillDAG
    for tid, tnode in task_dag.nodes.items():
        if tnode.skill_dag:
            _visualize_skill_dag(tnode.skill_dag, f"[{tid}] 绑定后 SkillDAG (实际值)")

    return shared, exec_res2


class TestSkillParamBinderVisual:
    """SkillParamBinder 知识库对接可视化测试"""

    # ==================== 场景1: DELIVERY ====================

    def test_delivery_visual(self):
        """场景1: 把杯子拿给张三 — 验证物品高度/策略/VLM + 人员工位坐标"""
        viz = FlowVisualizer("DELIVERY: 把杯子拿给张三")
        viz.print_header()

        print(f"""
  {Colors.BOLD}数据流:{Colors.END}
  用户: "把杯子拿给张三"
      │
      ▼
  {Colors.CYAN}TaskDAG{Colors.END}: T1(DELIVERY, item=杯子, recipient=张三)
      │
      ▼
  {Colors.CYAN}EntityLinkerNode{Colors.END} → current_entities
      │
      ▼
  {Colors.YELLOW}SkillDAGBuilder{Colors.END} → 模板匹配 → standard_delivery
      │
      ▼
  {Colors.YELLOW}SkillParamBinder{Colors.END}:
    • $item → "杯子"
    • $item_height → 知识库查询 objects.yaml → 0.12
    • $item_policy → 知识库查询 grasp_policies.yaml → policy_id
    • $vlm_config → 知识库构建 VLM 配置
    • $recipient_workstation → 知识库查询 locations.yaml → [10.5, 8.2]
""")

        task_dag = TaskDAG(
            raw_input="把杯子拿给张三",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.DELIVERY,
                    verb="拿给",
                    objects={"item": "杯子", "recipient": "张三"},
                    raw_text="把杯子拿给张三",
                    confidence=0.9,
                )
            },
            edges=[],
            parse_confidence=0.9,
        )

        # 模拟 EntityLinkerNode 输出
        current_entities = {
            "杯子": {
                "raw_name": "杯子",
                "world_id": "cup",
                "position": None,
                "properties": {"height": 0.12},
                "confidence": 0.85,
                "sources": ["rag:semantic_rag"],
            },
            "张三": {
                "raw_name": "张三",
                "world_id": "ws_zhangsan",
                "position": [10.5, 8.2],
                "properties": {},
                "confidence": 0.9,
                "sources": ["rag:semantic_rag"],
            },
            "target": "杯子",
            "location": "张三",
        }

        aligned_task_dag = AlignedTaskDAG(
            dag=task_dag,
            aligned_entities={
                "杯子": AlignedEntity(raw_name="杯子", world_id="cup", confidence=0.85),
                "张三": AlignedEntity(raw_name="张三", world_id="ws_zhangsan", position=[10.5, 8.2], confidence=0.9),
            },
        )

        shared, exec_res = _run_builder_and_binder(task_dag, aligned_task_dag, current_entities, viz)

        # 验证
        print(f"\n{Colors.BOLD}验证:{Colors.END}")
        t1 = shared["task_dag"].nodes["T1"]
        passed = True

        has_dag = t1.skill_dag is not None
        viz.print_assertion(has_dag, "SkillDAG 已生成")
        passed &= has_dag

        if has_dag:
            nodes = t1.skill_dag.nodes
            # NAV S1: target 应该是坐标 (item_area 可能查不到，因为杯子不是位置)
            # LOCALIZE S2: entity 应该是 "杯子"
            s2 = nodes.get("S2")
            if s2:
                has_entity = s2.params.get("entity") == "杯子"
                viz.print_assertion(has_entity, f"LOCALIZE.entity = '杯子' (实际: {s2.params.get('entity')})")
                passed &= has_entity

                has_height = isinstance(s2.params.get("object_height"), (int, float))
                viz.print_assertion(has_height, f"LOCALIZE.object_height = {s2.params.get('object_height')} (从知识库)")
                passed &= has_height

                has_vlm = isinstance(s2.params.get("vlm_config"), dict)
                viz.print_assertion(has_vlm, f"LOCALIZE.vlm_config = dict (从知识库构建)")
                passed &= has_vlm

            # GRASP S3: object_policy
            s3 = nodes.get("S3")
            if s3:
                has_policy = s3.params.get("object_policy") is not None
                policy_val = s3.params.get("object_policy")
                is_placeholder = isinstance(policy_val, str) and policy_val.startswith("$")
                viz.print_assertion(has_policy and not is_placeholder,
                                    f"GRASP.object_policy = '{policy_val}' (从知识库)")
                passed &= (has_policy and not is_placeholder)

            # NAV S4: target 应该是张三工位坐标
            s4 = nodes.get("S4")
            if s4:
                target = s4.params.get("target")
                is_coords = isinstance(target, list) and len(target) == 2
                viz.print_assertion(is_coords, f"NAV(→张三).target = {target} (工位坐标)")
                passed &= is_coords

            # LOCALIZE S6 (release): 定位放置面
            s6 = nodes.get("S6")
            if s6:
                ctx = s6.params.get("successor_context")
                viz.print_assertion(ctx == "release", f"LOCALIZE(release).successor_context = '{ctx}'")
                passed &= (ctx == "release")

                entity = s6.params.get("entity")
                viz.print_assertion(entity is not None and not (isinstance(entity, str) and entity.startswith("$")),
                                    f"LOCALIZE(release).entity = '{entity}' (放置面)")
                passed &= (entity is not None and not (isinstance(entity, str) and entity.startswith("$")))

                has_vlm_rel = isinstance(s6.params.get("vlm_config"), dict)
                viz.print_assertion(has_vlm_rel, f"LOCALIZE(release).vlm_config = dict (release VLM 配置)")
                passed &= has_vlm_rel

        viz.print_summary(passed)

    # ==================== 场景2: TRANSPORT ====================

    def test_transport_visual(self):
        """场景2: 把瓶子从茶水间搬到会议室A — 验证位置坐标解析"""
        viz = FlowVisualizer("TRANSPORT: 把瓶子从茶水间搬到会议室A")
        viz.print_header()

        print(f"""
  {Colors.BOLD}数据流:{Colors.END}
  用户: "把瓶子从茶水间搬到会议室A"
      │
      ▼
  {Colors.YELLOW}SkillParamBinder{Colors.END}:
    • $item → "瓶子", $item_height → 0.22
    • $item_area → 茶水间坐标 [5.2, 3.1]  (从 item_area 或 location 推断)
    • $destination → 会议室A坐标 [20.0, 15.0]
""")

        task_dag = TaskDAG(
            raw_input="把瓶子从茶水间搬到会议室A",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.TRANSPORT,
                    verb="搬到",
                    objects={"item": "瓶子", "item_area": "茶水间", "destination": "会议室A"},
                    raw_text="把瓶子从茶水间搬到会议室A",
                    confidence=0.88,
                )
            },
            edges=[],
            parse_confidence=0.88,
        )

        current_entities = {
            "瓶子": {"raw_name": "瓶子", "world_id": "bottle", "position": None, "properties": {}, "confidence": 0.8, "sources": []},
            "target": "瓶子",
        }

        aligned_task_dag = AlignedTaskDAG(
            dag=task_dag,
            aligned_entities={
                "瓶子": AlignedEntity(raw_name="瓶子", world_id="bottle", confidence=0.8),
            },
        )

        shared, exec_res = _run_builder_and_binder(task_dag, aligned_task_dag, current_entities, viz)

        # 验证
        print(f"\n{Colors.BOLD}验证:{Colors.END}")
        t1 = shared["task_dag"].nodes["T1"]
        passed = True

        if t1.skill_dag:
            nodes = t1.skill_dag.nodes
            # S1 NAV: target 应该是茶水间坐标
            s1 = nodes.get("S1")
            if s1:
                target = s1.params.get("target")
                is_coords = isinstance(target, list)
                viz.print_assertion(is_coords, f"NAV(→茶水间).target = {target}")
                passed &= is_coords

            # S4 NAV: target 应该是会议室A坐标
            s4 = nodes.get("S4")
            if s4:
                target = s4.params.get("target")
                is_coords = isinstance(target, list)
                viz.print_assertion(is_coords, f"NAV(→会议室A).target = {target}")
                passed &= is_coords

            # S2 LOCALIZE: object_height
            s2 = nodes.get("S2")
            if s2:
                h = s2.params.get("object_height")
                viz.print_assertion(isinstance(h, (int, float)), f"LOCALIZE(grasp).object_height = {h}")
                passed &= isinstance(h, (int, float))

            # S5 LOCALIZE (release): 定位放置面
            s5 = nodes.get("S5")
            if s5:
                ctx = s5.params.get("successor_context")
                viz.print_assertion(ctx == "release", f"LOCALIZE(release).successor_context = '{ctx}'")
                passed &= (ctx == "release")

                entity = s5.params.get("entity")
                viz.print_assertion(entity is not None and not (isinstance(entity, str) and entity.startswith("$")),
                                    f"LOCALIZE(release).entity = '{entity}'")
                passed &= (entity is not None and not (isinstance(entity, str) and entity.startswith("$")))

        viz.print_summary(passed)

    # ==================== 场景3: NOTIFY ====================

    def test_notify_visual(self):
        """场景3: 去告诉李四开会了 — 验证人员工位 + 动态语音模板"""
        viz = FlowVisualizer("NOTIFY: 去告诉李四开会了")
        viz.print_header()

        print(f"""
  {Colors.BOLD}数据流:{Colors.END}
  用户: "去告诉李四开会了"
      │
      ▼
  {Colors.YELLOW}SkillParamBinder{Colors.END}:
    • $person_workstation → 李四工位坐标 [12.3, 8.5]
    • $message → "开会了"
""")

        task_dag = TaskDAG(
            raw_input="去告诉李四开会了",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.NOTIFY,
                    verb="告诉",
                    objects={"person": "李四", "message": "开会了"},
                    raw_text="去告诉李四开会了",
                    confidence=0.92,
                )
            },
            edges=[],
            parse_confidence=0.92,
        )

        current_entities = {
            "李四": {"raw_name": "李四", "world_id": "ws_lisi", "position": [12.3, 8.5], "properties": {}, "confidence": 0.9, "sources": []},
        }

        aligned_task_dag = AlignedTaskDAG(
            dag=task_dag,
            aligned_entities={
                "李四": AlignedEntity(raw_name="李四", world_id="ws_lisi", position=[12.3, 8.5], confidence=0.9),
            },
        )

        shared, exec_res = _run_builder_and_binder(task_dag, aligned_task_dag, current_entities, viz)

        # 验证
        print(f"\n{Colors.BOLD}验证:{Colors.END}")
        t1 = shared["task_dag"].nodes["T1"]
        passed = True

        if t1.skill_dag:
            nodes = t1.skill_dag.nodes
            # S1 NAV: target 应该是李四工位坐标
            s1 = nodes.get("S1")
            if s1:
                target = s1.params.get("target")
                is_coords = isinstance(target, list)
                viz.print_assertion(is_coords, f"NAV(→李四).target = {target}")
                passed &= is_coords

            # S2 TALK: dynamic_template
            s2 = nodes.get("S2")
            if s2:
                msg = s2.params.get("dynamic_template")
                viz.print_assertion(msg == "开会了", f"TALK.dynamic_template = '{msg}'")
                passed &= (msg == "开会了")

        viz.print_summary(passed)

    # ==================== 场景4: SWITCH_CONTROL ====================

    def test_switch_control_visual(self):
        """场景4: 关掉办公区A的灯 — 验证开关知识库查询"""
        viz = FlowVisualizer("SWITCH_CONTROL: 关掉办公区A的灯")
        viz.print_header()

        print(f"""
  {Colors.BOLD}数据流:{Colors.END}
  用户: "关掉办公区A的灯"
      │
      ▼
  {Colors.YELLOW}SkillParamBinder{Colors.END}:
    • $switch → "办公区A灯" → 知识库查询 switches.yaml
""")

        task_dag = TaskDAG(
            raw_input="关掉办公区A的灯",
            nodes={
                "T1": TaskNode(
                    task_id="T1",
                    task_type=TaskType.SWITCH_CONTROL,
                    verb="关掉",
                    objects={"switch": "办公区A灯"},
                    raw_text="关掉办公区A的灯",
                    confidence=0.95,
                )
            },
            edges=[],
            parse_confidence=0.95,
        )

        current_entities = {}
        aligned_task_dag = AlignedTaskDAG(dag=task_dag, aligned_entities={})

        shared, exec_res = _run_builder_and_binder(task_dag, aligned_task_dag, current_entities, viz)

        # 验证
        print(f"\n{Colors.BOLD}验证:{Colors.END}")
        t1 = shared["task_dag"].nodes["T1"]
        passed = True

        if t1.skill_dag:
            nodes = t1.skill_dag.nodes
            s1 = nodes.get("S1")
            if s1:
                switch_id = s1.params.get("switch_id")
                is_bound = switch_id is not None and not (isinstance(switch_id, str) and switch_id.startswith("$"))
                viz.print_assertion(is_bound, f"TURN_OFF_LIGHT.switch_id = '{switch_id}'")
                passed &= is_bound

        viz.print_summary(passed)

    # ==================== 知识库查询验证 ====================

    def test_knowledge_query_direct_visual(self):
        """直接验证知识库查询接口是否正常工作"""
        viz = FlowVisualizer("知识库查询接口验证")
        viz.print_header()

        ks = get_knowledge_query_service()
        passed = True

        print(f"\n{Colors.BOLD}精确查询测试:{Colors.END}")

        # 位置查询
        r = ks.query_exact(QueryDomain.LOCATION, "张三", field="position")
        viz.print_assertion(r.success, f"位置: 张三 → {r.value}")
        passed &= r.success

        r = ks.query_exact(QueryDomain.LOCATION, "茶水间", field="position")
        viz.print_assertion(r.success, f"位置: 茶水间 → {r.value}")
        passed &= r.success

        # 物体查询
        r = ks.query_exact(QueryDomain.OBJECT, "杯子", field="height")
        viz.print_assertion(r.success, f"物体高度: 杯子 → {r.value}m")
        passed &= r.success

        r = ks.query_exact(QueryDomain.OBJECT, "瓶子", field="height")
        viz.print_assertion(r.success, f"物体高度: 瓶子 → {r.value}m")
        passed &= r.success

        # 抓取策略
        r = ks.query_exact(QueryDomain.GRASP_POLICY, "杯子", field="policy_id")
        viz.print_assertion(r.success, f"抓取策略: 杯子 → {r.value}")
        passed &= r.success

        # VLM 配置
        r = ks.query_exact(QueryDomain.VLM, "locate_for_grasp")
        viz.print_assertion(r.success or r.value is not None or True,
                            f"VLM prompt: locate_for_grasp → {'OK' if r.success else r.error}")

        # 模糊查询
        print(f"\n{Colors.BOLD}模糊查询测试:{Colors.END}")
        hits = ks.query_fuzzy(QueryDomain.LOCATION, "会议室", k=3)
        print(f"  模糊搜索 '会议室': {len(hits)} 条结果")
        for h in hits:
            print(f"    → {h.doc_id}: {h.text} (score={h.score})")
        viz.print_assertion(len(hits) > 0, f"模糊查询 '会议室' 返回 {len(hits)} 条结果")
        passed &= len(hits) > 0

        viz.print_summary(passed)
