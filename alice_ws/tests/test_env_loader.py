import os

from brain.config.env import load_dotenv


def test_load_dotenv(tmp_path):
    p = tmp_path / ".env"
    p.write_text(
        "\n".join(
            [
                "# comment",
                "DASHSCOPE_API_KEY=sk_test",
                'QWEN_MODEL="qwen3-max"',
                "EMPTY=",
                "",
            ]
        ),
        encoding="utf-8",
    )

    os.environ.pop("DASHSCOPE_API_KEY", None)
    os.environ.pop("QWEN_MODEL", None)

    loaded = load_dotenv(str(p))
    assert loaded["DASHSCOPE_API_KEY"] == "sk_test"
    assert loaded["QWEN_MODEL"] == "qwen3-max"
    assert os.environ["DASHSCOPE_API_KEY"] == "sk_test"
    assert os.environ["QWEN_MODEL"] == "qwen3-max"

