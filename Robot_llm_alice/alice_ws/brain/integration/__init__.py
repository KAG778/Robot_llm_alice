# brain/integration/ — 端到端集成模块
"""
将 Brain 规划链路 (L0→L1→L2) 与 ros2_comm HTTP 下发串联，
提供端到端运行入口和模拟机器人 server。
"""


def __getattr__(name):
    """Lazy imports — 避免 python -m 执行子模块时的循环 import 问题"""
    if name == "Ros2CommControllerPort":
        from brain.integration.ros2_comm_port import Ros2CommControllerPort
        return Ros2CommControllerPort
    if name == "FakeRobotServer":
        from brain.integration.fake_robot_server import FakeRobotServer
        return FakeRobotServer
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")


__all__ = [
    "Ros2CommControllerPort",
    "FakeRobotServer",
]
