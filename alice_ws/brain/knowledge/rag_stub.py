from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, List, Optional

from .rag_ports import RagHit, SopRagPort, SafetyRagPort, OntologyRagPort, SemanticRagPort


@dataclass
class _InMemoryDoc:
    doc_id: str
    text: str
    metadata: Dict[str, Any]
    rule_id: Optional[str] = None


class _InMemoryRagBase:
    def __init__(self, docs: List[_InMemoryDoc]):
        self._docs = docs

    def search(self, query: str, k: int = 5) -> List[RagHit]:
        query_l = (query or "").lower()
        hits: List[RagHit] = []
        for d in self._docs:
            score = 1.0 if query_l and query_l in d.text.lower() else 0.0
            if score > 0.0 or not query_l:
                hits.append(
                    RagHit(
                        doc_id=d.doc_id,
                        score=score,
                        text=d.text,
                        metadata=d.metadata,
                        rule_id=d.rule_id,
                    )
                )
        hits.sort(key=lambda h: h.score, reverse=True)
        return hits[:k]


class InMemorySopRag(_InMemoryRagBase, SopRagPort):
    pass


class InMemorySafetyRag(_InMemoryRagBase, SafetyRagPort):
    pass


class InMemoryOntologyRag(_InMemoryRagBase, OntologyRagPort):
    pass


class InMemorySemanticRag(_InMemoryRagBase, SemanticRagPort):
    pass


def create_default_stub_rags():
    sop_docs = [
        _InMemoryDoc(doc_id="SOP_OPEN_DOOR", text="intent:open_door -> MOVE_TO door; OPEN_DOOR", metadata={"type": "sop"}),
        _InMemoryDoc(doc_id="SOP_FETCH_OBJECT", text="intent:fetch_object -> MOVE_TO target; GRASP; DELIVER", metadata={"type": "sop"}),
    ]
    safety_docs = [
        _InMemoryDoc(doc_id="SAFETY_DENY_ALL", text="intent:DENY_ALL", metadata={"type": "safety"}, rule_id="DENY_ALL"),
    ]
    ontology_docs = [
        _InMemoryDoc(doc_id="ONT_GLASS_FRAGILE", text="glass is fragile", metadata={"type": "ontology"}),
    ]
    semantic_docs = [
        _InMemoryDoc(doc_id="SEM_COLOR_OBJECT", text="红色/蓝色/... + 盒子/瓶子/杯子", metadata={"type": "semantic"}),
    ]

    return {
        "sop_rag": InMemorySopRag(sop_docs),
        "safety_rag": InMemorySafetyRag(safety_docs),
        "ontology_rag": InMemoryOntologyRag(ontology_docs),
        "semantic_rag": InMemorySemanticRag(semantic_docs),
    }
