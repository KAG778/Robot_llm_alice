"""测试配置加载器"""
import pytest
import tempfile
from pathlib import Path


@pytest.fixture
def temp_config_dir():
    """创建临时配置目录"""
    with tempfile.TemporaryDirectory() as tmpdir:
        config_dir = Path(tmpdir)

        # 创建 prompts 目录和文件
        prompts_dir = config_dir / "prompts"
        prompts_dir.mkdir()
        (prompts_dir / "intent_refiner.yaml").write_text(
            "prompt: 'You are an intent parser'\n"
            "version: '1.0'\n"
        )

        # 创建 entities 目录和文件
        entities_dir = config_dir / "entities"
        entities_dir.mkdir()
        (entities_dir / "objects.yaml").write_text(
            "objects:\n"
            "  - pattern: '盒子'\n"
            "    canonical: box\n"
        )

        # 创建 intents 目录和文件
        intents_dir = config_dir / "intents"
        intents_dir.mkdir()
        (intents_dir / "intent_mapping.yaml").write_text(
            "predicate_intent_map:\n"
            "  拿: fetch_object\n"
            "  放: release_object\n"
        )

        yield config_dir


def test_config_loader_load_yaml(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    data = loader.load_yaml("prompts/intent_refiner.yaml")

    assert data["prompt"] == "You are an intent parser"
    assert data["version"] == "1.0"


def test_config_loader_caches_yaml(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    data1 = loader.load_yaml("prompts/intent_refiner.yaml")
    data2 = loader.load_yaml("prompts/intent_refiner.yaml")

    assert data1 is data2  # Same object from cache


def test_config_loader_load_prompt(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    prompt = loader.load_prompt("intent_refiner")

    assert prompt == "You are an intent parser"


def test_config_loader_load_entities(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    entities = loader.load_entities("objects")

    assert "objects" in entities
    assert entities["objects"][0]["canonical"] == "box"


def test_config_loader_load_intent_mapping(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    mapping = loader.load_intent_mapping()

    assert mapping["拿"] == "fetch_object"
    assert mapping["放"] == "release_object"


def test_config_loader_raises_on_missing_file(temp_config_dir):
    from brain.config.loader import ConfigLoader

    loader = ConfigLoader(temp_config_dir)
    with pytest.raises(FileNotFoundError):
        loader.load_yaml("nonexistent.yaml")
