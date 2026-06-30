"""4B 模型稳定性压测主入口。

用法（从 alice_ws/ 运行）：
  python -m tests.stability.run_4b_stability --rounds 50 --concurrency 8
  python -m tests.stability.run_4b_stability --scenarios a,b,d --rounds 30
"""
from __future__ import annotations

import argparse
import sys
import time
from pathlib import Path

# 保证 import brain.* / tests.* 可用（直接运行时）
_ALICE_WS = Path(__file__).resolve().parents[2]
if str(_ALICE_WS) not in sys.path:
    sys.path.insert(0, str(_ALICE_WS))

from brain.llm.qwen_client import QwenChatClient

from tests.stability.metrics import MetricsCollector
from tests.stability.probe import probe_all
from tests.stability.report import ReportBuilder
from tests.stability.scenarios import a as scenario_a
from tests.stability.scenarios import b as scenario_b
from tests.stability.scenarios import c as scenario_c
from tests.stability.scenarios import d as scenario_d


def _ts() -> str:
    return time.strftime("%Y%m%d-%H%M%S")


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description="4B 模型稳定性压测")
    ap.add_argument("--rounds", type=int, default=50, help="场景 a/d 每组轮数")
    ap.add_argument("--sessions-b", type=int, default=20, help="场景 b session 数")
    ap.add_argument("--sessions-d", type=int, default=10, help="场景 d 会话数")
    ap.add_argument("--turns-d", type=int, default=5, help="场景 d 每会话轮数")
    ap.add_argument("--concurrency", type=int, default=8, help="场景 c 并发数")
    ap.add_argument("--rounds-c", type=int, default=60, help="场景 c 总请求数")
    ap.add_argument("--port", type=int, default=8751, help="场景 c 本地端口")
    ap.add_argument("--scenarios", default="a,b,c,d", help="要跑的场景，逗号分隔")
    ap.add_argument("--output-dir", default="output/stability")
    args = ap.parse_args(argv)

    wanted = {s.strip() for s in args.scenarios.split(",") if s.strip()}

    from brain.config.env import load_dotenv
    load_dotenv()  # 加载 .env (QWEN_*/MCP 配置) 到 os.environ，QwenChatClient.from_env 才能读到

    print("=== 探测环境 ===")
    env = probe_all()
    print(f"  llm={env['llm']}  mcp={env['mcp']}")
    if not env["llm"]:
        print("  [abort] 4B 模型离线，无法进行稳定性压测。请先启动 :8000 Qwen3-4B 服务。")
        return 2

    ts = _ts()
    out_dir = Path(args.output_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    jsonl = out_dir / f"stability_{ts}.jsonl"
    mc = MetricsCollector(persist_path=str(jsonl))
    llm = QwenChatClient.from_env()

    t0 = time.time()
    if "a" in wanted:
        print(f"=== 场景 a：单脚本调用（rounds={args.rounds}）===")
        scenario_a.run(llm, args.rounds, mc)
    if "b" in wanted:
        print(f"=== 场景 b：多轮脚本（sessions={args.sessions_b}）===")
        scenario_b.run(llm, args.sessions_b, mc)
    if "d" in wanted:
        print(f"=== 场景 d：多轮对话（sessions={args.sessions_d}, turns={args.turns_d}）===")
        try:
            from brain.integration.run_real import _get_mcp_pool
            mcp_pool = _get_mcp_pool()
        except Exception:
            mcp_pool = None
        scenario_d.run(llm, args.sessions_d, args.turns_d, mc, mcp_pool=mcp_pool)
    if "c" in wanted:
        print(f"=== 场景 c：对话+脚本并发（rounds={args.rounds_c}, concurrency={args.concurrency}）===")
        scenario_c.run(port=args.port, rounds=args.rounds_c,
                       concurrency=args.concurrency, collector=mc)
    elapsed = time.time() - t0

    summary = mc.summary()
    params = {"rounds": args.rounds, "concurrency": args.concurrency,
              "elapsed_s": round(elapsed, 1)}
    report = ReportBuilder.build(
        summary,
        env={"llm": env["llm"], "mcp": env["mcp"], "talk_ws": False},
        params=params, records_count=len(mc.records))
    report_path = out_dir / f"report_{ts}.md"
    report_path.write_text(report, encoding="utf-8")
    print(f"\n=== 完成（{elapsed:.1f}s，{len(mc.records)} 条记录）===")
    print(f"  报告：{report_path}")
    print(f"  明细：{jsonl}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
