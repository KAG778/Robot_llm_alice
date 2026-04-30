#!/usr/bin/env python3
"""HTTP 顺序下发 — 模拟可视化测试

本地起一个 mock HTTP server 模拟机器人端:
  POST /api/dispatch       → 接收 SkillDAG, 开始"执行"
  GET  /api/status/<id>    → 返回执行进度, 逐步推进 step

Brain 端用 HttpDispatchClient 跑完整流程:
  下发 T1 → 轮询等完成 → 下发 T2 → 轮询等完成 → ...
"""
import sys, os, json, time, threading
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from http.server import HTTPServer, BaseHTTPRequestHandler

from brain.schemas.task_dag import TaskDAG, TaskNode, TaskType
from brain.nodes.l1.skill_dag_builder import SkillDAGBuilderNode
from brain.nodes.l1.skill_param_binder import SkillParamBinderNode
from brain.interfaces.ros2_comm import (
    HttpDispatchClient, build_ros_dispatch,
)

MOCK_PORT = 18080
OUTPUT_DIR = os.path.join(os.path.dirname(__file__),
                          "..", "brain", "interfaces",
                          "ros2_comm", "output")


# ═══════════════════════════════════════════════════════════════
# Mock 机器人 HTTP Server
# ═══════════════════════════════════════════════════════════════

class RobotSimState:
    """模拟机器人执行状态"""

    def __init__(self):
        self.tasks = {}       # task_id -> dispatch data
        self.poll_count = {}  # task_id -> 已轮询次数
        # 每个任务轮询几次后完成 (模拟执行时间)
        self.polls_to_complete = 3

    def accept_task(self, data: dict, task_id: str):
        self.tasks[task_id] = data
        self.poll_count[task_id] = 0

    def get_status(self, task_id: str) -> dict:
        if task_id not in self.tasks:
            return {"task_id": task_id, "status": "unknown"}

        self.poll_count[task_id] += 1
        count = self.poll_count[task_id]
        task = self.tasks[task_id]
        skills = task.get("skills", [])
        total = max(len(skills), 1)

        if count >= self.polls_to_complete:
            return {
                "task_id": task_id,
                "status": "completed",
                "current_step": f"S{total}",
                "progress": 1.0,
            }

        # 模拟逐步执行
        progress = count / self.polls_to_complete
        step_idx = min(int(progress * total), total - 1)
        current = f"S{step_idx + 1}" if skills else None

        return {
            "task_id": task_id,
            "status": "running",
            "current_step": current,
            "progress": round(progress, 2),
        }


robot_state = RobotSimState()


class MockRobotHandler(BaseHTTPRequestHandler):
    """模拟机器人 HTTP 接口"""

    def do_POST(self):
        if self.path == "/api/dispatch":
            length = int(self.headers.get("Content-Length", 0))
            body = json.loads(self.rfile.read(length))
            robot_state.accept_task(body, task_id=body.get("ID", "unknown"))
            self.send_response(202)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            resp = {"accepted": True, "ID": body.get("ID", "")}
            self.wfile.write(json.dumps(resp).encode())
        else:
            self.send_response(404)
            self.end_headers()

    def do_GET(self):
        if self.path.startswith("/api/status/"):
            task_id = self.path.split("/")[-1]
            status = robot_state.get_status(task_id)
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(
                json.dumps(status, ensure_ascii=False).encode()
            )
        else:
            self.send_response(404)
            self.end_headers()

    def log_message(self, format, *args):
        pass  # 静默日志


def start_mock_server():
    server = HTTPServer(("127.0.0.1", MOCK_PORT), MockRobotHandler)
    t = threading.Thread(target=server.serve_forever, daemon=True)
    t.start()
    return server


# ═══════════════════════════════════════════════════════════════
# 构建多任务 TaskDAG
# ═══════════════════════════════════════════════════════════════

def build_multi_task_dag() -> TaskDAG:
    """构建包含 3 个任务的 TaskDAG"""
    nodes = [
        TaskNode(
            task_id="T1", task_type=TaskType.DELIVERY,
            verb="拿给",
            objects={"item": "杯子", "recipient": "张三"},
            raw_text="把杯子拿给张三", confidence=0.95,
        ),
        TaskNode(
            task_id="T2", task_type=TaskType.NOTIFY,
            verb="通知",
            objects={"person": "李四", "message": "开会了"},
            raw_text="告诉李四开会了", confidence=0.9,
        ),
        TaskNode(
            task_id="T3", task_type=TaskType.SWITCH_CONTROL,
            verb="关灯",
            objects={"switch": "办公室灯"},
            raw_text="关灯", confidence=0.95,
        ),
    ]

    task_dag = TaskDAG(raw_input="把杯子拿给张三，告诉李四开会了，关灯")
    for node in nodes:
        task_dag.nodes[node.task_id] = node

    # 构建 SkillDAG + 参数绑定
    builder = SkillDAGBuilderNode()
    binder = SkillParamBinderNode()
    shared = {
        "task_dag": task_dag,
        "aligned_task_dag": None,
        "Session_Context": {"current_entities": {}},
    }
    prep = builder.prep(shared)
    exc = builder.exec(prep)
    builder.post(shared, prep, exc)

    prep = binder.prep(shared)
    exc = binder.exec(prep)
    binder.post(shared, prep, exc)

    return task_dag


# ═══════════════════════════════════════════════════════════════
# 可视化打印
# ═══════════════════════════════════════════════════════════════

def on_feedback(fb):
    """实时反馈回调"""
    bar_len = 30
    filled = int(fb.progress * bar_len)
    bar = "█" * filled + "░" * (bar_len - filled)
    step = fb.current_step or "?"
    print(f"\r    [{bar}] {fb.progress*100:5.1f}%  "
          f"step={step}  status={fb.status}",
          end="", flush=True)
    if fb.status in ("completed", "failed"):
        print()


# ═══════════════════════════════════════════════════════════════
# 主入口
# ═══════════════════════════════════════════════════════════════

if __name__ == "__main__":
    print("\n" + "▓" * 65)
    print("  HTTP 顺序下发 — 模拟可视化测试")
    print("  Mock Server + HttpDispatchClient")
    print("▓" * 65)

    # 1. 启动 mock server
    server = start_mock_server()
    time.sleep(0.2)
    print(f"\n  Mock 机器人 HTTP Server 启动: http://127.0.0.1:{MOCK_PORT}")

    # 2. 构建 TaskDAG
    print("  构建 TaskDAG (3 个任务)...")
    task_dag = build_multi_task_dag()

    for tid, tn in task_dag.nodes.items():
        n_skills = len(tn.skill_dag.nodes) if tn.skill_dag else 0
        print(f"    {tid}: {tn.raw_text} ({n_skills} skills)")

    # 3. 创建客户端
    client = HttpDispatchClient(
        base_url=f"http://127.0.0.1:{MOCK_PORT}",
        poll_interval=0.5,       # 0.5s 轮询 (测试用, 快一点)
        poll_timeout=30.0,
        output_dir=OUTPUT_DIR,
    )
    client.on_feedback = on_feedback

    # 4. 顺序执行
    print(f"\n{'='*65}")
    print("  开始顺序下发...")
    print(f"{'='*65}")

    results = client.execute_task_dag(task_dag)

    # 5. 汇总
    print(f"\n{'='*65}")
    print("  执行结果汇总")
    print(f"{'='*65}")

    for r in results:
        if r.aborted:
            status_str = "SKIPPED (前序失败)"
        elif r.feedback and r.feedback.status == "completed":
            status_str = "COMPLETED"
        elif r.feedback and r.feedback.status == "failed":
            status_str = f"FAILED: {r.feedback.error}"
        elif not r.send.success:
            status_str = f"SEND FAILED: {r.send.error}"
        else:
            status_str = "UNKNOWN"

        print(f"    {r.task_id}: {status_str}")

    passed = sum(1 for r in results
                 if r.feedback and r.feedback.status == "completed")
    print(f"\n  {passed}/{len(results)} 任务完成")

    client.close()
    server.shutdown()
    print("  Done.\n")
