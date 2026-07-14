"""test_integration.py — 端到端集成测试

启动 FakeRobotServer → 构建 TaskDAG fixture → 通过 HttpDispatchClient 下发 → 验证结果。
不依赖真实 LLM，使用预构建的 TaskDAG + SkillDAG。

运行: python -m pytest brain/integration/test_integration.py -v
"""
from __future__ import annotations

import pytest

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.schemas.skill_dag import SkillDAG, SkillNode, SkillType
from brain.interfaces.ros2_comm import (
    HttpDispatchClient,
    build_ros_dispatch,
)
from brain.integration.fake_robot_server import FakeRobotServer


# ── Fixtures ────────────────────────────────────────────


def _make_delivery_skill_dag() -> SkillDAG:
    """构建 DELIVERY 任务的 SkillDAG (7 步标准模板)"""
    dag = SkillDAG(
        task_id="T1",
        template_used="standard_delivery",
        confidence=0.9,
    )
    nodes = [
        SkillNode(skill_id="S1", skill_type=SkillType.NAV,
                  params={"target": [1.2, 3.4]}),
        SkillNode(skill_id="S2", skill_type=SkillType.LOCALIZE,
                  params={"entity": "cup"},
                  dependencies=["S1"]),
        SkillNode(skill_id="S3", skill_type=SkillType.GRASP,
                  params={"object_policy": "default"},
                  dependencies=["S2"]),
        SkillNode(skill_id="S4", skill_type=SkillType.NAV,
                  params={"target": [5.6, 7.8]},
                  dependencies=["S3"]),
        SkillNode(skill_id="S5", skill_type=SkillType.TALK,
                  params={"template_id": "1"},
                  dependencies=["S4"]),
        SkillNode(skill_id="S6", skill_type=SkillType.LOCALIZE,
                  params={"entity": "desk_area"},
                  dependencies=["S5"]),
        SkillNode(skill_id="S7", skill_type=SkillType.RELEASE,
                  params={},
                  dependencies=["S6"]),
    ]
    for n in nodes:
        dag.add_node(n)
    return dag


def _make_switch_skill_dag() -> SkillDAG:
    """构建 SWITCH_CONTROL 任务的 SkillDAG (1 步)"""
    dag = SkillDAG(
        task_id="T2",
        template_used="turn_off_light",
        confidence=0.95,
    )
    dag.add_node(SkillNode(
        skill_id="S1",
        skill_type=SkillType.TURN_OFF_LIGHT,
        params={"switch_id": "office_light"},
    ))
    return dag


def _make_task_dag() -> TaskDAG:
    """构建完整 TaskDAG: T1(DELIVERY) → T2(SWITCH_CONTROL)"""
    t1 = TaskNode(
        task_id="T1",
        task_type=TaskType.DELIVERY,
        verb="拿给",
        objects={"item": "杯子", "recipient": "张三"},
        raw_text="把杯子拿给张三",
        confidence=0.9,
        skill_dag=_make_delivery_skill_dag(),
    )
    t2 = TaskNode(
        task_id="T2",
        task_type=TaskType.SWITCH_CONTROL,
        verb="关灯",
        objects={"switch": "办公室灯"},
        dependencies=["T1"],
        raw_text="关灯",
        confidence=0.95,
        skill_dag=_make_switch_skill_dag(),
    )
    dag = TaskDAG(raw_input="把杯子拿给张三，然后关灯")
    dag.add_node(t1)
    dag.add_node(t2)
    return dag


@pytest.fixture
def fake_server():
    """启动 FakeRobotServer, 测试结束后关闭"""
    server = FakeRobotServer()  # port=0 → 随机端口
    server.start_background()
    yield server
    server.stop()


@pytest.fixture
def task_dag():
    return _make_task_dag()


# ── Tests ───────────────────────────────────────────────


class TestFakeRobotServer:
    """测试模拟机器人 server 本身"""

    def test_dispatch_and_poll(self, fake_server):
        """POST dispatch → GET status 轮询到 completed"""
        import requests

        url = fake_server.url
        # dispatch
        resp = requests.post(
            f"{url}/api/dispatch",
            json={"task_id": "T1", "skills": []},
        )
        assert resp.status_code == 200
        assert resp.json()["accepted"] is True

        # poll 3 次
        for i in range(3):
            r = requests.get(f"{url}/api/status/T1")
            assert r.status_code == 200
            fb = r.json()
            if i < 2:
                assert fb["status"] == "running"
            else:
                assert fb["status"] == "completed"


class TestBuildRosDispatch:
    """测试 SkillDAG → RosTaskDispatch 序列化"""

    def test_delivery_dispatch(self, task_dag):
        t1 = task_dag.nodes["T1"]
        dispatch = build_ros_dispatch(t1.skill_dag, operator_id="001")

        assert dispatch.ID == "001"
        assert len(dispatch.skills) == 7
        # 第一个 skill 应该是 Nav (skill_id=1)
        assert dispatch.skills[0].skill_id == 1

    def test_switch_dispatch(self, task_dag):
        t2 = task_dag.nodes["T2"]
        dispatch = build_ros_dispatch(t2.skill_dag, operator_id="001")

        assert dispatch.ID == "001"
        assert len(dispatch.skills) == 1
        assert dispatch.skills[0].skill_id == 6  # TURN_OFF_LIGHT


class TestHttpDispatchIntegration:
    """端到端: HttpDispatchClient → FakeRobotServer"""

    def test_execute_task_dag(self, fake_server, task_dag):
        """完整下发 TaskDAG, 验证 server 收到正确数据"""
        client = HttpDispatchClient(
            base_url=fake_server.url,
        )

        results = client.execute_task_dag(task_dag)
        client.close()

        # 应该有 2 个结果 (T1, T2)
        assert len(results) == 2

        # 两个都应该成功
        for r in results:
            assert r.send.success is True
            assert r.feedback is not None
            assert r.feedback.status == "completed"
            assert r.aborted is False

        # fake server 应该收到 2 个 dispatch
        assert len(fake_server.received_dispatches) == 2

        # 验证 T1 dispatch 内容 (精简格式)
        d1 = fake_server.received_dispatches[0]
        assert "ID" in d1
        assert len(d1["skills"]) == 7

        # 验证 T2 dispatch 内容
        d2 = fake_server.received_dispatches[1]
        assert len(d2["skills"]) == 1

    def test_feedback_callback(self, fake_server, task_dag):
        """验证 on_feedback 回调被正确触发"""
        feedbacks = []
        client = HttpDispatchClient(
            base_url=fake_server.url,
        )
        client.on_feedback = lambda fb: feedbacks.append(fb)

        client.execute_task_dag(task_dag)
        client.close()

        # 每个 task 轮询 3 次 (2 running + 1 completed), 共 2 tasks
        assert len(feedbacks) >= 4  # 至少 4 次回调

    def test_dry_run_json_output(self, task_dag, tmp_path):
        """验证 JSON 落盘 (不需要 server)"""
        from brain.interfaces.ros2_comm import dispatch_from_task_dag

        output_dir = str(tmp_path / "output")
        filepaths = dispatch_from_task_dag(task_dag, output_dir)

        assert len(filepaths) == 2
        for fp in filepaths:
            import json
            with open(fp) as f:
                data = json.load(f)
            assert "ID" in data
            assert "skills" in data


class TestRos2CommControllerPort:
    """测试 ControllerPort 桥接"""

    def test_dispatch_via_port(self, fake_server, task_dag):
        from brain.integration.ros2_comm_port import Ros2CommControllerPort

        client = HttpDispatchClient(
            base_url=fake_server.url,
        )
        port = Ros2CommControllerPort(client)

        # 直接通过 port 下发 TaskDAG
        results = port.dispatch_task_dag(task_dag)

        assert len(results) == 2
        assert len(port.last_results) == 2
        assert len(fake_server.received_dispatches) == 2
        port.close()
