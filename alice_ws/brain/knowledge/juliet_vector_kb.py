"""朱丽叶背景知识库的本地检索：bge 向量优先，缺模型时降级关键词匹配。"""
from __future__ import annotations

import pathlib
import threading
from typing import Any, Dict, List, Optional

import yaml

_DEFAULT_KB = pathlib.Path(__file__).resolve().parent / "juliet_kb.yaml"
_MODEL_NAME = "BAAI/bge-small-zh-v1.5"


def _scenario_ok(entry_scenario: str, current: str) -> bool:
    return entry_scenario == "all" or entry_scenario == current


class JulietVectorKB:
    def __init__(self, kb_path: Optional[str] = None,
                 model_name: str = _MODEL_NAME):
        path = pathlib.Path(kb_path) if kb_path else _DEFAULT_KB
        self.entries: List[Dict[str, Any]] = yaml.safe_load(
            path.read_text(encoding="utf-8")
        ) or []
        self.backend = "keyword"
        self._model = None
        self._mat = None
        if model_name != "__force_keyword__":
            self._try_load_vectors(model_name)

    def _try_load_vectors(self, model_name: str) -> None:
        try:
            from sentence_transformers import SentenceTransformer
            import numpy as np
            self._model = SentenceTransformer(model_name)
            corpus = [e["text"] + " " + " ".join(e.get("keywords", []))
                      for e in self.entries]
            mat = self._model.encode(corpus, normalize_embeddings=True)
            self._mat = np.asarray(mat, dtype="float32")
            self.backend = "vector"
        except Exception:
            self._model = None
            self._mat = None
            self.backend = "keyword"

    def search(self, query: str, k: int = 3,
               scenario: str = "home") -> List[Dict[str, Any]]:
        pool = [(i, e) for i, e in enumerate(self.entries)
                if _scenario_ok(e.get("scenario", "all"), scenario)]
        if not pool:
            return []
        if self.backend == "vector":
            scored = self._vector_scores(query, pool)
        else:
            scored = self._keyword_scores(query, pool)
        scored = [s for s in scored if s["score"] > 0.0]
        scored.sort(key=lambda s: s["score"], reverse=True)
        return scored[:k]

    def _vector_scores(self, query, pool):
        import numpy as np
        q = self._model.encode([query], normalize_embeddings=True)
        q = np.asarray(q, dtype="float32")[0]
        out = []
        for idx, e in pool:
            score = float(self._mat[idx] @ q)
            if score >= 0.35:   # 余弦阈值，过滤无关
                out.append({"text": e["text"], "section": e.get("section", ""),
                            "score": score})
        return out

    def _keyword_scores(self, query, pool):
        q = query.lower()
        out = []
        for _idx, e in pool:
            hits = sum(1 for kw in e.get("keywords", []) if kw.lower() in q)
            if hits:
                out.append({"text": e["text"], "section": e.get("section", ""),
                            "score": float(hits)})
        return out


_SINGLETON: Optional[JulietVectorKB] = None
_SINGLETON_LOCK = threading.Lock()


def get_juliet_kb() -> JulietVectorKB:
    global _SINGLETON
    if _SINGLETON is None:
        with _SINGLETON_LOCK:
            if _SINGLETON is None:
                _SINGLETON = JulietVectorKB()
    return _SINGLETON
