# brain/knowledge/query_impl.py
"""知识库查询接口实现

实现 KnowledgeQueryPort，整合精确查询和模糊查询。
"""
from typing import Any, Dict, List, Optional, Union

from .data_loader import KnowledgeLoader, get_knowledge_loader
from .query_port import KnowledgeQueryPort, QueryDomain, QueryResult
from .rag_ports import RagHit, RagPort
from .rag_stub import (
    InMemoryOntologyRag,
    InMemorySafetyRag,
    InMemorySemanticRag,
    InMemorySopRag,
    _InMemoryDoc,
)


class KnowledgeQueryService(KnowledgeQueryPort):
    """知识库查询服务实现

    整合 KnowledgeLoader (精确查询) 和 RagPort (模糊查询)
    """

    def __init__(
        self,
        loader: Optional[KnowledgeLoader] = None,
        rag_ports: Optional[Dict[str, RagPort]] = None,
    ):
        self._loader = loader or get_knowledge_loader()
        self._rag_ports = rag_ports or {}
        self._domain_rag_cache: Dict[str, RagPort] = {}

    # ==================== 精确查询 ====================

    def query_exact(
        self,
        domain: Union[QueryDomain, str],
        key: str,
        field: Optional[str] = None,
    ) -> QueryResult:
        """精确查询"""
        domain_str = domain.value if isinstance(domain, QueryDomain) else domain

        try:
            result = self._dispatch_exact_query(domain_str, key, field)
            if result is not None:
                return QueryResult(success=True, value=result, source="exact")
            return QueryResult(
                success=False,
                error=f"未找到 {domain_str}/{key}",
                source="exact",
            )
        except Exception as e:
            return QueryResult(success=False, error=str(e), source="exact")

    def _dispatch_exact_query(
        self,
        domain: str,
        key: str,
        field: Optional[str],
    ) -> Any:
        """分发精确查询到对应的 loader 方法"""

        if domain == QueryDomain.LOCATION.value:
            if field == "position" or field is None:
                return self._loader.get_location(key)
            info = self._loader.get_location_info(key)
            return info.get(field) if info else None

        elif domain == QueryDomain.OBJECT.value:
            if field == "height":
                return self._loader.get_object_height(key)
            elif field == "fragile":
                return self._loader.is_object_fragile(key)
            elif field == "graspable":
                return self._loader.is_object_graspable(key)
            else:
                return self._loader.get_object_info(key)

        elif domain == QueryDomain.GRASP_POLICY.value:
            if field == "policy_id" or field is None:
                return self._loader.get_grasp_policy(key)
            policy_id = self._loader.get_grasp_policy(key)
            config = self._loader.get_grasp_policy_config(policy_id)
            return config.get(field) if config else None

        elif domain == QueryDomain.SPEECH.value:
            if field == "text" or field is None:
                return self._loader.get_speech_template(key)
            return self._loader.get_speech_template_info(key)

        elif domain == QueryDomain.SWITCH.value:
            if field == "position":
                return self._loader.get_switch_position(key)
            return self._loader.get_switch(key)

        elif domain == QueryDomain.VLM.value:
            return self._loader.get_vlm_prompt(key)

        return None

    # ==================== 模糊查询 ====================

    def query_fuzzy(
        self,
        domain: Union[QueryDomain, str],
        query: str,
        k: int = 5,
    ) -> List[RagHit]:
        """模糊/语义查询"""
        domain_str = domain.value if isinstance(domain, QueryDomain) else domain

        rag = self._get_or_create_rag(domain_str)
        if rag is None:
            return []

        return rag.search(query, k)

    def _get_or_create_rag(self, domain: str) -> Optional[RagPort]:
        """获取或创建域对应的 RAG 实例"""
        # 优先使用注入的 rag_ports
        if domain in self._rag_ports:
            return self._rag_ports[domain]

        # 检查缓存
        if domain in self._domain_rag_cache:
            return self._domain_rag_cache[domain]

        # 创建基于 YAML 数据的 InMemory RAG
        rag = self._build_rag_from_yaml(domain)
        if rag:
            self._domain_rag_cache[domain] = rag
        return rag

    def _build_rag_from_yaml(self, domain: str) -> Optional[RagPort]:
        """从 YAML 数据构建 InMemory RAG"""
        docs = self._load_docs_for_domain(domain)
        if not docs:
            return None

        # 使用 SemanticRag 作为通用实现
        return InMemorySemanticRag(docs)

    def _load_docs_for_domain(self, domain: str) -> List[_InMemoryDoc]:
        """加载域对应的文档"""
        docs = []

        if domain == QueryDomain.LOCATION.value:
            docs = self._load_location_docs()
        elif domain == QueryDomain.OBJECT.value:
            docs = self._load_object_docs()
        elif domain == QueryDomain.GRASP_POLICY.value:
            docs = self._load_grasp_policy_docs()
        elif domain == QueryDomain.SPEECH.value:
            docs = self._load_speech_docs()
        elif domain == QueryDomain.SWITCH.value:
            docs = self._load_switch_docs()
        elif domain == QueryDomain.VLM.value:
            docs = self._load_vlm_docs()

        return docs

    def _load_location_docs(self) -> List[_InMemoryDoc]:
        """加载位置文档"""
        docs = []
        try:
            data = self._loader._load_yaml("locations.yaml")
            for category in ["workstations", "areas", "special"]:
                for name, info in data.get(category, {}).items():
                    text = f"{name}"
                    if info.get("description"):
                        text += f" {info['description']}"
                    docs.append(_InMemoryDoc(
                        doc_id=f"LOC_{name}",
                        text=text,
                        metadata={"category": category, "name": name, **info},
                    ))
            # 添加别名
            for alias, target in data.get("aliases", {}).items():
                docs.append(_InMemoryDoc(
                    doc_id=f"LOC_ALIAS_{alias}",
                    text=f"{alias} {target}",
                    metadata={"alias": alias, "target": target},
                ))
        except Exception:
            pass
        return docs

    def _load_object_docs(self) -> List[_InMemoryDoc]:
        """加载物体文档"""
        docs = []
        try:
            data = self._loader._load_yaml("objects.yaml")
            for category in ["containers", "office", "boxes", "food"]:
                for name, info in data.get(category, {}).items():
                    text = name
                    synonyms = info.get("synonyms", [])
                    if synonyms:
                        text += " " + " ".join(synonyms)
                    docs.append(_InMemoryDoc(
                        doc_id=f"OBJ_{name}",
                        text=text,
                        metadata={"category": category, "name": name, **info},
                    ))
        except Exception:
            pass
        return docs

    def _load_grasp_policy_docs(self) -> List[_InMemoryDoc]:
        """加载抓取策略文档"""
        docs = []
        try:
            data = self._loader._load_yaml("grasp_policies.yaml")
            for category in ["container_policies", "office_policies",
                             "box_policies", "food_policies"]:
                for policy_id, info in data.get(category, {}).items():
                    text = f"{policy_id}"
                    if info.get("description"):
                        text += f" {info['description']}"
                    docs.append(_InMemoryDoc(
                        doc_id=f"GRASP_{policy_id}",
                        text=text,
                        metadata={"policy_id": policy_id, **info},
                    ))
        except Exception:
            pass
        return docs

    def _load_speech_docs(self) -> List[_InMemoryDoc]:
        """加载语音模板文档"""
        docs = []
        try:
            data = self._loader._load_yaml("speech_templates.yaml")
            for category in ["delivery", "notification", "greeting",
                             "confirmation", "error", "safety"]:
                for template_id, info in data.get(category, {}).items():
                    text = f"{template_id}"
                    if info.get("text"):
                        text += f" {info['text']}"
                    docs.append(_InMemoryDoc(
                        doc_id=f"SPEECH_{template_id}",
                        text=text,
                        metadata={"template_id": template_id, "category": category, **info},
                    ))
        except Exception:
            pass
        return docs

    def _load_switch_docs(self) -> List[_InMemoryDoc]:
        """加载开关文档"""
        docs = []
        try:
            data = self._loader._load_yaml("switches.yaml")
            for category in ["lights", "air_conditioners"]:
                for name, info in data.get(category, {}).items():
                    text = f"{name}"
                    if info.get("id"):
                        text += f" {info['id']}"
                    docs.append(_InMemoryDoc(
                        doc_id=f"SWITCH_{name}",
                        text=text,
                        metadata={"name": name, "category": category, **info},
                    ))
        except Exception:
            pass
        return docs

    def _load_vlm_docs(self) -> List[_InMemoryDoc]:
        """加载 VLM prompt 文档"""
        docs = []
        try:
            data = self._loader._load_yaml("vlm_prompts.yaml")
            for prompt_id, info in data.items():
                if prompt_id == "selection_rules":
                    continue
                text = f"{prompt_id}"
                if isinstance(info, dict) and info.get("description"):
                    text += f" {info['description']}"
                docs.append(_InMemoryDoc(
                    doc_id=f"VLM_{prompt_id}",
                    text=text,
                    metadata={"prompt_id": prompt_id, **(info if isinstance(info, dict) else {})},
                ))
        except Exception:
            pass
        return docs


# ==================== 便捷方法 ====================

# 全局单例
_query_service: Optional[KnowledgeQueryService] = None


def get_knowledge_query_service() -> KnowledgeQueryService:
    """获取全局知识库查询服务"""
    global _query_service
    if _query_service is None:
        _query_service = KnowledgeQueryService()
    return _query_service


def query_exact(
    domain: Union[QueryDomain, str],
    key: str,
    field: Optional[str] = None,
) -> QueryResult:
    """便捷方法：精确查询"""
    return get_knowledge_query_service().query_exact(domain, key, field)


def query_fuzzy(
    domain: Union[QueryDomain, str],
    query: str,
    k: int = 5,
) -> List[RagHit]:
    """便捷方法：模糊查询"""
    return get_knowledge_query_service().query_fuzzy(domain, query, k)
