"""测试 LLM 结构化输出解析器"""
import pytest
from pydantic import BaseModel


class MockIntent(BaseModel):
    """测试用意图模型"""
    intent_type: str
    confidence: float
    needs_clarification: bool = False
    slots: dict = {}


class MockLlmClient:
    """Mock LLM 客户端"""
    def __init__(self, responses: list):
        self.responses = responses
        self.call_count = 0

    def chat(self, messages, temperature=0.2):
        from brain.llm.ports import ChatResult
        response = self.responses[min(self.call_count, len(self.responses) - 1)]
        self.call_count += 1
        return ChatResult(content=response, raw={"total_tokens": 100})


def test_structured_output_parser_parses_valid_yaml():
    from brain.llm.structured_output import StructuredOutputParser

    valid_yaml = """```yaml
# 推理过程
# 用户想拿盒子

intent_type: fetch_object
confidence: 0.95
needs_clarification: false
slots:
  target: 蓝色盒子
```"""

    mock_llm = MockLlmClient([valid_yaml])
    parser = StructuredOutputParser(mock_llm)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿那个蓝色盒子"
    )

    assert result.intent_type == "fetch_object"
    assert result.confidence == 0.95
    assert result.slots["target"] == "蓝色盒子"


def test_structured_output_parser_retries_on_invalid_yaml():
    from brain.llm.structured_output import StructuredOutputParser

    invalid_yaml = "not valid yaml {{"
    valid_yaml = """```yaml
intent_type: fetch_object
confidence: 0.9
```"""

    mock_llm = MockLlmClient([invalid_yaml, valid_yaml])
    parser = StructuredOutputParser(mock_llm, max_retries=3)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿盒子"
    )

    assert result.intent_type == "fetch_object"
    assert mock_llm.call_count == 2  # First failed, second succeeded


def test_structured_output_parser_raises_after_max_retries():
    from brain.llm.structured_output import StructuredOutputParser, StructuredOutputError

    invalid_yaml = "not valid yaml {{"

    mock_llm = MockLlmClient([invalid_yaml, invalid_yaml, invalid_yaml])
    parser = StructuredOutputParser(mock_llm, max_retries=3)

    with pytest.raises(StructuredOutputError) as exc_info:
        parser.parse(
            output_type=MockIntent,
            system_prompt="Parse intent",
            user_prompt="拿盒子"
        )

    assert exc_info.value.attempts == 3


def test_structured_output_parser_extracts_yaml_without_fence():
    from brain.llm.structured_output import StructuredOutputParser

    bare_yaml = """intent_type: fetch_object
confidence: 0.85
"""

    mock_llm = MockLlmClient([bare_yaml])
    parser = StructuredOutputParser(mock_llm)

    result = parser.parse(
        output_type=MockIntent,
        system_prompt="Parse intent",
        user_prompt="拿盒子"
    )

    assert result.intent_type == "fetch_object"
