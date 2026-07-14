"""
监听机制完整闭环测试样例

测试场景覆盖：
1. watch_groups 配置解析（task-level + step override）
2. Monitor 动态启停
3. 事件触发 → replan scope 记录
4. StepProgress 上报 → ExecutionMemory 滑动窗口
5. EscalationReport 上报 → 关键事件保留
"""

import pytest
import time
from typing import List, Optional

# 从正式模块导入数据结构
from brain.schemas.monitor import (
    StepStatus,
    MemoryEntryType,
    TaskCommand,
    StepProgress,
    EscalationReport,
    MemoryEntry,
    ExecutionMemory,
)
from brain.config.monitor_config import MONITOR_MODE_TABLE


# ============ 模拟下层控制器 ============

class MockController:
    """模拟下层控制器"""

    def __init__(self):
        self.current_mode_id: int = 0
        self.active_topics: List[str] = []
        self.step_results: List[StepProgress] = []
        self.escalations: List[EscalationReport] = []

    def receive_task(self, cmd: TaskCommand):
        """接收任务指令"""
        self.task_cmd = cmd
        self.current_mode_id = cmd.monitor_mode_id
        self._activate_mode(cmd.monitor_mode_id)

    def _activate_mode(self, mode_id: int):
        """激活监听模式"""
        mode = MONITOR_MODE_TABLE.get(mode_id, MONITOR_MODE_TABLE[0])
        self.active_topics = mode["watch_topics"]
        self.current_mode_id = mode_id

    def execute_step(self, step_idx: int, simulate_failure: bool = False,
                     failure_type: Optional[str] = None) -> StepProgress:
        """执行单个 step"""
        # 检查是否有 step override
        if self.task_cmd.step_monitor_overrides:
            override_mode = self.task_cmd.step_monitor_overrides.get(step_idx)
            if override_mode is not None:
                self._activate_mode(override_mode)

        # 模拟执行
        if simulate_failure:
            progress = StepProgress(
                task_id=self.task_cmd.task_id,
                step_idx=step_idx,
                status=StepStatus.FAILED,
                result_summary=f"Failed: {failure_type}"
            )
            # 生成 escalation report
            escalation = EscalationReport(
                task_id=self.task_cmd.task_id,
                step_idx=step_idx,
                monitor_mode_id=self.current_mode_id,
                summary=f"Step {step_idx} failed due to {failure_type}",
                failure_type=failure_type or "UNKNOWN",
                event_sequence=[
                    {"topic": "/gripper/slip_detect", "value": 0.15, "timestamp": time.time()}
                ],
                suggested_action="REPLAN"
            )
            self.escalations.append(escalation)
        else:
            progress = StepProgress(
                task_id=self.task_cmd.task_id,
                step_idx=step_idx,
                status=StepStatus.SUCCESS,
                result_summary=f"Step {step_idx} completed"
            )

        self.step_results.append(progress)
        return progress

    def get_escalation(self) -> Optional[EscalationReport]:
        """获取最新的 escalation report"""
        return self.escalations[-1] if self.escalations else None


# ============ 模拟上层 Brain ============

class MockBrain:
    """模拟上层 Brain"""

    def __init__(self, session_id: str):
        self.memory = ExecutionMemory(session_id=session_id, window_size=5)
        self.controller = MockController()

    def dispatch_task(self, cmd: TaskCommand):
        """下发任务"""
        self.controller.receive_task(cmd)

    def process_step_progress(self, progress: StepProgress):
        """处理 step 进度上报"""
        is_critical = progress.status == StepStatus.FAILED
        entry = MemoryEntry(
            entry_type=MemoryEntryType.STEP,
            content=progress.model_dump(),
            is_critical=is_critical
        )
        self.memory.add(entry)

    def process_escalation(self, report: EscalationReport):
        """处理 escalation 上报"""
        entry = MemoryEntry(
            entry_type=MemoryEntryType.ESCALATION,
            content=report.model_dump(),
            is_critical=True  # escalation 始终是关键事件
        )
        self.memory.add(entry)


# ============ 测试用例 ============

class TestTaskCommandParsing:
    """测试 TaskCommand 解析"""

    def test_basic_task_command(self):
        cmd = TaskCommand(
            task_id=1,
            params={"target": "cup"},
            monitor_mode_id=1
        )
        assert cmd.task_id == 1
        assert cmd.monitor_mode_id == 1
        assert cmd.step_monitor_overrides is None

    def test_task_command_with_overrides(self):
        cmd = TaskCommand(
            task_id=2,
            params={"target": "cup", "dest": "table"},
            monitor_mode_id=1,
            step_monitor_overrides={2: 2, 4: 3}
        )
        assert cmd.step_monitor_overrides[2] == 2
        assert cmd.step_monitor_overrides[4] == 3


class TestMonitorModeSwitch:
    """测试监听模式切换"""

    def test_default_mode_activation(self):
        controller = MockController()
        cmd = TaskCommand(task_id=1, params={}, monitor_mode_id=1)
        controller.receive_task(cmd)

        assert controller.current_mode_id == 1
        assert "/controller/feedback" in controller.active_topics
        assert "/safety/collision" in controller.active_topics

    def test_step_override_mode_switch(self):
        controller = MockController()
        cmd = TaskCommand(
            task_id=2,
            params={},
            monitor_mode_id=1,
            step_monitor_overrides={2: 2}  # step 2 用 MODE_GRASP
        )
        controller.receive_task(cmd)

        # step 0, 1 用默认模式
        controller.execute_step(0)
        assert controller.current_mode_id == 1

        controller.execute_step(1)
        assert controller.current_mode_id == 1

        # step 2 切换到 MODE_GRASP
        controller.execute_step(2)
        assert controller.current_mode_id == 2
        assert "/gripper/slip_detect" in controller.active_topics

        # step 3 恢复默认（无 override）
        controller.execute_step(3)
        assert controller.current_mode_id == 2  # 保持上一个模式


class TestStepProgressReporting:
    """测试进度上报"""

    def test_success_progress(self):
        brain = MockBrain(session_id="test-001")
        cmd = TaskCommand(task_id=1, params={}, monitor_mode_id=1)
        brain.dispatch_task(cmd)

        progress = brain.controller.execute_step(0)
        brain.process_step_progress(progress)

        assert len(brain.memory.entries) == 1
        assert len(brain.memory.critical_entries) == 0
        assert brain.memory.entries[0].content["status"] == "success"

    def test_failed_progress_marked_critical(self):
        brain = MockBrain(session_id="test-001")
        cmd = TaskCommand(task_id=1, params={}, monitor_mode_id=1)
        brain.dispatch_task(cmd)

        progress = brain.controller.execute_step(0, simulate_failure=True, failure_type="SLIP")
        brain.process_step_progress(progress)

        assert len(brain.memory.entries) == 0
        assert len(brain.memory.critical_entries) == 1
        assert brain.memory.critical_entries[0].is_critical is True


class TestSlidingWindow:
    """测试滑动窗口"""

    def test_window_overflow(self):
        memory = ExecutionMemory(session_id="test", window_size=3)

        # 添加 5 个普通条目
        for i in range(5):
            entry = MemoryEntry(
                entry_type=MemoryEntryType.STEP,
                content={"step_idx": i},
                is_critical=False
            )
            memory.add(entry)

        # 窗口只保留最近 3 条
        assert len(memory.entries) == 3
        assert memory.entries[0].content["step_idx"] == 2
        assert memory.entries[2].content["step_idx"] == 4

    def test_critical_never_evicted(self):
        memory = ExecutionMemory(session_id="test", window_size=3)

        # 添加 1 个关键事件
        critical = MemoryEntry(
            entry_type=MemoryEntryType.ESCALATION,
            content={"failure": "SLIP"},
            is_critical=True
        )
        memory.add(critical)

        # 添加 10 个普通事件
        for i in range(10):
            entry = MemoryEntry(
                entry_type=MemoryEntryType.STEP,
                content={"step_idx": i},
                is_critical=False
            )
            memory.add(entry)

        # 关键事件仍在
        assert len(memory.critical_entries) == 1
        assert memory.critical_entries[0].content["failure"] == "SLIP"

        # 普通事件只保留 3 条
        assert len(memory.entries) == 3

    def test_get_context_combines_both(self):
        memory = ExecutionMemory(session_id="test", window_size=3)

        # 1 个关键 + 3 个普通
        memory.add(MemoryEntry(entry_type=MemoryEntryType.ESCALATION, content={"id": "critical"}, is_critical=True))
        for i in range(3):
            memory.add(MemoryEntry(entry_type=MemoryEntryType.STEP, content={"id": f"step-{i}"}, is_critical=False))

        context = memory.get_context()
        assert len(context) == 4
        assert context[0].content["id"] == "critical"  # 关键在前


class TestEscalationReport:
    """测试 Escalation 上报"""

    def test_escalation_generated_on_failure(self):
        controller = MockController()
        cmd = TaskCommand(task_id=1, params={}, monitor_mode_id=2)
        controller.receive_task(cmd)

        controller.execute_step(0, simulate_failure=True, failure_type="SLIP_DETECTED")

        escalation = controller.get_escalation()
        assert escalation is not None
        assert escalation.failure_type == "SLIP_DETECTED"
        assert escalation.suggested_action == "REPLAN"

    def test_escalation_marked_critical_in_memory(self):
        brain = MockBrain(session_id="test-001")
        cmd = TaskCommand(task_id=1, params={}, monitor_mode_id=2)
        brain.dispatch_task(cmd)

        brain.controller.execute_step(0, simulate_failure=True, failure_type="SLIP_DETECTED")
        escalation = brain.controller.get_escalation()
        brain.process_escalation(escalation)

        assert len(brain.memory.critical_entries) == 1
        assert brain.memory.critical_entries[0].entry_type == MemoryEntryType.ESCALATION


class TestFullLoop:
    """完整闭环测试：PickAndPlace 任务"""

    def test_pick_and_place_with_grasp_failure(self):
        """模拟 PickAndPlace 任务，抓取时滑动失败"""
        brain = MockBrain(session_id="session-pick-001")

        # 下发任务
        cmd = TaskCommand(
            task_id=2,  # PICK_AND_PLACE
            params={"target": "red_cup", "dest": "table_b"},
            monitor_mode_id=1,  # 默认 CTRL_SAFETY
            step_monitor_overrides={
                2: 2,  # CLOSE_GRIPPER 用 MODE_GRASP
                4: 3,  # SEARCH 用 MODE_VLM_SEARCH
            }
        )
        brain.dispatch_task(cmd)

        # step 0: MOVE_TO_TARGET - 成功
        p0 = brain.controller.execute_step(0)
        brain.process_step_progress(p0)
        assert brain.controller.current_mode_id == 1

        # step 1: APPROACH - 成功
        p1 = brain.controller.execute_step(1)
        brain.process_step_progress(p1)

        # step 2: CLOSE_GRIPPER - 切换到 MODE_GRASP，失败
        p2 = brain.controller.execute_step(2, simulate_failure=True, failure_type="SLIP_DETECTED")
        brain.process_step_progress(p2)
        assert brain.controller.current_mode_id == 2
        assert "/gripper/slip_detect" in brain.controller.active_topics

        # 处理 escalation
        escalation = brain.controller.get_escalation()
        brain.process_escalation(escalation)

        # 验证记忆状态
        context = brain.memory.get_context()

        # 2 个关键事件（失败 step + escalation）
        assert len(brain.memory.critical_entries) == 2

        # 2 个普通事件（step 0, 1 成功）
        assert len(brain.memory.entries) == 2

        # 总共 4 条上下文
        assert len(context) == 4

        # 验证 escalation 内容
        esc_entry = [e for e in context if e.entry_type == MemoryEntryType.ESCALATION][0]
        assert esc_entry.content["failure_type"] == "SLIP_DETECTED"
        assert esc_entry.content["suggested_action"] == "REPLAN"


class TestSessionClear:
    """测试 session 清空"""

    def test_clear_session_removes_all(self):
        memory = ExecutionMemory(session_id="test", window_size=5)

        # 添加混合事件
        memory.add(MemoryEntry(entry_type=MemoryEntryType.STEP, content={}, is_critical=False))
        memory.add(MemoryEntry(entry_type=MemoryEntryType.ESCALATION, content={}, is_critical=True))

        assert len(memory.entries) == 1
        assert len(memory.critical_entries) == 1

        memory.clear_session()

        assert len(memory.entries) == 0
        assert len(memory.critical_entries) == 0


if __name__ == "__main__":
    pytest.main([__file__, "-v"])
