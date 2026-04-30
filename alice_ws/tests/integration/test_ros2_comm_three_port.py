"""ROS2Comm 三端口集成测试"""
import json
import time
from threading import Event

import httpx
import pytest

from brain.interfaces.ros2_comm.http_client import HttpDispatchClient
from brain.interfaces.ros2_comm.http_server import BrainHttpServer
from brain.interfaces.ros2_comm.schemas import (
    RosSkillItem,
    RosTaskDispatch,
    SkillDAGFeedback,
    UpstreamReport,
)


@pytest.fixture
def brain_server():
    """Brain HTTP Server fixture"""
    server = BrainHttpServer(host="127.0.0.1", port=18000)
    server.start()
    time.sleep(0.5)  # 等待服务器启动
    yield server
    server.stop()


@pytest.fixture
def http_client():
    """HTTP Client fixture"""
    client = HttpDispatchClient(
        base_url="http://127.0.0.1:19000",
        dispatch_endpoint="/api/dispatch",
    )
    yield client
    client.close()


def test_upstream_port(brain_server):
    """测试端口1: 上行数据"""
    received = Event()
    received_report = None

    def on_upstream(report: UpstreamReport):
        nonlocal received_report
        received_report = report
        received.set()

    brain_server.on_upstream = on_upstream

    # 模拟机器人推送上行数据
    report = UpstreamReport(
        operator_id="op001",
        operator_position={"x": 1.0, "y": 2.0, "z": 0.5},
        user_query="请帮我拿杯子",
        query_source="voice",
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:18000/brain/upstream",
        json=report.dict(),
        timeout=5.0,
    )

    assert response.status_code == 200
    assert received.wait(timeout=2.0)
    assert received_report.operator_id == "op001"
    assert received_report.user_query == "请帮我拿杯子"


def test_feedback_port_success(brain_server):
    """测试端口3: 成功反馈"""
    received = Event()
    received_feedback = None

    def on_feedback(feedback: SkillDAGFeedback):
        nonlocal received_feedback
        received_feedback = feedback
        received.set()

    brain_server.on_feedback = on_feedback

    # 模拟机器人推送成功反馈
    feedback = SkillDAGFeedback(
        task_id="task001",
        code=1,
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:18000/brain/feedback",
        json=feedback.dict(),
        timeout=5.0,
    )

    assert response.status_code == 200
    assert received.wait(timeout=2.0)
    assert received_feedback.task_id == "task001"
    assert received_feedback.code == 1


def test_feedback_port_failure_minor(brain_server):
    """测试端口3: Minor 失败反馈"""
    received = Event()
    received_feedback = None

    def on_feedback(feedback: SkillDAGFeedback):
        nonlocal received_feedback
        received_feedback = feedback
        received.set()

    brain_server.on_feedback = on_feedback

    # 模拟机器人推送 minor 失败反馈
    feedback = SkillDAGFeedback(
        task_id="task002",
        code=0,
        severity="minor",
        failed_skill="grasp",
        vlm_summary="物体滑落，需要调整抓取力度",
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:18000/brain/feedback",
        json=feedback.dict(),
        timeout=5.0,
    )

    assert response.status_code == 200
    assert received.wait(timeout=2.0)
    assert received_feedback.code == 0
    assert received_feedback.severity == "minor"
    assert received_feedback.failed_skill == "grasp"
