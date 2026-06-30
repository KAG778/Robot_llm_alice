"""把 alice_ws/ 加入 sys.path，使 `import brain.*` 在 pytest 下可用。"""
import sys
from pathlib import Path

_ALICE_WS = Path(__file__).resolve().parents[2]  # tests/stability -> tests -> alice_ws
if str(_ALICE_WS) not in sys.path:
    sys.path.insert(0, str(_ALICE_WS))
