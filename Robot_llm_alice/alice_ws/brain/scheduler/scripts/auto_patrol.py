from __future__ import annotations

from typing import Any, Dict, Optional

from brain.scheduler.scripts.result import ScriptResult


def auto_patrol(ctx: Optional[Dict[str, Any]] = None) -> ScriptResult:
    """自动巡检（占位实现）。"""
    detail = "自动巡检 启动：按预设巡检路线巡逻一圈并返回。"
    # TODO: 真实下发——通过 ros2_comm 调用 kevin_ws 巡检入口
    return ScriptResult(
        ok=True, name="auto_patrol", detail=detail,
        speak_text="巡检任务已开启，我这就去巡逻一圈。",
    )
