from tests.stability.probe import probe_llm, probe_mcp
from tests.stability.fakes import FakeLlmPort, chat_result


def test_probe_llm_ok():
    llm = FakeLlmPort([chat_result("pong")])
    assert probe_llm(llm) is True


def test_probe_llm_none_is_false():
    assert probe_llm(None) is False


def test_probe_llm_exception_is_false():
    class Boom(FakeLlmPort):
        def chat(self, *a, **k):
            raise RuntimeError("offline")
    assert probe_llm(Boom([])) is False


def test_probe_mcp_none_is_false():
    assert probe_mcp(None) is False


def test_probe_mcp_disconnected_is_false():
    class Pool:
        def any_server_connected(self): return False
    assert probe_mcp(Pool()) is False


def test_probe_mcp_connected_is_true():
    class Pool:
        def any_server_connected(self): return True
    assert probe_mcp(Pool()) is True
