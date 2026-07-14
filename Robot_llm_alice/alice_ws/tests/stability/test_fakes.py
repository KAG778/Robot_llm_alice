from tests.stability.fakes import FakeLlmPort, chat_result, tool_call


def test_returns_in_order_then_empty():
    llm = FakeLlmPort([chat_result("A"), chat_result("B")])
    assert llm.chat([], temperature=0.1).content == "A"
    assert llm.chat([]).content == "B"
    assert llm.chat([]).content == ""   # 超出序列
    assert len(llm.calls) == 3


def test_tool_call_factory():
    tc = tool_call("classify_intent", {"intent_type": "task", "confidence": 0.9})
    assert tc.name == "classify_intent"
    assert '"intent_type": "task"' in tc.arguments
