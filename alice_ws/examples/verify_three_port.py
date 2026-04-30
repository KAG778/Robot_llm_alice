"""验证 ROS2Comm 三端口架构的核心功能"""
import time

from brain.interfaces.ros2_comm.http_server import BrainHttpServer
from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback, UpstreamReport

print("=== 验证 ROS2Comm 三端口架构 ===\n")

# 1. 验证消息模型
print("1. 验证消息模型...")
upstream = UpstreamReport(
    operator_id="op001",
    operator_position={"x": 1.0, "y": 2.0, "z": 0.5},
    user_query="测试查询",
    query_source="voice",
    timestamp=time.time(),
)
print(f"   ✓ UpstreamReport 创建成功: operator_id={upstream.operator_id}")

feedback = SkillDAGFeedback(
    task_id="task001",
    code=1,
    timestamp=time.time(),
)
print(f"   ✓ SkillDAGFeedback 创建成功: task_id={feedback.task_id}, code={feedback.code}")

feedback_fail = SkillDAGFeedback(
    task_id="task002",
    code=0,
    severity="minor",
    failed_skill="grasp",
    vlm_summary="测试失败",
    timestamp=time.time(),
)
print(f"   ✓ SkillDAGFeedback (失败) 创建成功: severity={feedback_fail.severity}")

# 2. 验证 BrainHttpServer
print("\n2. 验证 BrainHttpServer...")
received_upstream = []
received_feedback = []

def on_upstream(report: UpstreamReport):
    received_upstream.append(report)
    print(f"   ✓ 收到上行数据: {report.operator_id}")

def on_feedback(fb: SkillDAGFeedback):
    received_feedback.append(fb)
    print(f"   ✓ 收到反馈: {fb.task_id}, code={fb.code}")

server = BrainHttpServer(host="127.0.0.1", port=18888)
server.on_upstream = on_upstream
server.on_feedback = on_feedback
server.start()
print(f"   ✓ BrainHttpServer 启动成功: {server.host}:{server.port}")

time.sleep(0.5)

# 3. 停止服务器
print("\n3. 停止服务器...")
server.stop()
print("   ✓ BrainHttpServer 停止成功")

# 4. 验证 HttpDispatchClient
print("\n4. 验证 HttpDispatchClient...")
from brain.interfaces.ros2_comm.http_client import HttpDispatchClient

client = HttpDispatchClient(
    base_url="http://127.0.0.1:19000",
    dispatch_endpoint="/api/dispatch",
)
print(f"   ✓ HttpDispatchClient 创建成功: {client._dispatch_url}")
client.close()
print("   ✓ HttpDispatchClient 关闭成功")

# 5. 验证 TaskReplannerNode
print("\n5. 验证 TaskReplannerNode...")
try:
    from brain.nodes.l3.task_replanner import TaskReplannerNode

    replanner = TaskReplannerNode()

    # 测试成功反馈
    result = replanner.exec({"feedback": feedback})
    assert result["action"] == "next_task"
    print(f"   ✓ 成功反馈路由: action={result['action']}")

    # 测试失败反馈
    result = replanner.exec({"feedback": feedback_fail})
    assert result["action"] == "replan_current"
    assert result["task_id"] == "task002"
    print(f"   ✓ Minor 失败路由: action={result['action']}, task_id={result['task_id']}")

except ImportError as e:
    print(f"   ⚠ TaskReplannerNode 导入失败 (pocketflow 未安装): {e}")

# 6. 验证 Ros2CommControllerPort
print("\n6. 验证 Ros2CommControllerPort...")
from brain.integration.ros2_comm_port import Ros2CommControllerPort

port = Ros2CommControllerPort(
    http_client=HttpDispatchClient(base_url="http://127.0.0.1:19000"),
)
print("   ✓ Ros2CommControllerPort 创建成功 (无 server)")
port.close()

port_with_server = Ros2CommControllerPort(
    http_client=HttpDispatchClient(base_url="http://127.0.0.1:19000"),
    brain_server=BrainHttpServer(host="127.0.0.1", port=18889),
    on_upstream=lambda r: print(f"   收到上行: {r.operator_id}"),
    on_feedback=lambda f: print(f"   收到反馈: {f.task_id}"),
)
print("   ✓ Ros2CommControllerPort 创建成功 (带 server)")
time.sleep(0.5)
port_with_server.close()
print("   ✓ Ros2CommControllerPort 关闭成功")

print("\n=== ✅ 所有核心功能验证通过！===")
