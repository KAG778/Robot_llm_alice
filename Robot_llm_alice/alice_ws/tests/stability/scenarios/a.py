"""场景 a：单脚本调用（patrol / fetch_deliver）。"""
from __future__ import annotations

import time
from typing import List, Optional, Tuple

from brain.llm.ports import ChatMessage
from brain.scheduler.dispatcher import run_task_pipeline
from brain.scheduler.intent_extractor import LLM_SYSTEM_PROMPT

from ..metrics import RoundRecord
from ..tts_capture import TtsCapture
from ..tts_hygiene import check_many
from ._common import check_intent_json, infer_degraded_a

# (expected_type, instruction, expected_object)
DEFAULT_CASES: List[Tuple[str, str, Optional[str]]] = [
    ("patrol", "去巡检一圈", None),
    ("patrol", "开始巡逻", None),
    ("patrol", "巡视一下房间", None),
    ("patrol", "查个岗", None),
    ("fetch_deliver", "给我拿瓶冰可乐", "冰可乐"),
    ("fetch_deliver", "把水杯拿过来", "水杯"),
    ("fetch_deliver", "帮我取一下遥控器", "遥控器"),
    ("fetch_deliver", "把可乐递给我", "可乐"),
]


def run(llm, rounds: int, collector, *, cases_override=None) -> None:
    cases = cases_override or DEFAULT_CASES
    for r in range(rounds):
        exp_type, instruction, exp_obj = cases[r % len(cases)]
        sid = f"stab-a-{r}"
        cap = TtsCapture()
        rec = RoundRecord(
            scenario="a", round=r, session_id=sid,
            call_site="intent_extract", instruction=instruction,
        )
        t0 = time.perf_counter()
        try:
            raw = llm.chat(
                [ChatMessage(role="system", content=LLM_SYSTEM_PROMPT),
                 ChatMessage(role="user", content=f"指令：{instruction}")],
                temperature=0.1,
            )
            rec.contract_ok, rec.contract_reason, _, _ = check_intent_json(
                raw.content, exp_type, exp_obj)
            pr = run_task_pipeline(instruction, llm, speak=cap,
                                   session_id=sid, ctx={})
            rec.status = pr.status
            rec.degraded = infer_degraded_a(rec.contract_ok, pr.status)
        except Exception as e:
            rec.exception = repr(e)
        finally:
            rec.elapsed_ms = (time.perf_counter() - t0) * 1000.0
            rec.tts_texts = list(cap.texts)
            rec.tts_violations = check_many(cap.texts)
            collector.record(rec)
