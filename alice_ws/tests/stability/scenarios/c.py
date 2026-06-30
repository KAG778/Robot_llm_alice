"""场景 c：对话+脚本并发 — run_server in thread + 混合并发 POST。

测试时由调用方 monkeypatch rr._classify_request / _handle_conversation /
_run_task_branch 走快路径（仿 test_server_concurrency.py）；本 runner 仅固定
monkeypatch rr._send_to_talk_server 为捕获函数（talk WS 离线）。真实运行时不
patch classify/conv/task，走真实 4B 路径。
"""
from __future__ import annotations

import json
import threading
import time
import urllib.request
from concurrent.futures import ThreadPoolExecutor

from brain.integration import run_real as rr
from brain.integration.run_real import RunConfig, run_server

from ..metrics import RoundRecord
from ..tts_hygiene import check_many

_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))

CHAT_INSTR = ["你好朱丽叶", "我在呢", "今天挺暖和"]
TASK_INSTR = ["去巡检", "给我拿瓶可乐"]


def _post(port, body):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/run",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with _NO_PROXY_OPENER.open(req, timeout=30) as r:
        return r.status, json.loads(r.read().decode())


def run(*, port: int, rounds: int, concurrency: int, collector) -> None:
    # 捕获 TTS（替代离线的 talk WS）
    tts_texts = []
    tts_lock = threading.Lock()

    def capture(text):
        with tts_lock:
            tts_texts.append(text)

    orig_send = rr._send_to_talk_server
    rr._send_to_talk_server = capture
    cfg = RunConfig(instruction="", dry_run=True, verbose=False)
    srv = threading.Thread(target=run_server, args=(cfg,),
                           kwargs={"port": port}, daemon=True)
    srv.start()
    time.sleep(0.6)
    try:
        def one(i):
            is_task = (i % 3 == 0)  # ~1/3 task
            instr = TASK_INSTR[i % len(TASK_INSTR)] if is_task else CHAT_INSTR[i % len(CHAT_INSTR)]
            t0 = time.perf_counter()
            status, exception = 0, None
            try:
                status, _ = _post(port, {"instruction": instr})
            except Exception as e:
                exception = repr(e)
            rec = RoundRecord(scenario="c", round=i, session_id=f"stab-c-{i}",
                              call_site=f"http_{status}" if status else "http_error",
                              instruction=instr,
                              elapsed_ms=(time.perf_counter() - t0) * 1000.0,
                              status=str(status) if status else "error",
                              exception=exception)
            with tts_lock:
                rec.tts_texts = list(tts_texts)
            rec.tts_violations = check_many(rec.tts_texts)
            collector.record(rec)

        with ThreadPoolExecutor(max_workers=concurrency) as pool:
            list(pool.map(one, range(rounds)))
        # 排空单 worker 后台任务，便于捕获其 TTS
        time.sleep(0.5)
        if tts_texts and collector.records:
            with tts_lock:
                collector.records[-1].tts_texts = list(tts_texts)
    finally:
        rr._send_to_talk_server = orig_send
