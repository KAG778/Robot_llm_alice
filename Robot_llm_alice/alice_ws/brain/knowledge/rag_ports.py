from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any, Dict, List, Optional


@dataclass(frozen=True)
class RagHit:
    doc_id: str
    score: float
    text: str
    metadata: Dict[str, Any]
    rule_id: Optional[str] = None


class RagPort(ABC):
    @abstractmethod
    def search(self, query: str, k: int = 5) -> List[RagHit]:
        raise NotImplementedError


class SopRagPort(RagPort, ABC):
    pass


class SafetyRagPort(RagPort, ABC):
    pass


class OntologyRagPort(RagPort, ABC):
    pass


class SemanticRagPort(RagPort, ABC):
    pass

