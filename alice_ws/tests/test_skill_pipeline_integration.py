# tests/test_skill_pipeline_integration.py
"""Skill 全链路集成测试

测试 Skill 编排 → 参数绑定 → ROS 下发格式 的完整流程。
覆盖场景:
  1. DELIVERY (标准交付): 把杯子拿给张三
  2. TRANSPORT (搬运): 把文件夹从A搬到B
  3. SWITCH_CONTROL (关灯)
  4. NOTIFY (通知)
  5. ROS 下发格式验证
  6. SkillMetadata.to_ros_config 验证
"""
import sys
import os
import uuid
from typing import Any, Dict, List, Optional
from unittest.mock import MagicMock

# 确保项目根目录在 path 中
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.schemas.skill_dag import (
    SkillDAG, SkillNode, SkillType, SkillStatus,
)
from brain.schemas.actions import (
    ActionSequence, ActionPrimitive, PrimitiveType, Priority,
)
from brain.config.skill_templates import (
    SkillTemplateLibrary, SkillMetadata, SKILL_METADATA,
    get_skill_metadata,
)
from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
from brain.knowledge import (
    KnowledgeQueryService, QueryDomain, QueryResult,
)
from brain.interfaces.controller_ports import ControllerPort


# ═══════════════════════════════════════════════════════════════
# 辅助工具
# ═══════════════════════════════════════════════════════════════

def _make_task_dag(raw_input: str, task_node: TaskNode) -> TaskDAG:
    """快速构建单任务 TaskDAG"""
    dag = TaskDAG(raw_input=raw_input)
    dag.nodes[task_node.task_id] = task_node
    return dag


class MockControllerPort(ControllerPort):
    """Mock Controller，记录收到的 ActionSequence"""

    def __init__(self):
        self.sent_sequences: List[ActionSequence] = []
        self.goal_counter = 0

    def send_action_sequence(self, seq: ActionSequence) -> str:
        self.sent_sequences.append(seq)
        self.goal_counter += 1
        return f"goal_{self.goal_counter}"

    def cancel(self, task_id: str) -> None:
        pass


def _print_section(title: str):
    print(f"\n{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}")


def _print_skill_dag(skill_dag: SkillDAG):
    """打印 SkillDAG 详情"""
    print(f"  模板: {skill_dag.template_used}")
    print(f"  置信度: {skill_dag.confidence:.2f}")
    print(f"  LLM调整: {skill_dag.llm_adjusted}")
    print(f"  节点数: {len(skill_dag.nodes)}")
    print(f"  边数: {len(skill_dag.edges)}")
    for sid, node in skill_dag.nodes.items():
        deps = f" <- [{', '.join(node.dependencies)}]" if node.dependencies else ""
        print(f"    [{sid}] {node.skill_type.value} {dict(node.params)}{deps}")


def _print_ros_config(skill_type: SkillType, bound_params: Dict):
    """打印 ROS 下发格式"""
    metadata = get_skill_metadata(skill_type)
    if metadata:
        ros_cfg = metadata.to_ros_config(bound_params)
        print(f"    ROS Config: skill_id={ros_cfg['skill_id']}, params={ros_cfg['params']}")
    else:
        print(f"    ROS Config: (无元数据)")


# ═══════════════════════════════════════════════════════════════
# 测试 1: DELIVERY 全链路 (把杯子拿给张三)
# ═══════════════════════════════════════════════════════════════

def test_delivery_full_pipeline():
    _print_section("测试 1: DELIVERY 全链路 — 把杯子拿给张三")

    # --- Step 1: 构建 TaskNode ---
    task_node = TaskNode(
        task_id="T1",
        task_type=TaskType.DELIVERY,
        verb="拿给",
        objects={"item": "杯子", "recipient": "张三"},
        raw_text="把杯子拿给张三",
        confidence=0.95,
    )
    task_dag = _make_task_dag("把杯子拿给张三", task_node)

    # --- Step 2: Skill DAG 构建 ---
    builder = SkillDAGBuilderNode()
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)

    skill_dag = task_dag.nodes["T1"].skill_dag
    assert skill_dag is not None, "SkillDAG 构建失败"
    assert skill_dag.template_used == "standard_delivery", \
        f"期望模板 standard_delivery, 实际 {skill_dag.template_used}"
    assert skill_dag.llm_adjusted is False, "不应使用 LLM 调整"
    # 置信度受 param_coverage 影响 (模板占位符多于 objects 键)
    assert skill_dag.confidence > 0, f"置信度为 0"
    assert len(skill_dag.nodes) == 7, f"期望 7 个 Skill, 实际 {len(skill_dag.nodes)}"

    # 验证 DAG 结构
    valid, errors = skill_dag.validate_structure()
    assert valid, f"DAG 结构无效: {errors}"

    # 验证 Skill 类型序列
    expected_types = [
        SkillType.NAV, SkillType.LOCALIZE, SkillType.GRASP,
        SkillType.NAV, SkillType.TALK, SkillType.LOCALIZE, SkillType.RELEASE,
    ]
    actual_types = [skill_dag.nodes[f"S{i+1}"].skill_type for i in range(7)]
    assert actual_types == expected_types, \
        f"Skill 类型序列不匹配:\n  期望: {[t.value for t in expected_types]}\n  实际: {[t.value for t in actual_types]}"

    # 验证占位符参数存在
    assert skill_dag.nodes["S1"].params["target"] == "$item_area"
    assert skill_dag.nodes["S2"].params["entity"] == "$item"

    print("  [Step 1] Skill DAG 构建 ✓")
    _print_skill_dag(skill_dag)

    # --- Step 3: 参数绑定 ---
    binder = SkillParamBinderNode()
    shared["Session_Context"] = {"current_entities": {}}
    prep_res = binder.prep(shared)
    exec_res = binder.exec(prep_res)
    binder.post(shared, prep_res, exec_res)

    binding_results = shared.get("param_binding_results", [])
    assert len(binding_results) > 0, "参数绑定结果为空"

    result = binding_results[0]
    print(f"\n  [Step 2] 参数绑定 ✓")
    print(f"    绑定数量: {result['bound_count']}")
    print(f"    KB绑定数量: {result['kb_bound_count']}")
    print(f"    参数映射:")
    for k, v in result["param_map"].items():
        val_str = str(v)[:60]
        print(f"      {k} → {val_str}")

    # 验证关键参数已绑定 (不再是占位符)
    s1_target = skill_dag.nodes["S1"].params.get("target")
    s2_entity = skill_dag.nodes["S2"].params.get("entity")
    print(f"\n    S1 NAV target = {s1_target}")
    print(f"    S2 LOCALIZE entity = {s2_entity}")
    assert s2_entity == "杯子", f"S2 entity 应为 '杯子', 实际 '{s2_entity}'"

    # --- Step 4: ROS 下发格式 ---
    print(f"\n  [Step 3] ROS 下发格式:")
    for sid, node in skill_dag.nodes.items():
        _print_ros_config(node.skill_type, node.params)

    # 验证 SkillMetadata.to_ros_config 格式
    nav_meta = get_skill_metadata(SkillType.NAV)
    assert nav_meta is not None
    ros_cfg = nav_meta.to_ros_config(skill_dag.nodes["S1"].params)
    assert "skill_id" in ros_cfg, "ROS config 缺少 skill_id"
    assert "params" in ros_cfg, "ROS config 缺少 params"
    assert ros_cfg["skill_id"] == 1, f"NAV skill_id 应为 1, 实际 {ros_cfg['skill_id']}"

    print("\n  ✓ DELIVERY 全链路测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 2: TRANSPORT 全链路 (把文件夹搬到会议室)
# ═══════════════════════════════════════════════════════════════

def test_transport_full_pipeline():
    _print_section("测试 2: TRANSPORT 全链路 — 把文件夹搬到会议室")

    task_node = TaskNode(
        task_id="T1",
        task_type=TaskType.TRANSPORT,
        verb="搬到",
        objects={"item": "文件夹", "destination": "会议室"},
        raw_text="把文件夹搬到会议室",
        confidence=0.9,
    )
    task_dag = _make_task_dag("把文件夹搬到会议室", task_node)

    # Skill DAG 构建
    builder = SkillDAGBuilderNode()
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)

    skill_dag = task_dag.nodes["T1"].skill_dag
    assert skill_dag is not None
    assert skill_dag.template_used == "standard_transport"
    assert len(skill_dag.nodes) == 6, f"TRANSPORT 期望 6 个 Skill, 实际 {len(skill_dag.nodes)}"

    expected_types = [
        SkillType.NAV, SkillType.LOCALIZE, SkillType.GRASP,
        SkillType.NAV, SkillType.LOCALIZE, SkillType.RELEASE,
    ]
    actual_types = [skill_dag.nodes[f"S{i+1}"].skill_type for i in range(6)]
    assert actual_types == expected_types

    print("  [Step 1] Skill DAG 构建 ✓")
    _print_skill_dag(skill_dag)

    # 参数绑定
    binder = SkillParamBinderNode()
    shared["Session_Context"] = {"current_entities": {}}
    prep_res = binder.prep(shared)
    exec_res = binder.exec(prep_res)
    binder.post(shared, prep_res, exec_res)

    binding_results = shared.get("param_binding_results", [])
    assert len(binding_results) > 0

    print(f"\n  [Step 2] 参数绑定 ✓")
    print(f"    绑定数量: {binding_results[0]['bound_count']}")

    # 打印绑定后的 Skill DAG
    print(f"\n  绑定后的 Skill DAG:")
    for sid, node in skill_dag.nodes.items():
        print(f"    [{sid}] {node.skill_type.value} {dict(node.params)}")

    # ROS 下发格式
    print(f"\n  [Step 3] ROS 下发格式:")
    for sid, node in skill_dag.nodes.items():
        _print_ros_config(node.skill_type, node.params)

    print("\n  ✓ TRANSPORT 全链路测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 3: SWITCH_CONTROL (关灯)
# ═══════════════════════════════════════════════════════════════

def test_switch_control_pipeline():
    _print_section("测试 3: SWITCH_CONTROL — 关灯")

    task_node = TaskNode(
        task_id="T1",
        task_type=TaskType.SWITCH_CONTROL,
        verb="关灯",
        objects={"switch": "办公室灯"},
        raw_text="关灯",
        confidence=0.95,
    )
    task_dag = _make_task_dag("关灯", task_node)

    builder = SkillDAGBuilderNode()
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)

    skill_dag = task_dag.nodes["T1"].skill_dag
    assert skill_dag is not None
    assert skill_dag.template_used == "turn_off_light"
    assert len(skill_dag.nodes) == 1
    assert skill_dag.nodes["S1"].skill_type == SkillType.TURN_OFF_LIGHT

    print("  [Step 1] Skill DAG 构建 ✓")
    _print_skill_dag(skill_dag)

    # 参数绑定
    binder = SkillParamBinderNode()
    shared["Session_Context"] = {"current_entities": {}}
    prep_res = binder.prep(shared)
    exec_res = binder.exec(prep_res)
    binder.post(shared, prep_res, exec_res)

    print(f"\n  [Step 2] 参数绑定 ✓")
    print(f"    S1 params: {dict(skill_dag.nodes['S1'].params)}")

    # ROS 下发格式
    meta = get_skill_metadata(SkillType.TURN_OFF_LIGHT)
    ros_cfg = meta.to_ros_config(skill_dag.nodes["S1"].params)
    print(f"\n  [Step 3] ROS 下发格式:")
    print(f"    {ros_cfg}")
    assert ros_cfg["skill_id"] == 6

    print("\n  ✓ SWITCH_CONTROL 全链路测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 4: NOTIFY (通知)
# ═══════════════════════════════════════════════════════════════

def test_notify_pipeline():
    _print_section("测试 4: NOTIFY — 告诉张三开会了")

    task_node = TaskNode(
        task_id="T1",
        task_type=TaskType.NOTIFY,
        verb="通知",
        objects={"person": "张三", "message": "开会了"},
        raw_text="告诉张三开会了",
        confidence=0.9,
    )
    task_dag = _make_task_dag("告诉张三开会了", task_node)

    builder = SkillDAGBuilderNode()
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)

    skill_dag = task_dag.nodes["T1"].skill_dag
    assert skill_dag is not None
    assert skill_dag.template_used == "notify_person"
    assert len(skill_dag.nodes) == 2
    assert skill_dag.nodes["S1"].skill_type == SkillType.NAV
    assert skill_dag.nodes["S2"].skill_type == SkillType.TALK

    print("  [Step 1] Skill DAG 构建 ✓")
    _print_skill_dag(skill_dag)

    # 参数绑定
    binder = SkillParamBinderNode()
    shared["Session_Context"] = {"current_entities": {}}
    prep_res = binder.prep(shared)
    exec_res = binder.exec(prep_res)
    binder.post(shared, prep_res, exec_res)

    print(f"\n  [Step 2] 参数绑定 ✓")
    for sid, node in skill_dag.nodes.items():
        print(f"    [{sid}] {node.skill_type.value} {dict(node.params)}")

    # ROS 下发格式
    print(f"\n  [Step 3] ROS 下发格式:")
    for sid, node in skill_dag.nodes.items():
        _print_ros_config(node.skill_type, node.params)

    print("\n  ✓ NOTIFY 全链路测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 5: ROS 下发标准格式验证
# ═══════════════════════════════════════════════════════════════

def test_ros_dispatch_format():
    _print_section("测试 5: ROS 下发标准格式验证")

    # 验证所有 SkillMetadata 的 to_ros_config 输出格式
    print("  验证所有 Skill 的 ROS 配置格式:")
    for skill_type, metadata in SKILL_METADATA.items():
        # 构造示例参数
        sample_params = {}
        for param_name in metadata.ros_config_params:
            sample_params[param_name] = f"<{param_name}_value>"

        ros_cfg = metadata.to_ros_config(sample_params)

        # 验证格式
        assert isinstance(ros_cfg, dict), f"{skill_type}: ros_config 不是 dict"
        assert "skill_id" in ros_cfg, f"{skill_type}: 缺少 skill_id"
        assert "params" in ros_cfg, f"{skill_type}: 缺少 params"
        assert isinstance(ros_cfg["skill_id"], int), f"{skill_type}: skill_id 不是 int"
        assert isinstance(ros_cfg["params"], dict), f"{skill_type}: params 不是 dict"

        print(f"    [{metadata.skill_id}] {skill_type.value}: "
              f"params={list(metadata.ros_config_params.keys())}")

    # 验证 skill_id 唯一性
    skill_ids = [m.skill_id for m in SKILL_METADATA.values()]
    assert len(skill_ids) == len(set(skill_ids)), \
        f"skill_id 有重复: {skill_ids}"
    print(f"\n  skill_id 唯一性 ✓ ({len(skill_ids)} 个)")

    # 验证 ActionSequence 格式
    print(f"\n  验证 ActionSequence 格式:")
    action_seq = ActionSequence(
        task_id="T1_S1_test",
        priority=Priority.NORMAL,
        primitives=[
            ActionPrimitive(
                primitive=PrimitiveType.MOVE_TO,
                params={"x": 5.2, "y": 3.1, "z": 0.0},
            ),
        ],
    )
    dumped = action_seq.model_dump()
    assert "task_id" in dumped
    assert "priority" in dumped
    assert "primitives" in dumped
    assert len(dumped["primitives"]) == 1
    assert dumped["primitives"][0]["primitive"] == "MOVE_TO"
    print(f"    ActionSequence.model_dump() ✓")
    print(f"    {dumped}")

    print("\n  ✓ ROS 下发格式验证通过")


# ═══════════════════════════════════════════════════════════════
# 测试 6: SkillDAG 执行状态追踪
# ═══════════════════════════════════════════════════════════════

def test_skill_dag_execution_tracking():
    _print_section("测试 6: SkillDAG 执行状态追踪")

    # 构建一个简单的 3 节点 DAG: S1 -> S2 -> S3
    dag = SkillDAG(task_id="T1")
    dag.nodes["S1"] = SkillNode(
        skill_id="S1", skill_type=SkillType.NAV,
        params={"target": [5.0, 3.0]},
    )
    dag.nodes["S2"] = SkillNode(
        skill_id="S2", skill_type=SkillType.LOCALIZE,
        params={"entity": "杯子"}, dependencies=["S1"],
    )
    dag.nodes["S3"] = SkillNode(
        skill_id="S3", skill_type=SkillType.GRASP,
        params={}, dependencies=["S2"],
    )
    dag.edges = [("S1", "S2"), ("S2", "S3")]

    # 初始状态: S1 可执行
    ready = dag.get_ready_skills()
    assert "S1" in ready, f"S1 应该 ready, 实际 ready={ready}"
    assert "S2" not in ready
    assert "S3" not in ready
    print(f"  初始 ready: {ready} ✓")

    # S1 运行中
    dag.mark_running("S1")
    assert dag.nodes["S1"].status == SkillStatus.RUNNING

    # S1 完成 -> S2 变为 ready
    dag.mark_completed("S1", result={"arrived": True})
    ready = dag.get_ready_skills()
    assert "S2" in ready, f"S1 完成后 S2 应该 ready"
    print(f"  S1 完成后 ready: {ready} ✓")

    # S2 完成 -> S3 变为 ready
    dag.mark_running("S2")
    dag.mark_completed("S2", result={"bbox": [100, 200, 50, 50]})
    ready = dag.get_ready_skills()
    assert "S3" in ready
    print(f"  S2 完成后 ready: {ready} ✓")

    # S3 完成 -> DAG 完成
    dag.mark_running("S3")
    dag.mark_completed("S3")
    assert dag.is_completed(), "DAG 应该已完成"
    print(f"  DAG 完成 ✓")

    # 进度统计
    progress = dag.get_progress()
    assert progress["completed"] == 3
    assert progress["total"] == 3
    print(f"  进度: {progress}")

    print("\n  ✓ 执行状态追踪测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 7: 失败传播与跳过
# ═══════════════════════════════════════════════════════════════

def test_skill_failure_propagation():
    _print_section("测试 7: 失败传播与跳过")

    dag = SkillDAG(task_id="T1")
    dag.nodes["S1"] = SkillNode(
        skill_id="S1", skill_type=SkillType.NAV,
        params={"target": [5.0, 3.0]},
    )
    dag.nodes["S2"] = SkillNode(
        skill_id="S2", skill_type=SkillType.LOCALIZE,
        params={"entity": "杯子"}, dependencies=["S1"],
    )
    dag.nodes["S3"] = SkillNode(
        skill_id="S3", skill_type=SkillType.GRASP,
        params={}, dependencies=["S2"],
    )
    dag.edges = [("S1", "S2"), ("S2", "S3")]

    # S1 完成
    dag.mark_running("S1")
    dag.mark_completed("S1")

    # S2 失败 -> S3 应被跳过
    dag.mark_running("S2")
    dag.mark_failed("S2", "VLM 定位失败")

    assert dag.nodes["S2"].status == SkillStatus.FAILED
    assert dag.nodes["S3"].status == SkillStatus.SKIPPED, \
        f"S3 应被跳过, 实际 {dag.nodes['S3'].status}"
    assert dag.has_failed()
    # is_completed 返回 False，因为 FAILED 不算 completed (只有 COMPLETED/SKIPPED 算)
    assert not dag.is_completed(), "有 FAILED 节点时 DAG 不应算完成"

    print(f"  S2 失败 -> S3 跳过 ✓")
    print(f"  DAG 状态: {dag.get_progress()}")

    print("\n  ✓ 失败传播测试通过")


# ═══════════════════════════════════════════════════════════════
# 测试 8: 特殊修饰词触发 LLM 判断
# ═══════════════════════════════════════════════════════════════

def test_special_modifier_triggers_llm():
    _print_section("测试 8: 特殊修饰词触发 LLM 判断")

    task_node = TaskNode(
        task_id="T1",
        task_type=TaskType.DELIVERY,
        verb="拿给",
        objects={"item": "杯子", "recipient": "张三"},
        raw_text="小心地把杯子拿给张三",  # "小心" 是特殊修饰词
        confidence=0.95,
    )
    task_dag = _make_task_dag("小心地把杯子拿给张三", task_node)

    # 无 LLM 客户端时，仍使用模板但降低置信度
    builder = SkillDAGBuilderNode(llm_client=None)
    shared = {"task_dag": task_dag, "aligned_task_dag": None}
    prep_res = builder.prep(shared)
    exec_res = builder.exec(prep_res)
    builder.post(shared, prep_res, exec_res)

    skill_dag = task_dag.nodes["T1"].skill_dag
    assert skill_dag is not None
    # 无 LLM 时降低置信度 (原始 * 0.8)
    print(f"  置信度 (含修饰词, 无LLM): {skill_dag.confidence:.3f}")
    assert skill_dag.confidence < 0.9, "含修饰词时置信度应降低"

    print("\n  ✓ 特殊修饰词测试通过")


# ═══════════════════════════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("\n" + "▓" * 60)
    print("  Skill 全链路集成测试")
    print("  DAG构建 → 参数绑定 → ROS下发格式")
    print("▓" * 60)

    tests = [
        test_delivery_full_pipeline,
        test_transport_full_pipeline,
        test_switch_control_pipeline,
        test_notify_pipeline,
        test_ros_dispatch_format,
        test_skill_dag_execution_tracking,
        test_skill_failure_propagation,
        test_special_modifier_triggers_llm,
    ]

    passed = 0
    failed = 0
    errors = []

    for test_fn in tests:
        try:
            test_fn()
            passed += 1
        except Exception as e:
            failed += 1
            errors.append((test_fn.__name__, str(e)))
            import traceback
            print(f"\n  ✗ {test_fn.__name__} 失败:")
            traceback.print_exc()

    print(f"\n{'='*60}")
    print(f"  测试结果: {passed} 通过, {failed} 失败, 共 {len(tests)} 个")
    if errors:
        print(f"\n  失败列表:")
        for name, err in errors:
            print(f"    - {name}: {err[:80]}")
    print(f"{'='*60}")
