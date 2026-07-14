# brain/knowledge/data_loader.py
"""知识库数据加载器

提供统一的接口加载和查询 data/ 目录下的知识库数据。
"""
import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

import yaml


class KnowledgeLoader:
    """知识库数据加载器"""

    def __init__(self, data_dir: Optional[str] = None):
        """初始化加载器

        Args:
            data_dir: 数据目录路径，默认为 brain/knowledge/data/
        """
        if data_dir is None:
            data_dir = Path(__file__).parent / "data"
        self.data_dir = Path(data_dir)

        # 缓存已加载的数据
        self._cache: Dict[str, Any] = {}

    def _load_yaml(self, filename: str) -> Dict[str, Any]:
        """加载 YAML 文件"""
        if filename in self._cache:
            return self._cache[filename]

        filepath = self.data_dir / filename
        if not filepath.exists():
            raise FileNotFoundError(f"知识库文件不存在: {filepath}")

        with open(filepath, "r", encoding="utf-8") as f:
            data = yaml.safe_load(f)

        self._cache[filename] = data
        return data

    def reload(self, filename: Optional[str] = None):
        """重新加载数据

        Args:
            filename: 指定文件名，None 表示清空所有缓存
        """
        if filename:
            self._cache.pop(filename, None)
        else:
            self._cache.clear()

    # ==================== 位置知识库 ====================

    def get_location(self, name: str) -> Optional[List[float]]:
        """查询位置坐标

        Args:
            name: 位置名称或别名

        Returns:
            [x, y] 坐标，未找到返回 None
        """
        data = self._load_yaml("locations.yaml")

        # 先查别名
        aliases = data.get("aliases", {})
        if name in aliases:
            name = aliases[name]

        # 查工位
        workstations = data.get("workstations", {})
        if name in workstations:
            return workstations[name].get("position")

        # 查区域
        areas = data.get("areas", {})
        if name in areas:
            return areas[name].get("position")

        # 查特殊位置
        special = data.get("special", {})
        if name in special:
            return special[name].get("position")

        return None

    def get_location_info(self, name: str) -> Optional[Dict[str, Any]]:
        """查询位置完整信息"""
        data = self._load_yaml("locations.yaml")

        aliases = data.get("aliases", {})
        if name in aliases:
            name = aliases[name]

        for category in ["workstations", "areas", "special"]:
            if name in data.get(category, {}):
                return data[category][name]

        return None

    def list_locations(self) -> List[str]:
        """列出所有位置名称"""
        data = self._load_yaml("locations.yaml")
        locations = []
        for category in ["workstations", "areas", "special"]:
            locations.extend(data.get(category, {}).keys())
        return locations

    # ==================== 物体知识库 ====================

    def get_object_height(self, name: str) -> Optional[float]:
        """查询物体高度 (米)"""
        obj = self._find_object(name)
        return obj.get("height") if obj else None

    def get_object_info(self, name: str) -> Optional[Dict[str, Any]]:
        """查询物体完整信息"""
        return self._find_object(name)

    def is_object_fragile(self, name: str) -> bool:
        """查询物体是否易碎"""
        obj = self._find_object(name)
        return obj.get("fragile", False) if obj else False

    def is_object_graspable(self, name: str) -> bool:
        """查询物体是否可抓取"""
        obj = self._find_object(name)
        return obj.get("graspable", True) if obj else True

    def _find_object(self, name: str) -> Optional[Dict[str, Any]]:
        """在物体库中查找物体"""
        data = self._load_yaml("objects.yaml")

        # 去除颜色前缀
        colors = data.get("colors", [])
        clean_name = name
        for color in colors:
            if name.startswith(color):
                clean_name = name[len(color):].strip()
                break

        # 在各分类中查找
        for category in ["containers", "office", "boxes", "food"]:
            for obj_name, obj_data in data.get(category, {}).items():
                if obj_name == clean_name:
                    return obj_data
                # 检查同义词
                synonyms = obj_data.get("synonyms", [])
                if clean_name in synonyms:
                    return obj_data

        # 返回默认值
        return data.get("defaults", {}).get("unknown_object")

    # ==================== 抓取策略知识库 ====================

    def get_grasp_policy(self, object_name: str) -> str:
        """根据物体名称获取抓取策略 ID"""
        data = self._load_yaml("grasp_policies.yaml")

        # 先查别名
        aliases = data.get("aliases", {})

        # 去除颜色前缀
        objects_data = self._load_yaml("objects.yaml")
        colors = objects_data.get("colors", [])
        clean_name = object_name
        for color in colors:
            if object_name.startswith(color):
                clean_name = object_name[len(color):].strip()
                break

        if clean_name in aliases:
            return aliases[clean_name]

        # 返回默认策略
        return "default_grasp_v1"

    def get_grasp_policy_config(self, policy_id: str) -> Optional[Dict[str, Any]]:
        """获取抓取策略完整配置"""
        data = self._load_yaml("grasp_policies.yaml")

        # 在各分类中查找
        for category in ["container_policies", "office_policies",
                         "box_policies", "food_policies"]:
            policies = data.get(category, {})
            if policy_id in policies:
                return policies[policy_id]

        # 检查默认策略
        if policy_id == "default_grasp_v1":
            return data.get("default_policy")

        return None

    # ==================== 语音模板知识库 ====================

    def get_speech_template(self, template_id: str) -> Optional[str]:
        """获取语音模板文本"""
        template = self.get_speech_template_info(template_id)
        return template.get("text") if template else None

    def get_speech_template_info(self, template_id: str) -> Optional[Dict[str, Any]]:
        """获取语音模板完整信息"""
        data = self._load_yaml("speech_templates.yaml")

        # 在各分类中查找
        for category in ["delivery", "notification", "greeting",
                         "confirmation", "error", "safety"]:
            templates = data.get(category, {})
            if template_id in templates:
                return templates[template_id]

        return None

    def list_speech_templates(self, category: Optional[str] = None) -> List[str]:
        """列出语音模板 ID"""
        data = self._load_yaml("speech_templates.yaml")

        if category:
            return list(data.get(category, {}).keys())

        templates = []
        for cat in ["delivery", "notification", "greeting",
                    "confirmation", "error", "safety"]:
            templates.extend(data.get(cat, {}).keys())
        return templates

    # ==================== 开关知识库 ====================

    def get_switch(self, name: str) -> Optional[Dict[str, Any]]:
        """查询开关信息"""
        data = self._load_yaml("switches.yaml")

        # 先查别名
        aliases = data.get("aliases", {})
        switch_id = aliases.get(name, name)

        # 在各分类中查找
        for category in ["lights", "air_conditioners"]:
            switches = data.get(category, {})
            for sw_name, sw_data in switches.items():
                if sw_data.get("id") == switch_id or sw_name == name:
                    return sw_data

        return None

    def get_switch_position(self, name: str) -> Optional[List[float]]:
        """查询开关位置"""
        switch = self.get_switch(name)
        return switch.get("position") if switch else None

    # ==================== VLM Prompt 知识库 ====================

    def get_vlm_prompt(self, prompt_id: str) -> Optional[Dict[str, Any]]:
        """获取 VLM prompt 配置"""
        data = self._load_yaml("vlm_prompts.yaml")
        return data.get(prompt_id)

    def get_vlm_prompt_for_successor(self, successor: str) -> str:
        """根据后续 skill 获取 VLM prompt ID"""
        data = self._load_yaml("vlm_prompts.yaml")
        rules = data.get("selection_rules", {})
        mapping = rules.get("successor_mapping", {})
        return mapping.get(successor, mapping.get("default", "locate_generic"))

    def build_vlm_config(
        self,
        entity: str,
        successor_context: str = "grasp",
        **overrides
    ) -> Dict[str, Any]:
        """构建完整的 VLM 配置

        Args:
            entity: 目标实体
            successor_context: 后续 skill 类型
            **overrides: 覆盖默认参数

        Returns:
            VLM 配置字典
        """
        prompt_id = self.get_vlm_prompt_for_successor(successor_context)
        prompt_config = self.get_vlm_prompt(prompt_id)

        if not prompt_config:
            prompt_config = self.get_vlm_prompt("locate_generic")

        config = {
            "prompt_template": prompt_id,
            "entity": entity,
            **prompt_config.get("default_params", {}),
            **overrides,
        }

        return config


# 全局单例
_loader: Optional[KnowledgeLoader] = None


def get_knowledge_loader() -> KnowledgeLoader:
    """获取全局知识库加载器"""
    global _loader
    if _loader is None:
        _loader = KnowledgeLoader()
    return _loader
