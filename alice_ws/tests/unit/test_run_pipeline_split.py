"""Test Task 9: run_pipeline split into three helpers with task lock."""
import sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

import brain.integration.run_real as rr


def test_helpers_exist():
    assert hasattr(rr, "_classify_request")
    assert hasattr(rr, "_handle_conversation")
    assert hasattr(rr, "_run_task_branch")
    assert hasattr(rr, "_TASK_LOCK")
