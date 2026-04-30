# tests/test_integration_visual.py
"""
Integration 模块可视化测试 (完整版)
====================================
测试 brain/integration 端到端集成模块的完整流程。

测试覆盖:
  Test 1. 完整数据变换链路 — NL → TaskDAG → SkillDAG → TaskDispatch → HTTP → Result
  Test 2. SkillDAG 内部 DAG 结构 — 依赖图 + 拓扑层级 + 参数绑定
  Test 3. 逐 TaskNode 顺序下发 — POST + Poll 每一步可视化
  Test 4. Ros2CommControllerPort 新接口 (dispatch_task_dag)
  Test 5. JSON 落盘 (dry-run)
  Test 6. 失败场景 — stop_on_failure + abort 传播
  Test 7. 语音输入 → 内容规划 → HTTP 下发 (完整 Pipeline, 需要 LLM)
  Test 8. HTTP 交互细节 — 完整 request/response body, headers, JSON payload
  Test 9. send() 单次下发 — 只 POST 不轮询
  Test 10. 边界场景 — 空 TaskDAG, 无 SkillDAG 跳过, 轮询超时, cancel(), output_dir
  Test 11. run_real.py 端到端入口 — _init_shared, dry-run, FakeServer 下发

运行:
  pytest tests/test_integration_visual.py -v -s -p no:launch_testing -p no:launch_pytest
"""
from __future__ import annotations

import json
import os
import time
import pytest
import requests as req_lib
from typing import List

from tests.utils import (
    FlowVisualizer, Colors, NodeStatus,
    StepPrinter, box, kv, ok, fail, warn, section,
    viz_pipeline_diagram, viz_task_dag, viz_skill_dag,
    viz_task_dispatch, viz_execution_results,
    viz_feedback_timeline, viz_server_dispatches, viz_poll_step,
    viz_http_request, viz_http_response,
)

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
from brain.interfaces.ros2_comm import (
    HttpDispatchClient, build_ros_dispatch, dispatch_from_task_dag,
)
from brain.interfaces.ros2_comm.http_client import ExecutionResult, SendResult
from brain.integration.fake_robot_server import FakeRobotServer
from brain.integration.ros2_comm_port import Ros2CommControllerPort
from brain.interfaces.controller_ports import ControllerPort


# ═══════════════════════════════════════════════════════════════════════════
# 测试数据工厂
# ═══════════════════════════════════════════════════════════════════════════

def _make_delivery_skill_dag() -> SkillDAG:
    """DELIVERY 任务的 SkillDAG — 7 步标准递送模板

    NAV → LOCALIZE → GRASP → NAV → TALK → LOCALIZE → RELEASE
    """
    dag = SkillDAG(task_id="T1", template_used="standard_delivery", confidence=0.9)
    steps = [
        ("S1", SkillType.NAV,       {"target": [1.2, 3.4]},          []),
        ("S2", SkillType.LOCALIZE,   {"entity": "cup"},               ["S1"]),
        ("S3", SkillType.GRASP,      {"object_policy": "default"},    ["S2"]),
        ("S4", SkillType.NAV,        {"target": [5.6, 7.8]},          ["S3"]),
        ("S5", SkillType.TALK,       {"template_id": "1"},            ["S4"]),
        ("S6", SkillType.LOCALIZE,   {"entity": "desk_area"},         ["S5"]),
        ("S7", SkillType.RELEASE,    {},                              ["S6"]),
    ]
    for sid, stype, params, deps in steps:
        dag.add_node(SkillNode(skill_id=sid, skill_type=stype, params=params, dependencies=deps))
    return dag


def _make_switch_skill_dag() -> SkillDAG:
    """SWITCH_CONTROL 任务的 SkillDAG — 1 步关灯"""
    dag = SkillDAG(task_id="T2", template_used="turn_off_light", confidence=0.95)
    dag.add_node(SkillNode(
        skill_id="S1", skill_type=SkillType.TURN_OFF_LIGHT,
        params={"switch_id": "office_light"},
    ))
    return dag


def _make_task_dag() -> TaskDAG:
    """完整 TaskDAG: T1(DELIVERY) → T2(SWITCH_CONTROL)

    模拟指令: "把杯子拿给张三，然后关灯"
    """
    t1 = TaskNode(
        task_id="T1", task_type=TaskType.DELIVERY,
        verb="拿给", objects={"item": "杯子", "recipient": "张三"},
        raw_text="把杯子拿给张三", confidence=0.9,
        skill_dag=_make_delivery_skill_dag(),
    )
    t2 = TaskNode(
        task_id="T2", task_type=TaskType.SWITCH_CONTROL,
        verb="关灯", objects={"switch": "办公室灯"},
        dependencies=["T1"], raw_text="关灯", confidence=0.95,
        skill_dag=_make_switch_skill_dag(),
    )
    dag = TaskDAG(raw_input="把杯子拿给张三，然后关灯")
    dag.add_node(t1)
    dag.add_node(t2)
    return dag


# ═══════════════════════════════════════════════════════════════════════════
# Fixtures
# ═══════════════════════════════════════════════════════════════════════════

@pytest.fixture
def fake_server():
    """启动 FakeRobotServer, 测试结束后关闭"""
    server = FakeRobotServer()
    server.start_background()
    yield server
    server.stop()


@pytest.fixture
def task_dag():
    return _make_task_dag()


# ═══════════════════════════════════════════════════════════════════════════
# Test 1: 完整数据变换链路 (端到端)
# ═══════════════════════════════════════════════════════════════════════════

class TestFullDataTransformChainVisual:
    """NL → TaskDAG → SkillDAG → TaskDispatch → HTTP → Result"""

    def test_end_to_end_data_transform(self, fake_server, task_dag):
        viz = FlowVisualizer("完整数据变换链路 — End-to-End")
        viz.print_header()
        sp = StepPrinter(total_steps=5)

        # ── 链路总览 ──
        viz_pipeline_diagram()

        # ── Step 1: 自然语言 → TaskDAG ──
        sp.step("自然语言 → TaskDAG", "LLM 解析自然语言指令, 生成任务有向无环图")
        viz_task_dag(task_dag)

        # ── Step 2: 每个 TaskNode 的 SkillDAG ──
        sp.step("TaskNode → SkillDAG", "模板匹配为每个任务生成技能执行图")
        for tid, tnode in task_dag.nodes.items():
            viz_skill_dag(tnode.skill_dag, f"{tid} ({tnode.task_type.value})")

        # ── Step 3: SkillDAG → TaskDispatch 序列化 ──
        sp.step("SkillDAG → TaskDispatch", "将 SkillDAG 序列化为可下发的 JSON 格式")
        for tid, tnode in task_dag.nodes.items():
            dispatch = build_ros_dispatch(tnode.skill_dag)
            viz_task_dispatch(dispatch.model_dump(), f"{tid} TaskDispatch")

        # ── Step 4: HTTP 下发 + 轮询 ──
        sp.step("HTTP 顺序下发 + 轮询", f"Server: {fake_server.url}")

        feedbacks = []
        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        client.on_feedback = lambda fb: feedbacks.append(fb)
        results = client.execute_task_dag(task_dag)
        client.close()

        viz_server_dispatches(fake_server.received_dispatches)
        viz_feedback_timeline(feedbacks)

        # ── Step 5: 最终结果 ──
        sp.step("最终执行结果")
        viz_execution_results(results)

        # ── Assertions ──
        section("断言验证")
        viz.print_assertion(len(results) == 2, "2 个执行结果")
        viz.print_assertion(all(r.send.success for r in results), "全部发送成功")
        viz.print_assertion(
            all(r.feedback.status == "completed" for r in results), "全部执行完成")
        viz.print_assertion(all(not r.aborted for r in results), "无中断")
        viz.print_assertion(len(fake_server.received_dispatches) == 2, "Server 收到 2 个 dispatch")
        viz.print_assertion(
            fake_server.received_dispatches[0]["task_id"] == "T1", "第 1 个是 T1 (顺序正确)")
        viz.print_assertion(
            fake_server.received_dispatches[1]["task_id"] == "T2", "第 2 个是 T2 (顺序正确)")
        viz.print_assertion(len(feedbacks) >= 4, f"至少 4 次 feedback 回调 (实际 {len(feedbacks)})")

        assert len(results) == 2
        assert all(r.feedback.status == "completed" for r in results)
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 2: SkillDAG 内部 DAG 结构
# ═══════════════════════════════════════════════════════════════════════════

class TestSkillDAGStructureVisual:
    """SkillDAG 内部 DAG 结构 — 依赖图 + 拓扑层级 + 验证"""

    def test_delivery_dag_structure(self):
        """DELIVERY 7 步 SkillDAG 的完整 DAG 结构"""
        viz = FlowVisualizer("SkillDAG 结构 — DELIVERY (7 步)")
        viz.print_header()

        dag = _make_delivery_skill_dag()
        viz_skill_dag(dag, "DELIVERY SkillDAG")

        # ASCII DAG (使用 SkillDAG 自带方法)
        section("ASCII DAG (to_ascii)")
        for line in dag.to_ascii().split("\n"):
            print(f"      {line}")

        # 结构验证
        valid, errors = dag.validate_structure()
        section("结构验证")
        viz.print_assertion(valid, "DAG 结构合法")
        viz.print_assertion(len(errors) == 0, f"无错误 (errors={errors})")

        # 拓扑排序验证
        levels = dag._topological_levels()
        section("拓扑层级验证")
        viz.print_assertion(len(levels) == 7, f"7 层 (线性链, 实际 {len(levels)} 层)")
        viz.print_assertion(levels[0] == ["S1"], "第 0 层: S1 (NAV)")
        viz.print_assertion(levels[-1] == ["S7"], "最后一层: S7 (RELEASE)")

        # 依赖链完整性
        section("依赖链验证")
        expected_chain = [
            ("S1", []), ("S2", ["S1"]), ("S3", ["S2"]), ("S4", ["S3"]),
            ("S5", ["S4"]), ("S6", ["S5"]), ("S7", ["S6"]),
        ]
        for sid, expected_deps in expected_chain:
            viz.print_assertion(
                dag.nodes[sid].dependencies == expected_deps,
                f"{sid}.dependencies == {expected_deps}")
        viz.print_assertion(len(dag.edges) == 6, f"6 条边 (实际 {len(dag.edges)})")

        assert valid and len(dag.edges) == 6
        viz.print_summary(passed=True)

    def test_switch_dag_structure(self):
        """SWITCH_CONTROL 1 步 SkillDAG"""
        viz = FlowVisualizer("SkillDAG 结构 — SWITCH_CONTROL (1 步)")
        viz.print_header()

        dag = _make_switch_skill_dag()
        viz_skill_dag(dag, "SWITCH_CONTROL SkillDAG")

        valid, errors = dag.validate_structure()
        section("结构验证")
        viz.print_assertion(valid, "DAG 结构合法")
        viz.print_assertion(len(dag.nodes) == 1, "1 个节点")
        viz.print_assertion(len(dag.edges) == 0, "0 条边 (无依赖)")
        viz.print_assertion(
            dag.nodes["S1"].skill_type == SkillType.TURN_OFF_LIGHT,
            "skill_type == TURN_OFF_LIGHT")

        assert valid
        viz.print_summary(passed=True)

    def test_task_dag_with_skill_dags(self, task_dag):
        """TaskDAG 整体结构: TaskNode 依赖 + 内嵌 SkillDAG"""
        viz = FlowVisualizer("TaskDAG 整体结构 — TaskNode + SkillDAG")
        viz.print_header()

        # TaskDAG 概览
        section("TaskDAG 概览")
        viz_task_dag(task_dag)

        # TaskNode → SkillDAG 映射
        section("TaskNode → SkillDAG 映射")
        for tid, tnode in task_dag.nodes.items():
            sdag = tnode.skill_dag
            skill_types = [n.skill_type.value for n in sdag.nodes.values()]
            kv(tid, f"{tnode.task_type.value}")
            kv("  SkillDAG",
               f"{len(sdag.nodes)} nodes, {len(sdag.edges)} edges, "
               f"template={sdag.template_used}")
            kv("  skills", " → ".join(skill_types))

        section("断言验证")
        viz.print_assertion(len(task_dag.nodes) == 2, "2 个 TaskNode")
        viz.print_assertion(task_dag.nodes["T2"].dependencies == ["T1"], "T2 依赖 T1")
        viz.print_assertion(len(task_dag.nodes["T1"].skill_dag.nodes) == 7, "T1 SkillDAG 有 7 个节点")
        viz.print_assertion(len(task_dag.nodes["T2"].skill_dag.nodes) == 1, "T2 SkillDAG 有 1 个节点")

        assert len(task_dag.nodes) == 2
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 3: 逐 TaskNode 顺序下发 (POST + Poll 每步可视化)
# ═══════════════════════════════════════════════════════════════════════════

class TestPerTaskNodeDispatchVisual:
    """逐 TaskNode 下发, 展示每次 POST 和 Poll 的详细过程"""

    def test_sequential_dispatch_with_poll_trace(self, fake_server, task_dag):
        """T1: build→POST→poll×3  →  T2: build→POST→poll×3"""
        viz = FlowVisualizer("逐 TaskNode 顺序下发 — POST + Poll 详细过程")
        viz.print_header()

        url = fake_server.url
        kv("Server", url)
        kv("TaskDAG", f"{len(task_dag.nodes)} tasks")

        for tid, tnode in task_dag.nodes.items():
            sp = StepPrinter()

            # Step A: build_ros_dispatch
            sp.step(f"下发 {tid} ({tnode.task_type.value})", "build → POST → poll")

            section("A. build_ros_dispatch()")
            dispatch = build_ros_dispatch(tnode.skill_dag)
            d = dispatch.model_dump()
            kv("ID", d["ID"], 6)
            kv("skills", f"{len(d['skills'])} step(s)", 6)

            # Step B: POST /api/dispatch
            section("B. POST /api/dispatch")
            payload = json.dumps(d, ensure_ascii=False)
            kv("payload size", f"{len(payload)} bytes", 6)
            resp = req_lib.post(f"{url}/api/dispatch", json=d)
            resp_body = resp.json()
            ok(f"HTTP {resp.status_code}  accepted={resp_body.get('accepted')}", 6)
            assert resp.status_code == 200 and resp_body["accepted"] is True

            # Step C: Poll GET /api/status/{task_id}
            section(f"C. Poll GET /api/status/{tid}")
            poll_count = 0
            while True:
                poll_count += 1
                r = req_lib.get(f"{url}/api/status/{tid}")
                fb = r.json()
                status = fb["status"]
                progress = fb.get("progress", 0)
                step = fb.get("current_step", "")
                viz_poll_step(poll_count, tid, status, progress, step, indent=6)
                if status in ("completed", "failed"):
                    break

            viz.print_assertion(status == "completed", f"{tid} 执行完成")
            viz.print_assertion(poll_count == 3, f"{tid} 轮询 3 次完成 (实际 {poll_count})")

        # 总结
        section("总结")
        kv("Server 共收到", f"{len(fake_server.received_dispatches)} 个 dispatch")
        kv("下发顺序", " → ".join(d["task_id"] for d in fake_server.received_dispatches))
        viz.print_assertion(
            [d["task_id"] for d in fake_server.received_dispatches] == ["T1", "T2"],
            "下发顺序: T1 → T2")
        viz.print_summary(passed=True)

    def test_build_ros_dispatch_serialization(self, task_dag):
        """SkillDAG → RosTaskDispatch 序列化详细对比"""
        viz = FlowVisualizer("RosTaskDispatch 序列化 — 输入/输出对比")
        viz.print_header()

        for tid, tnode in task_dag.nodes.items():
            sp = StepPrinter()
            sp.step(f"{tid} ({tnode.task_type.value})", "SkillDAG → RosTaskDispatch 对比")

            # 输入: SkillDAG
            section("输入 SkillDAG")
            sdag = tnode.skill_dag
            for sid, snode in sdag.nodes.items():
                kv(f"[{sid}] {snode.skill_type.value}",
                   f"params={dict(snode.params)}  deps={snode.dependencies}", 6)

            # 输出: RosTaskDispatch
            dispatch = build_ros_dispatch(sdag)
            section("输出 RosTaskDispatch")
            kv("ID", dispatch.ID)
            for i, s in enumerate(dispatch.skills, 1):
                kv(f"[{i}]", f"skill_id={s.skill_id}  params={s.params}")

            # 对比验证
            section("对比验证")
            viz.print_assertion(
                len(dispatch.skills) == len(sdag.nodes),
                f"skills 数量一致: {len(dispatch.skills)}")

        assert len(dispatch.skills) > 0
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 4: Ros2CommControllerPort (新接口)
# ═══════════════════════════════════════════════════════════════════════════

class TestRos2CommControllerPortVisual:
    """ControllerPort 新接口 dispatch_task_dag()"""

    def test_dispatch_via_port(self, fake_server, task_dag):
        """通过 Ros2CommControllerPort.dispatch_task_dag() 下发, 验证无状态设计"""
        viz = FlowVisualizer("Ros2CommControllerPort — dispatch_task_dag()")
        viz.print_header()

        # 接口设计对比
        section("接口设计对比")
        box("旧接口 (已移除)", [
            "port.set_task_dag(dag)           # 隐式状态注入",
            "port.send_action_sequence(seq)   # 忽略 seq, 用内部 dag",
        ], Colors.RED)
        box("新接口", [
            "port.dispatch_task_dag(dag)      # 无状态, 直接传参",
        ], Colors.GREEN)

        # 执行
        section("执行 dispatch_task_dag()")
        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        port = Ros2CommControllerPort(client)
        viz.print_assertion(isinstance(port, ControllerPort), "是 ControllerPort 子类")

        results = port.dispatch_task_dag(task_dag)
        viz_execution_results(results)

        section("断言验证")
        viz.print_assertion(len(results) == 2, "返回 2 个结果")
        viz.print_assertion(len(port.last_results) == 2, "last_results 可访问")
        viz.print_assertion(
            len(fake_server.received_dispatches) == 2, "Server 收到 2 个 dispatch")

        # 验证旧接口已不可用
        try:
            port.send_action_sequence(None)
            old_removed = False
        except (NotImplementedError, TypeError, AttributeError):
            old_removed = True
        viz.print_assertion(old_removed, "send_action_sequence() → NotImplementedError")

        port.close()
        assert len(results) == 2
        viz.print_summary(passed=True)

    def test_port_interface_contract(self):
        """验证 ControllerPort 接口契约: 两种 dispatch 模式"""
        viz = FlowVisualizer("ControllerPort — 接口契约验证")
        viz.print_header()

        section("接口契约")
        box("ControllerPort (ABC)", [
            "├─ send_action_sequence()  → ROS2Sim 模式 (ActionSequence)",
            "├─ dispatch_task_dag()     → HTTP 模式 (TaskDAG)",
            "└─ cancel()                → 取消任务 (abstract)",
        ])

        section("Ros2CommControllerPort 实现验证")
        client = HttpDispatchClient(base_url="http://localhost:0")
        port = Ros2CommControllerPort(client)

        supports_dispatch = hasattr(port, "dispatch_task_dag")
        viz.print_assertion(supports_dispatch, "支持 dispatch_task_dag()")

        try:
            port.send_action_sequence(None)
            raises_not_impl = False
        except (NotImplementedError, TypeError):
            raises_not_impl = True
        viz.print_assertion(raises_not_impl, "send_action_sequence() → NotImplementedError")
        viz.print_assertion(hasattr(port, "cancel"), "实现了 cancel()")
        viz.print_assertion(hasattr(port, "close"), "提供 close() 方法")

        assert supports_dispatch and raises_not_impl
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 5: JSON 落盘 (dry-run)
# ═══════════════════════════════════════════════════════════════════════════

class TestDryRunVisual:
    """JSON 落盘 (dry-run 模式)"""

    def test_json_output(self, task_dag, tmp_path):
        """验证 dispatch_from_task_dag 生成正确的 JSON 文件"""
        viz = FlowVisualizer("Dry-Run — JSON 落盘")
        viz.print_header()

        output_dir = str(tmp_path / "output")

        section("落盘 TaskDAG → JSON")
        kv("output_dir", output_dir)
        filepaths = dispatch_from_task_dag(task_dag, output_dir)

        kv("生成文件", f"{len(filepaths)} 个")
        for fp in filepaths:
            ok(fp)

        # 读取并展示 JSON 内容
        section("JSON 内容")
        for fp in filepaths:
            with open(fp) as f:
                data = json.load(f)
            viz_task_dispatch(data, fp.split("/")[-1])

        section("断言验证")
        viz.print_assertion(len(filepaths) == 2, "生成 2 个 JSON 文件")
        for fp in filepaths:
            with open(fp) as f:
                data = json.load(f)
            fname = fp.split("/")[-1]
            viz.print_assertion("task_id" in data, f"{fname} 包含 task_id")
            viz.print_assertion("skills" in data, f"{fname} 包含 skills")
            viz.print_assertion("execution_order" in data, f"{fname} 包含 execution_order")
            viz.print_assertion("dependencies" in data, f"{fname} 包含 dependencies")

        assert len(filepaths) == 2
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 6: 失败场景 — stop_on_failure + abort 传播
# ═══════════════════════════════════════════════════════════════════════════

class TestFailureScenarioVisual:
    """失败场景下的 abort 传播"""

    def test_stop_on_failure_aborts_subsequent(self, task_dag):
        """T1 下发失败 → T2 被 abort (stop_on_failure=True)"""
        viz = FlowVisualizer("失败场景 — stop_on_failure abort 传播")
        viz.print_header()

        section("场景描述")
        box("stop_on_failure=True", [
            "T1 (DELIVERY)  → 连接失败 (模拟不可达端口)",
            "T2 (SWITCH)    → 应被 abort (前序失败传播)",
        ], Colors.RED)

        client = HttpDispatchClient(
            base_url="http://127.0.0.1:1",
            poll_interval=0.05, poll_timeout=1.0, timeout=0.5,
        )

        section("执行 execute_task_dag(stop_on_failure=True)")
        results = client.execute_task_dag(task_dag, stop_on_failure=True)
        client.close()

        # 可视化每个结果
        for r in results:
            if r.aborted:
                fail(f"[{r.task_id}] ABORTED  error=\"{r.send.error}\"")
            elif not r.send.success:
                fail(f"[{r.task_id}] SEND FAILED  error=\"{r.send.error}\"")
            else:
                status = r.feedback.status if r.feedback else "N/A"
                ok(f"[{r.task_id}] {status}")

        section("断言验证")
        viz.print_assertion(len(results) == 2, "2 个结果 (T1 + T2)")
        viz.print_assertion(results[0].send.success is False, "T1 发送失败")
        viz.print_assertion(results[0].aborted is False, "T1 不是 aborted (是发送失败)")
        viz.print_assertion(results[1].aborted is True, "T2 被 abort")
        viz.print_assertion(
            "前序任务失败" in (results[1].send.error or ""),
            "T2 abort 原因包含 '前序任务失败'")

        assert len(results) == 2 and results[1].aborted is True
        viz.print_summary(passed=True)

    def test_continue_on_failure(self, task_dag):
        """T1 下发失败 → T2 仍然尝试 (stop_on_failure=False)"""
        viz = FlowVisualizer("失败场景 — stop_on_failure=False 继续执行")
        viz.print_header()

        section("场景描述")
        box("stop_on_failure=False", [
            "T1 (DELIVERY)  → 连接失败 (模拟不可达端口)",
            "T2 (SWITCH)    → 仍然尝试下发 (不因 T1 失败而 abort)",
        ], Colors.YELLOW)

        client = HttpDispatchClient(
            base_url="http://127.0.0.1:1",
            poll_interval=0.05, poll_timeout=1.0, timeout=0.5,
        )

        section("执行 execute_task_dag(stop_on_failure=False)")
        results = client.execute_task_dag(task_dag, stop_on_failure=False)
        client.close()

        for r in results:
            if r.aborted:
                fail(f"[{r.task_id}] ABORTED")
            elif not r.send.success:
                warn(f"[{r.task_id}] SEND FAILED  error=\"{r.send.error}\"")
            else:
                ok(f"[{r.task_id}] sent")

        section("断言验证")
        viz.print_assertion(len(results) == 2, "2 个结果")
        viz.print_assertion(results[0].send.success is False, "T1 发送失败")
        viz.print_assertion(results[1].aborted is False, "T2 未被 abort")
        viz.print_assertion(results[1].send.success is False, "T2 也发送失败 (同一个不可达地址)")

        assert len(results) == 2 and not results[1].aborted
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 7: 语音输入 → 内容规划 → HTTP 下发 (完整 Pipeline)
# ═══════════════════════════════════════════════════════════════════════════

# 加载 .env
from brain.config.env import load_dotenv
load_dotenv()

_HAS_LLM_KEY = bool(os.getenv("DASHSCOPE_API_KEY") or os.getenv("QWEN_API_KEY"))


@pytest.mark.skipif(not _HAS_LLM_KEY, reason="DASHSCOPE_API_KEY 未设置")
class TestVoiceInputPlanningVisual:
    """模拟语音输入 → L0 解析 → L1 构建 → HTTP 下发"""

    def test_voice_to_dispatch_full_pipeline(self, fake_server):
        """
        完整 Pipeline:
          语音输入 → Instruction
            → L0 TaskDAGParser (LLM 解析)
            → L1 SkillDAGBuilder (模板匹配)
            → L1 SkillParamBinder (参数绑定)
            → HTTP 下发 (FakeRobotServer)
            → 执行结果
        """
        from brain.schemas.instruction import Instruction, InstructionType
        from brain.nodes.l0.task_dag_parser import TaskDAGParserNode
        from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
        from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
        from brain.llm.qwen_client import QwenChatClient
        from brain.knowledge import get_knowledge_query_service

        viz = FlowVisualizer("语音输入 → 内容规划 → HTTP 下发 (Full Pipeline)")
        viz.print_header()
        sp = StepPrinter(total_steps=7)

        voice_text = "把杯子拿给张三，然后关灯"

        # ── Step 1: 模拟语音输入 ──
        sp.step("模拟语音输入", "构建 Instruction 对象")
        instruction = Instruction(
            type=InstructionType.VOICE,
            content=voice_text,
            timestamp=time.time(),
            session_id=f"voice_test_{int(time.time())}",
            source="test_voice_simulator",
            confidence=0.95,
        )
        box("Instruction", [
            f"type:       {instruction.type.value}",
            f"content:    \"{instruction.content}\"",
            f"source:     {instruction.source}",
            f"confidence: {instruction.confidence}",
            f"session_id: {instruction.session_id}",
        ], Colors.CYAN)

        # ── Step 2: 初始化 LLM + shared store ──
        sp.step("初始化 LLM + Shared Store", "QwenChatClient.from_env()")
        llm = QwenChatClient.from_env()
        ok(f"QwenChatClient 初始化成功  model={llm._cfg.model}")

        shared = {
            "current_instruction": instruction,
            "ports": {"llm": llm},
            "Session_Context": {"current_entities": {}},
        }
        ok("Shared store 初始化完成")

        # ── Step 3: L0 TaskDAGParser (LLM 解析) ──
        sp.step("L0 TaskDAGParser — LLM 解析",
                "调用 LLM 将自然语言解析为 TaskDAG")

        parser = TaskDAGParserNode()
        warn("调用 LLM 解析指令中...")
        t0 = time.time()
        prep_res = parser.prep(shared)
        task_dag_result = parser.exec(prep_res)
        parser.post(shared, prep_res, task_dag_result)
        elapsed = time.time() - t0
        ok(f"LLM 解析完成 ({elapsed:.2f}s)")

        assert task_dag_result is not None, "TaskDAGParser 返回 None"

        section("TaskDAG 解析结果")
        kv("raw_input", f'"{task_dag_result.raw_input}"')
        kv("confidence", task_dag_result.parse_confidence)
        kv("nodes", f"{len(task_dag_result.nodes)} 个")
        for tid, tnode in task_dag_result.nodes.items():
            deps = f" ← [{', '.join(tnode.dependencies)}]" if tnode.dependencies else ""
            kv(f"  [{tid}]",
               f"{tnode.task_type.value}  verb=\"{tnode.verb}\"  "
               f"objects={tnode.objects}{deps}")

        is_valid, errors = task_dag_result.validate_structure()
        viz.print_assertion(is_valid, f"DAG 结构合法 (errors={errors})")
        viz.print_assertion(
            len(task_dag_result.nodes) >= 1,
            f"至少 1 个 TaskNode (实际 {len(task_dag_result.nodes)})")

        # ── Step 4: L1 SkillDAGBuilder (模板匹配) ──
        sp.step("L1 SkillDAGBuilder — 模板匹配",
                "为每个 TaskNode 匹配 Skill 模板, 生成 SkillDAG")

        builder = SkillDAGBuilderNode()
        build_prep = builder.prep(shared)
        build_result = builder.exec(build_prep)
        builder.post(shared, build_prep, build_result)

        section("SkillDAG 构建结果")
        for item in build_result.get("task_skill_dags", []):
            tid = item["task_id"]
            sdag = item["skill_dag"]
            if sdag:
                kv(f"[{tid}]",
                   f"template={item['template_used']}  "
                   f"confidence={item['confidence']:.2f}  "
                   f"llm_adjusted={item['llm_adjusted']}  "
                   f"nodes={len(sdag.nodes)}")
                viz_skill_dag(sdag, f"{tid} SkillDAG", indent=6)
            else:
                fail(f"[{tid}] 无匹配模板")

        # ── Step 5: L1 SkillParamBinder (参数绑定) ──
        sp.step("L1 SkillParamBinder — 参数绑定",
                "将占位符参数替换为实际值 (知识库查询)")

        binder = SkillParamBinderNode()
        bind_prep = binder.prep(shared)
        bind_result = binder.exec(bind_prep)
        binder.post(shared, bind_prep, bind_result)

        section("参数绑定结果")
        for item in bind_result.get("binding_results", []):
            tid = item["task_id"]
            kv(f"[{tid}]",
               f"bound={item['bound_count']}  kb_bound={item['kb_bound_count']}")
            for k, v in item["param_map"].items():
                kv(f"    {k}", v, indent=6)

        # 展示绑定后的 SkillDAG
        section("绑定后的 SkillDAG")
        task_dag_final = shared["task_dag"]
        has_skill_dag = False
        for tid, tnode in task_dag_final.nodes.items():
            if tnode.skill_dag:
                has_skill_dag = True
                viz_skill_dag(tnode.skill_dag, f"{tid} (绑定后)")

        # ── Step 6: HTTP 下发 ──
        sp.step("HTTP 下发 → FakeRobotServer",
                f"Server: {fake_server.url}")

        if not has_skill_dag:
            warn("跳过 HTTP 下发: 无 SkillDAG")
            viz.print_summary(passed=True)
            return

        feedbacks = []
        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        client.on_feedback = lambda fb: feedbacks.append(fb)
        results = client.execute_task_dag(task_dag_final)
        client.close()

        viz_feedback_timeline(feedbacks)

        # ── Step 7: 最终结果 ──
        sp.step("最终执行结果")
        viz_execution_results(results)

        # ── Assertions ──
        section("断言验证")
        viz.print_assertion(
            len(results) >= 1, f"至少 1 个执行结果 (实际 {len(results)})")
        completed = [r for r in results if r.feedback and r.feedback.status == "completed"]
        viz.print_assertion(
            len(completed) == len(results),
            f"全部执行完成 ({len(completed)}/{len(results)})")

        assert len(results) >= 1
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 8: HTTP 交互细节 (完整 request/response)
# ═══════════════════════════════════════════════════════════════════════════

class TestHttpInteractionDetailVisual:
    """HTTP 交互细节: 完整的 request/response body, headers, JSON payload"""

    def test_dispatch_http_detail(self, fake_server, task_dag):
        """展示每次 HTTP 交互的完整 request + response"""
        viz = FlowVisualizer("HTTP 交互细节 — 完整 Request/Response")
        viz.print_header()
        sp = StepPrinter(total_steps=2)

        url = fake_server.url

        for tid, tnode in task_dag.nodes.items():
            sp.step(f"{tid} ({tnode.task_type.value}) HTTP 交互")

            dispatch = build_ros_dispatch(tnode.skill_dag)
            payload = dispatch.model_dump()

            # ── POST 请求详情 ──
            section(f"POST {url}/api/dispatch")
            viz_http_request(
                "POST", f"{url}/api/dispatch",
                headers={"Content-Type": "application/json"},
                body=payload,
            )

            resp = req_lib.post(f"{url}/api/dispatch", json=payload)
            resp_body = resp.json()
            viz_http_response(resp.status_code, resp_body)

            # 验证请求字段完整性
            section("请求字段验证")
            viz.print_assertion("ID" in payload, f"ID: {payload['ID']}")
            viz.print_assertion("skills" in payload, f"skills: {len(payload['skills'])} 个")
            viz.print_assertion("execution_order" in payload,
                                f"execution_order: {payload['execution_order']}")
            viz.print_assertion("dependencies" in payload,
                                f"dependencies: {payload['dependencies']}")
            viz.print_assertion("template_used" in payload,
                                f"template_used: {payload['template_used']}")
            viz.print_assertion("confidence" in payload,
                                f"confidence: {payload['confidence']}")

            # 验证响应
            section("响应验证")
            viz.print_assertion(resp.status_code == 200, f"HTTP 200")
            viz.print_assertion(resp_body.get("accepted") is True, "accepted=True")
            viz.print_assertion(resp_body.get("task_id") == tid, f"task_id={tid}")

            assert resp.status_code == 200

            # ── Poll 请求详情 ──
            section(f"GET {url}/api/status/{tid}")
            poll_url = f"{url}/api/status/{tid}"
            poll_count = 0
            while True:
                poll_count += 1
                viz_http_request("GET", poll_url)
                r = req_lib.get(poll_url)
                fb = r.json()
                viz_http_response(r.status_code, fb)

                # 验证 feedback 字段
                viz.print_assertion("task_id" in fb, f"task_id: {fb['task_id']}")
                viz.print_assertion("status" in fb, f"status: {fb['status']}")
                viz.print_assertion("progress" in fb, f"progress: {fb['progress']}")

                if fb["status"] in ("completed", "failed"):
                    break

            viz.print_assertion(fb["status"] == "completed", f"{tid} completed")
            viz.print_assertion(fb["progress"] == 1.0, f"progress=1.0")

        assert len(fake_server.received_dispatches) == 2
        viz.print_summary(passed=True)

    def test_dispatch_payload_json_structure(self, task_dag):
        """验证 RosTaskDispatch JSON payload 的完整结构"""
        viz = FlowVisualizer("RosTaskDispatch JSON 结构验证")
        viz.print_header()

        for tid, tnode in task_dag.nodes.items():
            sp = StepPrinter()
            sp.step(f"{tid} JSON 结构")

            dispatch = build_ros_dispatch(tnode.skill_dag)
            payload = dispatch.model_dump()
            json_str = json.dumps(payload, ensure_ascii=False, indent=2)

            section("完整 JSON")
            for line in json_str.split("\n"):
                print(f"      {line}")

            # 验证 RosSkillItem 结构
            section("RosSkillItem 字段验证")
            for i, s in enumerate(payload["skills"], 1):
                viz.print_assertion("skill_id" in s, f"[{i}] has skill_id={s['skill_id']}")
                viz.print_assertion("params" in s, f"[{i}] params={s['params']}")

            # JSON 大小
            json_bytes = len(json_str.encode("utf-8"))
            kv("JSON 大小", f"{json_bytes} bytes")
            kv("skills 数量", len(payload["skills"]))

        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 9: send() 单次下发 (只发送不等待)
# ═══════════════════════════════════════════════════════════════════════════

class TestSendOnlyVisual:
    """send() 单次下发: 只 POST 不轮询"""

    def test_send_without_poll(self, fake_server, task_dag):
        """使用 send() 只发送不等待, 验证 SendResult"""
        viz = FlowVisualizer("send() 单次下发 — 只发送不轮询")
        viz.print_header()

        section("接口说明")
        box("send() vs execute_task_dag()", [
            "send(dispatch)          → 只 POST, 返回 SendResult",
            "execute_task_dag(dag)   → POST + Poll, 返回 List[ExecutionResult]",
        ])

        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )

        for tid, tnode in task_dag.nodes.items():
            sp = StepPrinter()
            sp.step(f"send() {tid} ({tnode.task_type.value})")

            dispatch = build_ros_dispatch(tnode.skill_dag)

            section("调用 client.send(dispatch)")
            result = client.send(tid, dispatch)

            # 可视化 SendResult
            section("SendResult")
            kv("task_id", result.task_id)
            kv("success", result.success)
            kv("status_code", result.status_code)
            kv("response", result.response)
            kv("error", result.error)

            viz.print_assertion(result.success is True, f"{tid} 发送成功")
            viz.print_assertion(result.status_code == 200, f"HTTP 200")
            viz.print_assertion(result.error is None, "无错误")
            viz.print_assertion(
                result.response.get("accepted") is True, "accepted=True")

        # 验证 server 收到了但没有被 poll
        section("Server 状态验证")
        kv("received_dispatches", len(fake_server.received_dispatches))
        viz.print_assertion(
            len(fake_server.received_dispatches) == 2, "Server 收到 2 个 dispatch")
        # poll_counters 应该为 0 (没有轮询)
        for tid in ["T1", "T2"]:
            count = fake_server.poll_counters.get(tid, 0)
            viz.print_assertion(count == 0, f"{tid} poll_count=0 (未轮询)")

        client.close()
        viz.print_summary(passed=True)

    def test_send_connection_failure(self):
        """send() 连接失败时的 SendResult"""
        viz = FlowVisualizer("send() 连接失败 — SendResult 错误信息")
        viz.print_header()

        client = HttpDispatchClient(
            base_url="http://127.0.0.1:1", timeout=0.5,
        )

        dag = _make_delivery_skill_dag()
        t1 = TaskNode(
            task_id="T1", task_type=TaskType.DELIVERY,
            verb="拿给", objects={"item": "杯子"}, raw_text="拿杯子",
            confidence=0.9, skill_dag=dag,
        )
        dispatch = build_ros_dispatch(dag)

        section("调用 client.send(dispatch) → 不可达地址")
        result = client.send("T1", dispatch)

        section("SendResult (失败)")
        kv("task_id", result.task_id)
        kv("success", result.success)
        kv("status_code", result.status_code)
        kv("error", result.error)

        viz.print_assertion(result.success is False, "发送失败")
        viz.print_assertion(result.status_code == 0, "status_code=0 (未连接)")
        viz.print_assertion(result.error is not None, f"error: {result.error[:60]}...")
        viz.print_assertion("连接失败" in result.error, "错误信息包含 '连接失败'")

        client.close()
        assert not result.success
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 10: 边界场景 (空 TaskDAG, 轮询超时, cancel, skip_no_skill_dag)
# ═══════════════════════════════════════════════════════════════════════════

class TestEdgeCasesVisual:
    """边界场景: 空 DAG, 超时, cancel, 无 SkillDAG 跳过"""

    def test_empty_task_dag(self, fake_server):
        """空 TaskDAG (0 个 TaskNode) 应返回空结果"""
        viz = FlowVisualizer("边界场景 — 空 TaskDAG")
        viz.print_header()

        section("场景: 空 TaskDAG (0 个 TaskNode)")
        empty_dag = TaskDAG(raw_input="")
        kv("nodes", len(empty_dag.nodes))

        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        results = client.execute_task_dag(empty_dag)
        client.close()

        section("执行结果")
        kv("results", len(results))
        viz.print_assertion(len(results) == 0, "空 TaskDAG → 0 个结果")
        viz.print_assertion(
            len(fake_server.received_dispatches) == 0, "Server 未收到任何 dispatch")

        assert len(results) == 0
        viz.print_summary(passed=True)

    def test_task_node_without_skill_dag(self, fake_server):
        """TaskNode 没有 SkillDAG 时应被跳过"""
        viz = FlowVisualizer("边界场景 — TaskNode 无 SkillDAG")
        viz.print_header()

        section("场景: T1 有 SkillDAG, T2 无 SkillDAG")
        t1 = TaskNode(
            task_id="T1", task_type=TaskType.DELIVERY,
            verb="拿给", objects={"item": "杯子"}, raw_text="拿杯子",
            confidence=0.9, skill_dag=_make_delivery_skill_dag(),
        )
        t2 = TaskNode(
            task_id="T2", task_type=TaskType.SWITCH_CONTROL,
            verb="关灯", objects={}, raw_text="关灯",
            confidence=0.9, skill_dag=None,  # 无 SkillDAG
        )
        dag = TaskDAG(raw_input="拿杯子，关灯")
        dag.add_node(t1)
        dag.add_node(t2)

        kv("T1.skill_dag", "有 (7 nodes)")
        kv("T2.skill_dag", "None (应被跳过)")

        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        results = client.execute_task_dag(dag)
        client.close()

        viz_execution_results(results)

        section("断言验证")
        viz.print_assertion(len(results) == 1, "只有 1 个结果 (T2 被跳过)")
        viz.print_assertion(results[0].task_id == "T1", "结果是 T1")
        viz.print_assertion(results[0].send.success is True, "T1 发送成功")
        viz.print_assertion(
            len(fake_server.received_dispatches) == 1, "Server 只收到 1 个 dispatch")

        assert len(results) == 1
        viz.print_summary(passed=True)

    def test_poll_timeout(self):
        """轮询超时场景: poll_timeout 极短导致超时"""
        viz = FlowVisualizer("边界场景 — 轮询超时")
        viz.print_header()

        section("场景: poll_timeout=0.01s (极短, 必然超时)")

        # 使用 FakeRobotServer (需要 3 次 poll 才完成)
        server = FakeRobotServer()
        server.start_background()

        client = HttpDispatchClient(
            base_url=server.url,
            poll_interval=0.01,
            poll_timeout=0.01,  # 极短超时
        )

        dag = _make_task_dag()
        # 只取 T1
        single_dag = TaskDAG(raw_input="拿杯子")
        single_dag.add_node(dag.nodes["T1"])

        results = client.execute_task_dag(single_dag)
        client.close()
        server.stop()

        section("执行结果")
        for r in results:
            status = r.feedback.status if r.feedback else "N/A"
            kv(f"[{r.task_id}]", f"send={r.send.success}  status={status}")
            if r.feedback and r.feedback.error:
                kv("  error", r.feedback.error)

        section("断言验证")
        viz.print_assertion(len(results) == 1, "1 个结果")
        viz.print_assertion(results[0].send.success is True, "POST 发送成功")
        # 超时后 feedback.status 应为 "failed"
        fb = results[0].feedback
        viz.print_assertion(fb is not None, "有 feedback")
        viz.print_assertion(fb.status == "failed", f"status=failed (超时)")
        viz.print_assertion("超时" in (fb.error or ""), f"error 包含 '超时'")

        assert fb.status == "failed"
        viz.print_summary(passed=True)

    def test_cancel_method(self, fake_server):
        """cancel() 方法调用 (HTTP 模式下仅 log warning)"""
        viz = FlowVisualizer("边界场景 — cancel() 方法")
        viz.print_header()

        section("场景: 调用 cancel() (HTTP 模式不支持, 仅 log)")
        client = HttpDispatchClient(
            base_url=fake_server.url, poll_interval=0.05, poll_timeout=10.0,
        )
        port = Ros2CommControllerPort(client)

        # cancel 不应抛异常
        section("调用 port.cancel('T1')")
        try:
            port.cancel("T1")
            cancel_ok = True
        except Exception as e:
            cancel_ok = False
            fail(f"cancel() 抛异常: {e}")

        viz.print_assertion(cancel_ok, "cancel() 不抛异常 (仅 log warning)")

        # 验证 port 仍可正常使用
        section("cancel 后仍可正常 dispatch")
        dag = _make_task_dag()
        results = port.dispatch_task_dag(dag)
        viz_execution_results(results)

        viz.print_assertion(len(results) == 2, "dispatch 正常返回 2 个结果")
        viz.print_assertion(
            all(r.send.success for r in results), "全部发送成功")

        port.close()
        assert cancel_ok
        viz.print_summary(passed=True)

    def test_output_dir_auto_dump(self, fake_server, task_dag, tmp_path):
        """HttpDispatchClient 的 output_dir 参数: 下发同时自动落盘"""
        viz = FlowVisualizer("边界场景 — output_dir 自动落盘")
        viz.print_header()

        output_dir = str(tmp_path / "auto_dump")
        section("场景: 设置 output_dir, 下发时自动落盘 JSON")
        kv("output_dir", output_dir)

        client = HttpDispatchClient(
            base_url=fake_server.url,
            poll_interval=0.05, poll_timeout=10.0,
            output_dir=output_dir,
        )
        results = client.execute_task_dag(task_dag)
        client.close()

        viz_execution_results(results)

        # 检查落盘文件
        section("落盘文件验证")
        import glob
        json_files = sorted(glob.glob(f"{output_dir}/*.json"))
        kv("JSON 文件数", len(json_files))
        for fp in json_files:
            with open(fp) as f:
                data = json.load(f)
            ok(f"{fp.split('/')[-1]}  task_id={data.get('task_id')}")

        viz.print_assertion(len(json_files) == 2, "生成 2 个 JSON 文件")
        viz.print_assertion(
            all(r.send.success for r in results), "全部发送成功")

        assert len(json_files) == 2
        viz.print_summary(passed=True)


# ═══════════════════════════════════════════════════════════════════════════
# Test 11: run_real.py 端到端入口测试
# ═══════════════════════════════════════════════════════════════════════════

class TestRunRealEntryVisual:
    """run_real.py 端到端入口: _init_shared + run_real (dry-run + HTTP)

    注意: run_real 依赖 main_flow (PocketFlow 完整链路),
    如果 main_flow 的依赖模块不存在则自动 skip。
    """

    @pytest.fixture(autouse=True)
    def _check_main_flow(self):
        """检查 main_flow 是否可导入, 不可导入则 skip"""
        pytest.importorskip("brain.flows.main_flow",
                            reason="main_flow 依赖模块不完整, skip run_real 测试")

    def test_init_shared(self):
        """验证 _init_shared() 构建的 shared store 结构"""
        viz = FlowVisualizer("run_real._init_shared() — Shared Store 结构")
        viz.print_header()

        from brain.integration.run_real import _init_shared

        section("调用 _init_shared('把杯子拿给张三')")
        shared = _init_shared("把杯子拿给张三")

        section("Shared Store 结构")
        kv("type", type(shared).__name__)

        # ports
        ports = shared.get("ports", {})
        section("ports")
        for port_name, port_val in ports.items():
            port_type = type(port_val).__name__ if port_val else "None"
            kv(f"  {port_name}", port_type)

        viz.print_assertion("ports" in shared, "包含 ports")
        viz.print_assertion("llm" in ports, "ports 包含 llm")
        viz.print_assertion("safety_rag" in ports, "ports 包含 safety_rag")
        viz.print_assertion("sop_rag" in ports, "ports 包含 sop_rag")
        viz.print_assertion("event_log" in ports, "ports 包含 event_log")

        # instruction
        section("current_instruction")
        instr = shared.get("current_instruction")
        if instr:
            kv("content", instr.content)
            kv("type", instr.type)
            kv("session_id", instr.session_id)
        viz.print_assertion(instr is not None, "包含 current_instruction")
        viz.print_assertion(instr.content == "把杯子拿给张三", "content 正确")

        # Global_State
        section("Global_State")
        gs = shared.get("Global_State", {})
        brain_state = gs.get("brain_state")
        if brain_state:
            kv("status", brain_state.status)
        viz.print_assertion(brain_state is not None, "包含 brain_state")

        viz.print_summary(passed=True)

    def test_run_real_dry_run(self, tmp_path):
        """run_real() dry-run 模式: 只规划 + JSON 落盘, 不 HTTP 下发"""
        viz = FlowVisualizer("run_real() dry-run — 规划 + JSON 落盘")
        viz.print_header()

        from brain.integration.run_real import run_real

        output_dir = str(tmp_path / "dry_run_output")

        section("调用 run_real(dry_run=True)")
        box("参数", [
            'instruction: "把杯子拿给张三"',
            f"output_dir: {output_dir}",
            "dry_run: True",
        ])

        sp = StepPrinter(total_steps=2)
        sp.step("执行 run_real()", "PocketFlow 规划 + JSON 落盘")

        result = run_real(
            instruction="把杯子拿给张三",
            dry_run=True,
            output_dir=output_dir,
        )

        sp.step("验证输出")

        # dry-run 返回 None (不下发)
        section("返回值")
        kv("result", result)
        viz.print_assertion(result is None, "dry-run 返回 None (不下发)")

        # 检查 JSON 落盘
        import glob
        json_files = sorted(glob.glob(f"{output_dir}/*.json"))
        section("JSON 落盘文件")
        kv("文件数", len(json_files))
        for fp in json_files:
            with open(fp) as f:
                data = json.load(f)
            ok(f"{fp.split('/')[-1]}  task_id={data.get('task_id')}  "
               f"skills={len(data.get('skills', []))}")
            viz_task_dispatch(data, fp.split("/")[-1], indent=6)

        viz.print_assertion(len(json_files) >= 1, f"至少 1 个 JSON 文件 (实际 {len(json_files)})")

        viz.print_summary(passed=True)

    def test_run_real_with_fake_server(self, tmp_path):
        """run_real() 连接 FakeRobotServer: 完整规划 + HTTP 下发"""
        viz = FlowVisualizer("run_real() + FakeRobotServer — 完整端到端")
        viz.print_header()

        from brain.integration.run_real import run_real

        server = FakeRobotServer()
        server.start_background()
        output_dir = str(tmp_path / "real_output")

        section("调用 run_real(robot_url=FakeServer)")
        box("参数", [
            'instruction: "把杯子拿给张三"',
            f"robot_url: {server.url}",
            f"output_dir: {output_dir}",
            "poll_interval: 0.05",
            "poll_timeout: 30.0",
        ])

        sp = StepPrinter(total_steps=3)
        sp.step("执行 run_real()", "PocketFlow 规划 + HTTP 下发")

        results = run_real(
            instruction="把杯子拿给张三",
            robot_url=server.url,
            dry_run=False,
            output_dir=output_dir,
            poll_interval=0.05,
            poll_timeout=30.0,
        )

        sp.step("验证执行结果")

        section("返回值")
        if results:
            viz_execution_results(results)
            completed = [r for r in results if r.feedback and r.feedback.status == "completed"]
            viz.print_assertion(len(results) >= 1, f"至少 1 个结果 (实际 {len(results)})")
            viz.print_assertion(
                len(completed) == len(results),
                f"全部完成 ({len(completed)}/{len(results)})")
        else:
            warn("run_real 返回 None (可能规划失败)")

        sp.step("验证 Server + JSON 落盘")

        section("Server 收到的 Dispatch")
        viz_server_dispatches(server.received_dispatches)
        viz.print_assertion(
            len(server.received_dispatches) >= 1,
            f"Server 收到 >= 1 个 dispatch (实际 {len(server.received_dispatches)})")

        import glob
        json_files = sorted(glob.glob(f"{output_dir}/*.json"))
        section("JSON 落盘文件")
        kv("文件数", len(json_files))
        for fp in json_files:
            ok(fp.split("/")[-1])
        viz.print_assertion(len(json_files) >= 1, f"至少 1 个 JSON 文件")

        server.stop()
        viz.print_summary(passed=True)
