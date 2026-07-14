"""最小演示：直接驱动上层调度 pipeline。"""
import os

from brain.config.env import load_dotenv
from brain.scheduler.dispatcher import run_task_pipeline


def run_basic_scenario():
    load_dotenv()
    llm = None
    try:
        from brain.llm.qwen_client import QwenChatClient
        llm = QwenChatClient.from_env()
    except Exception:
        llm = None

    instruction = os.getenv("SCENARIO_INSTRUCTION", "先去巡检，然后把水杯拿过来")
    print(f"指令: {instruction}")
    result = run_task_pipeline(
        instruction, llm,
        speak=lambda t: print(f"[TTS] {t}"),
        session_id="scenario_001",
    )
    print(f"\n=== 调度结果: {result.status} ===")
    for e in result.executed:
        print(f"  ✓ {e['name']}: {e.get('detail', '')}")
    if result.unsupported:
        print(f"  ✗ 不支持: {[i.raw or i.type.value for i in result.unsupported]}")


if __name__ == "__main__":
    run_basic_scenario()
