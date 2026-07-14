# brain/knowledge/query_port.py
"""知识库统一查询接口

提供精确查询和模糊查询两种模式：
- 精确查询：通过 KnowledgeLoader 直接查询 YAML 数据
- 模糊查询：通过 RagPort 进行语义搜索
"""
from abc import ABC, abstractmethod
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Union

from .data_loader import KnowledgeLoader, get_knowledge_loader
from .rag_ports import RagHit, RagPort


class QueryDomain(str, Enum):
    """查询域"""
    LOCATION = "location"
    OBJECT = "object"
    GRASP_POLICY = "grasp_policy"
    SPEECH = "speech"
    SWITCH = "switch"
    VLM = "vlm"


@dataclass
class QueryResult:
    """查询结果"""
    success: bool
    value: Any = None
    error: Optional[str] = None
    source: str = "unknown"  # "exact" or "fuzzy"


class KnowledgeQueryPort(ABC):
    """知识库查询接口 (抽象基类)"""

    @abstractmethod
    def query_exact(
        self,
        domain: Union[QueryDomain, str],
        key: str,
        field: Optional[str] = None,
    ) -> QueryResult:
        """精确查询

        Args:
            domain: 查询域 (location, object, grasp_policy, etc.)
            key: 查询键 (实体名称、模板ID等)
            field: 可选的字段名 (如 "height", "position")

        Returns:
            QueryResult 包含查询结果
        """
        raise NotImplementedError

    @abstractmethod
    def query_fuzzy(
        self,
        domain: Union[QueryDomain, str],
        query: str,
        k: int = 5,
    ) -> List[RagHit]:
        """模糊/语义查询

        Args:
            domain: 查询域
            query: 查询文本
            k: 返回结果数量

        Returns:
            RagHit 列表
        """
        raise NotImplementedError
