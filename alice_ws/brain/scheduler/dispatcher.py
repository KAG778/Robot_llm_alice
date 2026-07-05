from __future__ import annotations

import threading
from typing import Any, Callable, Dict, List, Optional

from brain.llm.ports import LlmPort
from brain.scheduler.intent_extractor import extract_intents
from brain.scheduler.intent_ranker import load_priority, rank
from brain.scheduler.intent_schema import (
    IntentPlan, PipelineResult, ScriptIntent, ScriptIntentType,
)
from brain.scheduler.scripts.registry import SCRIPT_REGISTRY

Speak = Callable[[str], None]

# 跨调用持久的待确认计划：session_id -> [可执行意图]
_PENDING: Dict[str, List[ScriptIntent]] = {}
_PENDING_LOCK = threading.Lock()

_CONFIRM_KW = ["可以", "好", "好的", "行", "是", "对", "确认", "执行", "yes", "ok", "嗯"]
_DENY_KW = ["不", "否", "取消", "算了", "不用", "别", "no"]


def run_task_pipeline(
    instruction: str,
    llm: Optional[LlmPort],
    *,
    speak: Optional[Speak] = None,
    session_id: str = "default",
    ctx: Optional[Dict[str, Any]] = None,
) -> PipelineResult:
    """上层调度入口：意图抽取 → 排序 → 映射固定脚本。"""
    speak = speak or (lambda t: print(f"[TTS] {t}"))
    ctx = ctx or {}
    instruction = (instruction or "").strip()

    # 1) 有待确认计划 → 把本次输入当作确认/取消
    with _PENDING_LOCK:
        has_pending = session_id in _PENDING
    if has_pending:
        return _resolve_pending(instruction, speak, session_id, ctx)

    if not instruction:
        return PipelineResult(status="empty", message="空指令")

    # 2) 抽取 + 排序
    plan = rank(extract_intents(instruction, llm), load_priority())

    supported = [i for i in plan.intents if i.type in SCRIPT_REGISTRY]
    unsupported = [i for i in plan.intents
                   if i.type == ScriptIntentType.UNSUPPORTED]

    if not supported and not unsupported:
        return PipelineResult(status="empty", message="未识别到任何意图")

    # 3) 三分支
    if supported and not unsupported:
        return _execute(supported, speak, ctx)

    if unsupported and not supported:
        msg = "抱歉，这些动作我暂时无法完成：" + _join(unsupported)
        speak(msg)
        return PipelineResult(status="unsupported_all", message=msg,
                              unsupported=unsupported)

    # 混合 → 二次沟通
    with _PENDING_LOCK:
        _PENDING[session_id] = supported
    msg = (
        "我可以为你做：" + _join(supported) +
        "；但这些暂时做不了：" + _join(unsupported) +
        "。需要我先完成可执行的部分吗？"
    )
    speak(msg)
    return PipelineResult(status="awaiting_confirmation", message=msg,
                          unsupported=unsupported)


def _resolve_pending(
    instruction: str, speak: Speak, session_id: str, ctx: Dict[str, Any],
) -> PipelineResult:
    with _PENDING_LOCK:
        pending = _PENDING.pop(session_id, [])
    text = instruction
    if any(kw in text for kw in _DENY_KW):
        msg = "好的，已取消。"
        speak(msg)
        return PipelineResult(status="cancelled", message=msg)
    if any(kw in text for kw in _CONFIRM_KW):
        return _execute(pending, speak, ctx)
    # 既非确认也非取消：放弃 pending，按新指令处理
    return run_task_pipeline(instruction, llm=None, speak=speak,
                             session_id=session_id, ctx=ctx)


def _execute(
    intents: List[ScriptIntent], speak: Speak, ctx: Dict[str, Any],
) -> PipelineResult:
    executed: List[Dict[str, Any]] = []
    for intent in intents:
        spec = SCRIPT_REGISTRY[intent.type]
        kwargs = {a: intent.args.get(a, "") for a in spec.required_args}
        result = spec.fn(*kwargs.values(), ctx=ctx) if kwargs else spec.fn(ctx=ctx)
        executed.append(result.model_dump())
        if not result.ok:
            speak(f"执行「{result.name}」失败：{result.detail}")
        elif result.speak_text:
            speak(result.speak_text)
    return PipelineResult(status="executed", message="已执行", executed=executed)


def _join(intents: List[ScriptIntent]) -> str:
    return "、".join(i.raw or i.type.value for i in intents)
