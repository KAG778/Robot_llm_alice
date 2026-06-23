from pathlib import Path
import yaml

KB = Path(__file__).parent.parent.parent / "brain" / "knowledge" / "juliet_kb.yaml"


def test_kb_loads_and_well_formed():
    entries = yaml.safe_load(KB.read_text(encoding="utf-8"))
    assert isinstance(entries, list) and len(entries) >= 6
    ids = set()
    for e in entries:
        assert {"id", "section", "scenario", "keywords", "text"} <= set(e)
        assert e["scenario"] in ("all", "home", "waic")
        assert isinstance(e["keywords"], list) and e["keywords"]
        assert e["id"] not in ids   # id 唯一
        ids.add(e["id"])


def test_company_fact_present():
    entries = yaml.safe_load(KB.read_text(encoding="utf-8"))
    blob = " ".join(e["text"] for e in entries)
    assert "浩海星空" in blob


def test_all_texts_within_20_chars():
    entries = yaml.safe_load(KB.read_text(encoding="utf-8"))
    for e in entries:
        assert len(e["text"]) <= 20, f"{e['id']} text too long: {len(e['text'])} chars"
