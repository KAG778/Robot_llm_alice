import time
from brain.integration import run_real as rr
from tests.stability.metrics import MetricsCollector
from tests.stability.scenarios import c as scenario_c


def test_no_500_and_chitchat_fast_under_task_load(monkeypatch):
    # 快路径 overrides：让 task 阻塞 0.4s，conv 立即返回并发 TTS（被 runner 捕获）
    started = []

    def fake_classify(cfg):
        intent = "task" if ("巡检" in cfg.instruction or "拿" in cfg.instruction) else "chitchat"
        return intent, {"conv_buffer": None, "ports": {}}, None, time.time()

    def fake_conv(intent, cfg, shared, buf, t0):
        r = rr.PipelineResult()
        r.success = True
        r.total_elapsed = 0.0
        rr._send_to_talk_server("好的，我在呢。")   # 触发 runner 的捕获
        return r

    def fake_task(cfg, shared, t_start):
        started.append(time.time())
        time.sleep(0.4)                              # 模拟任务耗时
        r = rr.PipelineResult()
        r.success = True
        r.total_elapsed = 0.0
        return r

    monkeypatch.setattr(rr, "_classify_request", fake_classify)
    monkeypatch.setattr(rr, "_handle_conversation", fake_conv)
    monkeypatch.setattr(rr, "_run_task_branch", fake_task)

    mc = MetricsCollector()
    scenario_c.run(port=8741, rounds=6, concurrency=4, collector=mc)

    codes = [int(r.status) for r in mc.records if r.status.isdigit()]
    assert codes.count(500) == 0
    assert 200 in codes and 202 in codes
    # 对话延迟应 <1s（即使有 task 占用 _TASK_POOL）
    chat_recs = [r for r in mc.records if r.status == "200"]
    assert chat_recs and all(r.elapsed_ms < 1000 for r in chat_recs)
    # TTS 被捕获
    assert any("我在呢" in t for r in mc.records for t in r.tts_texts)
