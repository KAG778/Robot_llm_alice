import sys, threading
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.conversation.buffer import ConversationBuffer


def test_concurrent_add_no_loss():
    buf = ConversationBuffer(max_turns=100000)
    N = 200

    def worker(tag):
        for i in range(N):
            buf.add("user", f"{tag}-{i}")

    threads = [threading.Thread(target=worker, args=(t,)) for t in ("a", "b", "c")]
    for t in threads: t.start()
    for t in threads: t.join()

    assert buf.message_count == 3 * N      # 无丢失/无崩溃
