import sys, os
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent.parent))

from brain.config.env import get_scenario


def test_default_is_home(monkeypatch):
    monkeypatch.delenv("JULIET_SCENARIO", raising=False)
    assert get_scenario() == "home"


def test_waic(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "waic")
    assert get_scenario() == "waic"


def test_illegal_falls_back_home(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "expo")
    assert get_scenario() == "home"


def test_case_insensitive(monkeypatch):
    monkeypatch.setenv("JULIET_SCENARIO", "WAIC")
    assert get_scenario() == "waic"
