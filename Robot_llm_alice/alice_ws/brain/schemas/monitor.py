"""
监听机制数据结构

包含:
- TaskCommand: 上层下发给下层的任务指令
- StepProgress: 下层每步完成后上报
- EscalationReport: 下层无法处理时上报
- ExecutionMemory: 上层滑动窗口记忆
"""

import time
from enum import Enum
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field


class StepStatus(str, Enum):
    """Step 执行状态"""
    SUCCESS = "success"
    FAILED = "failed"
    SKIPPED = "skipped"
    RETRYING = "retrying"


class MemoryEntryType(str, Enum):
    """记忆条目类型"""
    STEP = "step"
    QA = "qa"
    ESCALATION = "escalation"
    REPLAN = "replan"


class TaskCommand(BaseModel):
    """上层下发给下层的任务指令"""
    task_id: int
    params: Dict[str, Any] = Field(default_factory=dict)
    monitor_mode_id: int
    step_monitor_overrides: Optional[Dict[int, int]] = None


class StepProgress(BaseModel):
    """下层每步完成后上报"""
    task_id: int
    step_idx: int
    status: StepStatus
    result_summary: Optional[str] = None
    timestamp: float = Field(default_factory=time.time)


class EscalationReport(BaseModel):
    """下层无法处理时上报"""
    task_id: int
    step_idx: int
    monitor_mode_id: int
    summary: str
    failure_type: str
    event_sequence: List[Dict[str, Any]] = Field(default_factory=list)
    suggested_action: Optional[str] = None
    timestamp: float = Field(default_factory=time.time)


class MemoryEntry(BaseModel):
    """记忆条目"""
    entry_type: MemoryEntryType
    timestamp: float = Field(default_factory=time.time)
    content: Dict[str, Any] = Field(default_factory=dict)
    is_critical: bool = False


class ExecutionMemory(BaseModel):
    """上层滑动窗口记忆"""
    session_id: str
    window_size: int = 20
    entries: List[MemoryEntry] = Field(default_factory=list)
    critical_entries: List[MemoryEntry] = Field(default_factory=list)

    def add(self, entry: MemoryEntry):
        """添加记忆条目"""
        if entry.is_critical:
            self.critical_entries.append(entry)
        else:
            self.entries.append(entry)
            while len(self.entries) > self.window_size:
                self.entries.pop(0)

    def get_context(self) -> List[MemoryEntry]:
        """返回给 LLM 的上下文：关键事件 + 滑动窗口"""
        return self.critical_entries + self.entries

    def clear_session(self):
        """新 session 开始时清空"""
        self.entries.clear()
        self.critical_entries.clear()
