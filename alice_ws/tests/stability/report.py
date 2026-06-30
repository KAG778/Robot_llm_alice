"""Markdown 基线报告生成。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict


_SUGGESTED = [
    ("intent_extract JSON 合法率", "≥95%", "低于则 4B JSON 不稳，考虑接入 structured_output 重试"),
    ("classify 契约合法率", "≥98%", "tool-calling 是 4B 最易坏点"),
    ("TTS ≤20字合规率", "≥90%", "4B 句长控制弱，给宽松空间"),
    ("无 <think> 泄漏率", "≥99%", "TTS 卫生底线"),
    ("对话 <1s 响应(task 占池时)", "100%", "并发硬保证"),
    ("HTTP 500 数", "0", "任何 500 都是 bug"),
    ("keyword fallback 触发率", "<10%", "高了说明 4B JSON 太不稳"),
    ("qa 5 轮内收敛率", "≥95%", "ReAct 死循环检测"),
]

_FINDINGS = [
    "文档任务①②（清洁/整理）在代码里是 `unsupported` —— 演示话术与脚本能力存在 gap。",
    "缺槽位（如「帮我拿一下」）当前**无追问机制**，直接执行失败 —— 与文档 4.3「逐槽追问」不一致。",
    "「倒水」的「倒」非 `_FETCH_KW` —— LLM 与 keyword fallback 判定分歧风险。",
    "RAG 回退模型用 `RAG_MODEL`（默认 qwen-plus）而非 4B —— knowledge MCP 存在 split-brain（提示性）。",
]


def _pct(x):
    return "n/a" if x is None else f"{x * 100:.1f}%"


def build(summary: Dict[str, Any], env: Dict[str, bool],
          params: Dict[str, Any], records_count: int) -> str:
    L = []
    L.append("# 4B 模型稳定性基线报告\n")
    L.append("## 1. 运行摘要\n")
    L.append(f"- 记录总数：{records_count}")
    L.append(f"- 环境：4B={'在线' if env.get('llm') else '离线'}，"
             f"MCP={'在线' if env.get('mcp') else '离线'}，"
             f"talk WS={'在线' if env.get('talk_ws') else '离线(捕获)'}")
    L.append(f"- 参数：{params}\n")

    L.append("## 2. 每场景聚合表\n")
    for sc, sites in summary.items():
        L.append(f"### 场景 {sc}\n")
        L.append("| call_site | count | 契约合法率 | 降级率 | TTS违规率 | 质量合格率 | p50ms | p95ms | maxms |")
        L.append("|---|---|---|---|---|---|---|---|---|")
        for site, b in sites.items():
            L.append(f"| {site} | {b['count']} | {_pct(b.get('contract_ok_rate'))} | "
                     f"{_pct(b.get('degraded_rate'))} | {_pct(b.get('tts_violation_rate'))} | "
                     f"{_pct(b.get('quality_ok_rate'))} | {b.get('p50_ms', 0):.0f} | "
                     f"{b.get('p95_ms', 0):.0f} | {b.get('max_ms', 0):.0f} |")
        L.append("")

    L.append("## 3. 降级明细\n")
    L.append("见各场景「降级率」列。降级类型：`keyword_fallback` / `classify_default` / "
             "`slot_missing` / `llm_only_qa`。基线阶段最该关注降级率是否偏高。\n")

    L.append("## 4. 建议阈值（非硬门槛、可后续固化）\n")
    L.append("| 指标 | 建议参考值 | 备注 |")
    L.append("|---|---|---|")
    for name, val, note in _SUGGESTED:
        L.append(f"| {name} | {val} | {note} |")
    L.append("")

    L.append("## 5. 关键发现\n")
    for f in _FINDINGS:
        L.append(f"- {f}")
    L.append("")

    L.append("## 6. 明细指引\n")
    L.append("原始逐轮记录见同目录 `stability_<时间戳>.jsonl`（每行一条 RoundRecord）。\n")
    return "\n".join(L)


def write(summary, env, params, records_count, path) -> Path:
    p = Path(path)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(build(summary, env, params, records_count), encoding="utf-8")
    return p


class ReportBuilder:
    """报告生成门面：对外暴露 build/write，内部委托给模块级函数。"""
    build = staticmethod(build)
    write = staticmethod(write)
