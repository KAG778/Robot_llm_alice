import json
import urllib.request
from unittest import mock

import pytest

from brain.llm.qwen_client import QwenChatClient, QwenConfig, QwenApiError
from brain.llm.ports import ChatMessage


class _FakeHttpResponse:
    def __init__(self, payload: dict):
        self._payload = payload

    def read(self):
        return json.dumps(self._payload).encode("utf-8")

    def __enter__(self):
        return self

    def __exit__(self, exc_type, exc, tb):
        return False


def test_qwen_client_parses_content():
    client = QwenChatClient(QwenConfig(api_key="test_key", model="qwen3-max", base_url="https://example.com"))
    payload = {"choices": [{"message": {"role": "assistant", "content": "hello"}}]}

    with mock.patch.object(urllib.request, "urlopen", return_value=_FakeHttpResponse(payload)) as m:
        res = client.chat([ChatMessage(role="user", content="hi")])
        assert res.content == "hello"
        assert res.raw["choices"][0]["message"]["content"] == "hello"

        # Ensure request is constructed (Authorization header present).
        req = m.call_args[0][0]
        assert req.headers.get("Authorization", "").startswith("Bearer ")


def test_qwen_client_missing_key():
    with pytest.raises(ValueError):
        QwenChatClient(QwenConfig(api_key=""))


def test_qwen_client_bad_response_shape():
    client = QwenChatClient(QwenConfig(api_key="test_key", base_url="https://example.com"))
    payload = {"unexpected": True}

    with mock.patch.object(urllib.request, "urlopen", return_value=_FakeHttpResponse(payload)):
        with pytest.raises(QwenApiError):
            client.chat([ChatMessage(role="user", content="hi")])

