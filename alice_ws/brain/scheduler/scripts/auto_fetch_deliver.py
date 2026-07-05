from __future__ import annotations

from typing import Any, Dict, Optional

from brain.scheduler.scripts.result import ScriptResult


def auto_fetch_deliver(
    object_name: str, ctx: Optional[Dict[str, Any]] = None,
) -> ScriptResult:
    """自动抓取指定物体并递送回来（占位实现）。"""
    object_name = (object_name or "").strip()
    if not object_name:
        return ScriptResult(
            ok=False, name="auto_fetch_deliver", detail="缺少要抓取的物体名称。",
        )
    detail = f"自动抓取『{object_name}』并递送回来。"
    # TODO: 真实下发——通过 ros2_comm 调用 kevin_ws 抓取递送入口，传入 object_name
    return ScriptResult(
        ok=True, name="auto_fetch_deliver", detail=detail,
        speak_text=f"取送任务已开启，正在为您拿取{object_name}。",
    )
