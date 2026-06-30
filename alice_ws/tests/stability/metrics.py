"""单轮记录 + 指标采集（落 InMemoryEventLog）+ 聚合。"""
from __future__ import annotations

import math
from dataclasses import dataclass, field, asdict
from typing import Any, Dict, List, Optional

from brain.observability.event_log import InMemoryEventLog


@dataclass
class RoundRecord:
    scenario: str
    round: int
    session_id: str
    call_site: str
    instruction: str = ""
    elapsed_ms: float = 0.0
    contract_ok: Optional[bool] = None
    contract_reason: str = ""
    degraded: Optional[str] = None
    tts_texts: List[str] = field(default_factory=list)
    tts_violations: List[str] = field(default_factory=list)
    status: str = ""
    quality_ok: Optional[bool] = None
    exception: Optional[str] = None


def percentile(values: List[float], pct: int) -> float:
    """Nearest-rank 百分位（向上取整 rank），空列表返回 0.0。

    采用 nearest-rank 而非线性插值：测试规约要求 ``percentile([1,2,3,4,5], 95) == 5``
    与 ``percentile([100,200], 50) == 100``，线性插值会得到 4.8 / 150 不满足。
    """
    if not values:
        return 0.0
    s = sorted(values)
    n = len(s)
    rank = max(1, min(n, math.ceil(pct / 100.0 * n)))
    return float(s[rank - 1])


class MetricsCollector:
    def __init__(self, persist_path: Optional[str] = None) -> None:
        self._log = InMemoryEventLog(persist_path=persist_path)
        self._records: List[RoundRecord] = []

    def record(self, rec: RoundRecord) -> int:
        self._records.append(rec)
        return self._log.append(
            type="round",
            data=asdict(rec),
            session_id=rec.session_id,
        )

    @property
    def records(self) -> List[RoundRecord]:
        return list(self._records)

    def summary(self) -> Dict[str, Dict[str, Any]]:
        out: Dict[str, Dict[str, Any]] = {}
        for rec in self._records:
            bucket = out.setdefault(rec.scenario, {}).setdefault(rec.call_site, {
                "count": 0, "contract_ok": 0, "contract_total": 0,
                "degraded": 0, "tts_violation": 0, "quality_ok": 0, "quality_total": 0,
                "elapsed": [],
            })
            bucket["count"] += 1
            bucket["elapsed"].append(rec.elapsed_ms)
            if rec.contract_ok is not None:
                bucket["contract_total"] += 1
                if rec.contract_ok:
                    bucket["contract_ok"] += 1
            if rec.degraded is not None:
                bucket["degraded"] += 1
            if rec.tts_violations:
                bucket["tts_violation"] += 1
            if rec.quality_ok is not None:
                bucket["quality_total"] += 1
                if rec.quality_ok:
                    bucket["quality_ok"] += 1
        for sc, sites in out.items():
            for site, b in sites.items():
                n = b["count"]
                b["contract_ok_rate"] = (b["contract_ok"] / b["contract_total"]) if b["contract_total"] else None
                b["degraded_rate"] = b["degraded"] / n if n else 0.0
                b["tts_violation_rate"] = b["tts_violation"] / n if n else 0.0
                b["quality_ok_rate"] = (b["quality_ok"] / b["quality_total"]) if b["quality_total"] else None
                b["p50_ms"] = percentile(b["elapsed"], 50)
                b["p95_ms"] = percentile(b["elapsed"], 95)
                b["max_ms"] = max(b["elapsed"]) if b["elapsed"] else 0.0
                del b["elapsed"]
        return out
