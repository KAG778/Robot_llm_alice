"""统一配置加载器"""
from pathlib import Path
from typing import Dict, Any, Optional, Type, TypeVar
import yaml
from pydantic import BaseModel


T = TypeVar('T', bound=BaseModel)


class ConfigLoader:
    """统一配置加载器"""

    def __init__(self, config_dir: Optional[Path] = None):
        if config_dir is None:
            config_dir = Path(__file__).parent
        self.config_dir = config_dir
        self._cache: Dict[str, Any] = {}

    def load_yaml(self, relative_path: str) -> Dict[str, Any]:
        """加载 YAML 配置文件"""
        if relative_path in self._cache:
            return self._cache[relative_path]

        full_path = self.config_dir / relative_path
        if not full_path.exists():
            raise FileNotFoundError(f"Config file not found: {full_path}")

        with open(full_path, 'r', encoding='utf-8') as f:
            data = yaml.safe_load(f)

        self._cache[relative_path] = data
        return data

    def load_typed(self, relative_path: str, model: Type[T]) -> T:
        """加载 YAML 并验证为 Pydantic 模型"""
        data = self.load_yaml(relative_path)
        return model.model_validate(data)

    def load_prompt(self, name: str) -> str:
        """加载 Prompt 模板"""
        data = self.load_yaml(f"prompts/{name}.yaml")
        return data.get("prompt", "")

    def load_entities(self, category: str) -> Dict[str, Any]:
        """加载实体词表"""
        return self.load_yaml(f"entities/{category}.yaml")

    def load_intent_mapping(self) -> Dict[str, str]:
        """加载意图映射表"""
        data = self.load_yaml("intents/intent_mapping.yaml")
        return data.get("predicate_intent_map", {})

    def load_monitor_modes(self) -> Dict[int, Dict[str, Any]]:
        """加载监听模式配置"""
        data = self.load_yaml("monitor/monitor_modes.yaml")
        return {int(k): v for k, v in data.get("modes", {}).items()}


# 全局实例
_config_loader: Optional[ConfigLoader] = None


def get_config_loader() -> ConfigLoader:
    global _config_loader
    if _config_loader is None:
        _config_loader = ConfigLoader()
    return _config_loader
