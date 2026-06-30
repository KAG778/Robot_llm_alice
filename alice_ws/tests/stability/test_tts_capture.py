import threading
from tests.stability.tts_capture import TtsCapture


def test_records_texts_in_order():
    cap = TtsCapture()
    cap("第一句")
    cap("第二句")
    assert cap.texts == ["第一句", "第二句"]


def test_reset_clears():
    cap = TtsCapture()
    cap("x")
    cap.reset()
    assert cap.texts == []


def test_thread_safe_concurrent_appends():
    cap = TtsCapture()
    def worker(prefix):
        for i in range(200):
            cap(f"{prefix}-{i}")
    threads = [threading.Thread(target=worker, args=(p,)) for p in ("a", "b", "c")]
    for t in threads: t.start()
    for t in threads: t.join()
    assert len(cap.texts) == 600  # 无丢失即说明加锁生效
