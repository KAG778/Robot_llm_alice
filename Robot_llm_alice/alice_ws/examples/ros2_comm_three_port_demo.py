"""ROS2Comm 三端口通信示例

演示:
1. Brain 启动 HTTP Server 接收上行数据和反馈
2. 机器人推送上行数据
3. Brain 下发 SkillDAG
4. 机器人推送执行反馈
"""
import time

import httpx

from brain.interfaces.ros2_comm.http_client import HttpDispatchClient
from brain.interfaces.ros2_comm.http_server import BrainHttpServer
from brain.interfaces.ros2_comm.schemas import (
    RosSkillItem,
    RosTaskDispatch,
    SkillDAGFeedback,
    UpstreamReport,
)


def main():
    # 1. 启动 Brain HTTP Server
    print("=== 启动 Brain HTTP Server ===")
    server = BrainHttpServer(host="127.0.0.1", port=8000)

    def on_upstream(report: UpstreamReport):
        print(f"[Brain] 收到上行数据: operator={report.operator_id}, query={report.user_query}")

    def on_feedback(feedback: SkillDAGFeedback):
        print(f"[Brain] 收到反馈: task={feedback.task_id}, code={feedback.code}, severity={feedback.severity}")

    server.on_upstream = on_upstream
    server.on_feedback = on_feedback
    server.start()

    time.sleep(1)

    # 2. 模拟机器人推送上行数据
    print("\n=== 机器人推送上行数据 ===")
    report = UpstreamReport(
        operator_id="op001",
        operator_position={"x": 1.0, "y": 2.0, "z": 0.5},
        user_query="请帮我拿杯子",
        query_source="voice",
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:8000/brain/upstream",
        json=report.dict(),
    )
    print(f"[Robot] 上行数据推送结果: {response.status_code}")

    time.sleep(1)

    # 3. Brain 下发 SkillDAG (需要机器人端 HTTP Server)
    print("\n=== Brain 下发 SkillDAG ===")
    print("[注意] 需要机器人端 HTTP Server 运行在 http://robot-ip:8080")

    # 4. 模拟机器人推送成功反馈
    print("\n=== 机器人推送成功反馈 ===")
    feedback = SkillDAGFeedback(
        task_id="task001",
        code=1,
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:8000/brain/feedback",
        json=feedback.dict(),
    )
    print(f"[Robot] 反馈推送结果: {response.status_code}")

    time.sleep(1)

    # 5. 模拟机器人推送失败反馈
    print("\n=== 机器人推送失败反馈 (minor) ===")
    feedback = SkillDAGFeedback(
        task_id="task002",
        code=0,
        severity="minor",
        failed_skill="grasp",
        vlm_summary="物体滑落，需要调整抓取力度",
        timestamp=time.time(),
    )

    response = httpx.post(
        "http://127.0.0.1:8000/brain/feedback",
        json=feedback.dict(),
    )
    print(f"[Robot] 反馈推送结果: {response.status_code}")

    time.sleep(1)

    # 清理
    print("\n=== 停止服务器 ===")
    server.stop()
    print("示例完成")


if __name__ == "__main__":
    main()
