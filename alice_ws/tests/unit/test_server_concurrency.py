# alice_ws/tests/unit/test_server_concurrency.py
import sys, time, threading, json, urllib.request
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.integration.run_real as rr
from brain.integration.run_real import RunConfig, run_server

# Bypass system HTTP_PROXY / http_proxy env vars so requests reach our local test
# server instead of being forwarded to the proxy (which returns 502 for local addrs).
_NO_PROXY_OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))


def _post(port, body):
    req = urllib.request.Request(
        f"http://127.0.0.1:{port}/api/run",
        data=json.dumps(body).encode(), method="POST",
        headers={"Content-Type": "application/json"})
    with _NO_PROXY_OPENER.open(req, timeout=10) as r:
        return r.status, json.loads(r.read().decode())


def test_conversation_not_blocked_by_task(monkeypatch):
    # 让 task 分支阻塞 3 秒；conv 分支立即返回
    started = threading.Event()
    def fake_task_branch(cfg, shared, t_start):
        started.set()
        time.sleep(3.0)
        from brain.scheduler.intent_schema import PipelineResult
        return PipelineResult(status="executed")
    def fake_classify(cfg):
        intent = "task" if "拿" in cfg.instruction else "chitchat"
        return intent, {"conv_buffer": None, "ports": {}}, None, time.time()
    def fake_conv(intent, cfg, shared, buf, t0):
        from brain.integration.run_real import PipelineResult
        r = PipelineResult(); r.success = True; r.total_elapsed = 0.0
        return r
    monkeypatch.setattr(rr, "_run_task_branch", fake_task_branch)
    monkeypatch.setattr(rr, "_classify_request", fake_classify)
    monkeypatch.setattr(rr, "_handle_conversation", fake_conv)

    port = 8731
    cfg = RunConfig(instruction="", dry_run=True, verbose=False)
    srv_thread = threading.Thread(
        target=run_server, args=(cfg,), kwargs={"port": port}, daemon=True)
    srv_thread.start()
    time.sleep(0.5)

    # 先发一个长任务
    status_t, _ = _post(port, {"instruction": "拿水给我"})
    assert status_t == 202                      # 立即返回，不等任务完成
    assert started.wait(timeout=2.0)            # 任务确已在后台开始

    # 任务还在后台跑（3s）时，对话必须秒回
    t0 = time.time()
    status_c, body_c = _post(port, {"instruction": "你好"})
    dt = time.time() - t0
    assert status_c == 200
    assert dt < 1.0                             # 未被任务阻塞
