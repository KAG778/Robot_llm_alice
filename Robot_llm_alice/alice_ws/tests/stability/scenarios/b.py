"""场景 b：多轮脚本 — 连续多任务 / 混合确认 / 缺槽位。"""
from __future__ import annotations

import time
from typing import List, Tuple

from brain.scheduler.dispatcher import run_task_pipeline

from ..metrics import RoundRecord
from ..tts_capture import TtsCapture
from ..tts_hygiene import check_many

# (segment, instruction) — 顺序敏感：confirm 依赖前一 mixed 段已写入 _PENDING
SEGMENTS: List[Tuple[str, str]] = [
    ("multi", "去巡检，再帮我拿瓶可乐"),
    ("mixed", "去巡检，顺便帮我拖下地"),
    ("confirm", "好的"),
    ("slotless", "帮我拿一下"),
]


def _one_segment(seg, instruction, llm, collector, sid, r):
    cap = TtsCapture()
    rec = RoundRecord(scenario="b", round=r, session_id=sid,
                      call_site="intent_extract", instruction=instruction)
    t0 = time.perf_counter()
    try:
        pr = run_task_pipeline(instruction, llm, speak=cap, session_id=sid, ctx={})
        rec.status = pr.status
        # 缺槽位：fetch_deliver 无 object → executed 但 ScriptResult.ok=False → 有失败 TTS
        if seg == "slotless":
            rec.degraded = "slot_missing"
    except Exception as e:
        rec.exception = repr(e)
    finally:
        rec.elapsed_ms = (time.perf_counter() - t0) * 1000.0
        rec.tts_texts = list(cap.texts)
        rec.tts_violations = check_many(cap.texts)
        collector.record(rec)


def run(llm, sessions: int, collector, *, segment_override=None) -> None:
    segs = segment_override or ("multi", "mixed", "confirm", "slotless")
    chosen = [s for s in SEGMENTS if s[0] in segs]
    r = 0
    for s_idx in range(sessions):
        sid = f"stab-b-{s_idx}"
        for seg, instruction in chosen:
            _one_segment(seg, instruction, llm, collector, sid, r)
            r += 1
