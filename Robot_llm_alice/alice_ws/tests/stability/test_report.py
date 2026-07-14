from tests.stability.report import ReportBuilder


def _summary():
    return {
        "a": {"intent_extract": {
            "count": 10, "contract_ok": 9, "contract_total": 10,
            "contract_ok_rate": 0.9, "degraded": 1, "degraded_rate": 0.1,
            "tts_violation": 0, "tts_violation_rate": 0.0,
            "quality_ok": 0, "quality_total": 0, "quality_ok_rate": None,
            "p50_ms": 300, "p95_ms": 900, "max_ms": 1200,
        }},
    }


def test_report_contains_sections():
    md = ReportBuilder.build(_summary(),
                             env={"llm": True, "mcp": True, "talk_ws": False},
                             params={"rounds": 10, "concurrency": 8},
                             records_count=10)
    assert "# 4B 模型稳定性基线报告" in md
    assert "运行摘要" in md
    assert "建议阈值" in md and "非硬门槛" in md
    assert "关键发现" in md
    assert "intent_extract" in md
    assert "0.9" in md or "90%" in md


def test_write_creates_file(tmp_path):
    p = tmp_path / "report.md"
    out = ReportBuilder.build(_summary(), {"llm": True, "mcp": True, "talk_ws": False},
                              {"rounds": 1}, 10)
    p.write_text(out, encoding="utf-8")
    assert p.exists() and len(out) > 100
