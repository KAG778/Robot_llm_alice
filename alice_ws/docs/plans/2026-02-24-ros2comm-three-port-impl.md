# ROS2Comm 三端口 HTTP 架构实施计划

> **For Claude:** REQUIRED SUB-SKILL: Use superpowers:executing-plans to implement this plan task-by-task.

**目标:** 实现 ROS2Comm HTTP 三端口架构，支持机器人主动推送上行数据和执行反馈，Brain 下发 SkillDAG，以及基于 severity 的 Task 级重规划。

**架构:** Brain 同时作为 HTTP Client (下发 SkillDAG) 和 HTTP Server (接收上行数据+执行反馈)。机器人端规则引擎完成异常检测并分级，Brain 根据 severity 路由到不同的重规划策略。

**技术栈:** Python 3.10+, Pydantic, ThreadingHTTPServer, httpx

---

## Task 1: 扩展消息模型

**Files:**
- Modify: `brain/interfaces/ros2_comm/schemas.py`

**Step 1: 添加 UpstreamReport 消息类**

在 `schemas.py` 末尾添加:

```python
class UpstreamReport(BaseModel):
    """端口1: 上行数据 (机器人 → Brain)
    
    POST /brain/upstream
    """
    operator_id: str  # 当前执行人 ID
    operator_position: Dict[str, float]  # 执行人位置 {x, y, z}
    user_query: Optional[str] = None  # 用户问题 (语音/UI 转发)
    query_source: Optional[str] = None  # "voice" | "ui" | None
    timestamp: float
```

**Step 2: 添加 SkillDAGFeedback 消息类**

继续在 `schemas.py` 添加:

```python
class SkillDAGFeedback(BaseModel):
    """端口3: 执行反馈 (机器人 → Brain)
    
    POST /brain/feedback
    """
    task_id: str  # 对应的 TaskNode ID
    code: int  # 1=成功, 0=失败
    # 以下字段仅 code=0 时有值
    severity: Optional[str] = None  # "minor" | "major" | "critical"
    failed_skill: Optional[str] = None  # 中断的 skill 名称/ID
    vlm_summary: Optional[str] = None  # VLM 对下层执行情况的总结
    timestamp: float
```

**Step 3: 验证消息模型**

Run: `python -c "from brain.interfaces.ros2_comm.schemas import UpstreamReport, SkillDAGFeedback; print('OK')"`
Expected: `OK`

**Step 4: Commit**

```bash
git add brain/interfaces/ros2_comm/schemas.py
git commit -m "feat(ros2comm): add UpstreamReport and SkillDAGFeedback schemas"
```

---

## Task 2: 创建 BrainHttpServer

**Files:**
- Create: `brain/interfaces/ros2_comm/http_server.py`

**Step 1: 创建基础 HTTP Server 类**

创建 `http_server.py`:

```python
"""Brain HTTP Server - 接收机器人推送的上行数据和执行反馈"""
import json
import logging
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread
from typing import Callable, Optional

from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback, UpstreamReport

logger = logging.getLogger(__name__)


class BrainHttpHandler(BaseHTTPRequestHandler):
    """HTTP 请求处理器"""
    
    def do_POST(self):
        """处理 POST 请求"""
        content_length = int(self.headers.get("Content-Length", 0))
        body = self.rfile.read(content_length).decode("utf-8")
        
        try:
            data = json.loads(body)
            
            if self.path == "/brain/upstream":
                self._handle_upstream(data)
            elif self.path == "/brain/feedback":
                self._handle_feedback(data)
            else:
                self.send_error(404, f"Unknown path: {self.path}")
                return
            
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.end_headers()
            self.wfile.write(b'{"status": "ok"}')
            
        except Exception as e:
            logger.error(f"Error handling request: {e}", exc_info=True)
            self.send_error(500, str(e))
    
    def _handle_upstream(self, data: dict):
        """处理上行数据"""
        report = UpstreamReport(**data)
        if self.server.on_upstream:
            self.server.on_upstream(report)
    
    def _handle_feedback(self, data: dict):
        """处理执行反馈"""
        feedback = SkillDAGFeedback(**data)
        if self.server.on_feedback:
            self.server.on_feedback(feedback)
    
    def log_message(self, format, *args):
        """重写日志方法，使用 logger"""
        logger.info(f"{self.address_string()} - {format % args}")


class BrainHttpServer:
    """Brain HTTP Server - 接收端口1和端口3"""
    
    def __init__(self, host: str = "0.0.0.0", port: int = 8000):
        self.host = host
        self.port = port
        self.server: Optional[ThreadingHTTPServer] = None
        self.thread: Optional[Thread] = None
        self.on_upstream: Optional[Callable[[UpstreamReport], None]] = None
        self.on_feedback: Optional[Callable[[SkillDAGFeedback], None]] = None
    
    def start(self):
        """启动服务器 (在后台线程)"""
        if self.server is not None:
            logger.warning("Server already running")
            return
        
        self.server = ThreadingHTTPServer((self.host, self.port), BrainHttpHandler)
        self.server.on_upstream = self.on_upstream
        self.server.on_feedback = self.on_feedback
        
        self.thread = Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        logger.info(f"BrainHttpServer started on {self.host}:{self.port}")
    
    def stop(self):
        """停止服务器"""
        if self.server is None:
            return
        
        self.server.shutdown()
        self.server.server_close()
        if self.thread:
            self.thread.join(timeout=5)
        self.server = None
        self.thread = None
        logger.info("BrainHttpServer stopped")
```

**Step 2: 验证服务器可以启动**

Run: `python -c "from brain.interfaces.ros2_comm.http_server import BrainHttpServer; s = BrainHttpServer(); s.start(); import time; time.sleep(1); s.stop(); print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add brain/interfaces/ros2_comm/http_server.py
git commit -m "feat(ros2comm): add BrainHttpServer for receiving upstream and feedback"
```

---

## Task 3: 更新 __init__.py 导出

**Files:**
- Modify: `brain/interfaces/ros2_comm/__init__.py`

**Step 1: 添加新类到导出列表**

在 `__init__.py` 中添加:

```python
from brain.interfaces.ros2_comm.http_server import BrainHttpServer
from brain.interfaces.ros2_comm.schemas import (
    RosSkillItem,
    RosTaskDispatch,
    SkillDAGFeedback,
    UpstreamReport,
)

__all__ = [
    "BrainHttpServer",
    "RosSkillItem",
    "RosTaskDispatch",
    "SkillDAGFeedback",
    "UpstreamReport",
]
```

**Step 2: 验证导入**

Run: `python -c "from brain.interfaces.ros2_comm import BrainHttpServer, UpstreamReport, SkillDAGFeedback; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add brain/interfaces/ros2_comm/__init__.py
git commit -m "feat(ros2comm): export new classes in __init__.py"
```

---

## Task 4: 简化 HttpDispatchClient (移除轮询)

**Files:**
- Modify: `brain/interfaces/ros2_comm/http_client.py`

**Step 1: 移除 status_endpoint 和轮询相关参数**

在 `HttpDispatchClient.__init__` 中移除:
- `status_endpoint` 参数
- `poll_interval` 参数  
- `poll_timeout` 参数

**Step 2: 移除 _poll_until_done 方法**

删除整个 `_poll_until_done` 方法及其调用。

**Step 3: 简化 execute_task_dag 方法**

修改为只下发，不等待:

```python
def execute_task_dag(
    self,
    task_dag: "TaskDAG",
    operator_id: str = "",
    stop_on_failure: bool = True,
) -> List[ExecutionResult]:
    """顺序下发 TaskDAG 中的所有 SkillDAG (不等待反馈)
    
    Args:
        task_dag: 要下发的 TaskDAG
        operator_id: 操作员 ID
        stop_on_failure: 下发失败时是否停止 (默认 True)
    
    Returns:
        下发结果列表
    """
    from brain.interfaces.ros2_comm.skill_dispatch import build_ros_dispatch
    
    results = []
    for task_id, task_node in task_dag.nodes.items():
        if task_node.skill_dag is None:
            logger.warning(f"Task {task_id} has no SkillDAG, skipping")
            continue
        
        dispatch = build_ros_dispatch(task_node.skill_dag, operator_id)
        send_result = self.send(task_id, dispatch)
        
        result = ExecutionResult(
            task_id=task_id,
            send_result=send_result,
            feedback=None,
            aborted=not send_result.success,
        )
        results.append(result)
        
        if not send_result.success and stop_on_failure:
            logger.error(f"Failed to dispatch task {task_id}, stopping")
            break
    
    return results
```

**Step 4: 验证修改后的客户端**

Run: `python -c "from brain.interfaces.ros2_comm.http_client import HttpDispatchClient; print('OK')"`
Expected: `OK`

**Step 5: Commit**

```bash
git add brain/interfaces/ros2_comm/http_client.py
git commit -m "refactor(ros2comm): remove polling logic from HttpDispatchClient"
```

---

## Task 5: 创建 TaskReplanner 节点

**Files:**
- Create: `brain/nodes/l3/task_replanner.py`

**Step 1: 创建 TaskReplannerNode 类**

创建 `task_replanner.py`:

```python
"""Task 级重规划器 (HTTP 模式专用)

根据 SkillDAGFeedback.severity 路由到不同的重规划策略:
- minor: L1 重规划当前 Task
- major: L1 重规划失败 Task + 所有后续 Task
- critical: L0 废弃整个 TaskDAG，重新解析
"""
import logging
from typing import Any, Dict

from brain.core.node import Node
from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback

logger = logging.getLogger(__name__)


class TaskReplannerNode(Node):
    """Task 级重规划器"""
    
    def exec(self, inputs: Dict[str, Any]) -> Dict[str, Any]:
        """根据 severity 路由重规划策略
        
        Args:
            inputs: {"feedback": SkillDAGFeedback}
        
        Returns:
            {"action": str, "task_id": str, "context": str}
        """
        feedback: SkillDAGFeedback = inputs.get("feedback")
        if feedback is None:
            raise ValueError("Missing 'feedback' in inputs")
        
        # 成功: 标记完成，调度下一个
        if feedback.code == 1:
            logger.info(f"Task {feedback.task_id} completed successfully")
            return {
                "action": "next_task",
                "task_id": feedback.task_id,
            }
        
        # 失败: 根据 severity 路由
        severity = feedback.severity or "minor"
        logger.warning(
            f"Task {feedback.task_id} failed with severity={severity}, "
            f"failed_skill={feedback.failed_skill}"
        )
        
        if severity == "minor":
            # 重规划当前 Task
            return {
                "action": "replan_current",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
        elif severity == "major":
            # 重规划失败 Task + 所有后续 Task
            return {
                "action": "replan_downstream",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
        elif severity == "critical":
            # 废弃整个 TaskDAG，回到 L0
            return {
                "action": "replan_all",
                "reason": feedback.vlm_summary or "Critical failure",
            }
        else:
            logger.error(f"Unknown severity: {severity}, treating as minor")
            return {
                "action": "replan_current",
                "task_id": feedback.task_id,
                "context": feedback.vlm_summary or "",
            }
```

**Step 2: 验证 TaskReplanner**

Run: `python -c "from brain.nodes.l3.task_replanner import TaskReplannerNode; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add brain/nodes/l3/task_replanner.py
git commit -m "feat(l3): add TaskReplannerNode for severity-based routing"
```

---

## Task 6: 更新 Ros2CommControllerPort

**Files:**
- Modify: `brain/integration/ros2_comm_port.py`

**Step 1: 集成 BrainHttpServer**

在 `Ros2CommControllerPort` 中添加:

```python
from brain.interfaces.ros2_comm.http_server import BrainHttpServer
from brain.interfaces.ros2_comm.schemas import SkillDAGFeedback, UpstreamReport

class Ros2CommControllerPort(ControllerPort):
    def __init__(
        self,
        http_client: HttpDispatchClient,
        brain_server: Optional[BrainHttpServer] = None,
        on_upstream: Optional[Callable[[UpstreamReport], None]] = None,
        on_feedback: Optional[Callable[[SkillDAGFeedback], None]] = None,
    ):
        self._client = http_client
        self._server = brain_server
        
        if self._server:
            self._server.on_upstream = on_upstream
            self._server.on_feedback = on_feedback
            self._server.start()
    
    def close(self):
        """关闭连接"""
        self._client.close()
        if self._server:
            self._server.stop()
```

**Step 2: 验证集成**

Run: `python -c "from brain.integration.ros2_comm_port import Ros2CommControllerPort; print('OK')"`
Expected: `OK`

**Step 3: Commit**

```bash
git add brain/integration/ros2_comm_port.py
git commit -m "feat(integration): integrate BrainHttpServer into Ros2CommControllerPort"
```

---

## Task 7: 创建集成测试

**Files:**
- Create: `tests/integration/test_ros2_comm_three_port.py`

**Step 1: 创建测试文件**

创建 `test_ros2_comm_three_port.py`:

```python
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
```

**Step 2: 运行测试**

Run: `pytest tests/integration/test_ros2_comm_three_port.py -v`
Expected: 所有测试通过

**Step 3: Commit**

```bash
git add tests/integration/test_ros2_comm_three_port.py
git commit -m "test(ros2comm): add three-port integration tests"
```

---

## Task 8: 创建端到端示例

**Files:**
- Create: `examples/ros2_comm_three_port_demo.py`

**Step 1: 创建示例脚本**

创建 `ros2_comm_three_port_demo.py`:

```python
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
```

**Step 2: 运行示例**

Run: `python examples/ros2_comm_three_port_demo.py`
Expected: 输出显示所有步骤成功执行

**Step 3: Commit**

```bash
git add examples/ros2_comm_three_port_demo.py
git commit -m "docs(examples): add three-port communication demo"
```

---

## 验证清单

实施完成后，验证以下功能:

- [ ] 端口1: 可以接收上行数据并触发回调
- [ ] 端口2: 可以下发 SkillDAG 到机器人
- [ ] 端口3: 可以接收成功反馈 (code=1)
- [ ] 端口3: 可以接收 minor 失败反馈
- [ ] 端口3: 可以接收 major 失败反馈
- [ ] 端口3: 可以接收 critical 失败反馈
- [ ] TaskReplanner 正确路由不同 severity
- [ ] 所有集成测试通过
- [ ] 示例脚本可以运行

---

## 后续工作

完成此计划后，还需要:

1. 集成到 main_flow.py 的 L3 执行循环
2. 实现 L1/L0 重规划逻辑
3. 添加超时和重试机制
4. 添加日志和监控
5. 性能测试和优化

