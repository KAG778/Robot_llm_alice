"""TTS 卫生检查：单句 ≤20 字、无 Markdown、无 <think>。"""
from __future__ import annotations

import re
from typing import List, Sequence

OVER_20 = "over_20chars"
MARKDOWN = "markdown"
THINK_TAG = "think_tag"

# 按中英文句末/句中标点切分，每段视为一个"单句"
_CLAUSE_SPLIT = re.compile(r"[。.！!？?，,；;]")
_MAX_CHARS = 20

# Markdown 特征（标题/粗体/斜体/行内代码/列表标记/链接）
_MD_PATTERNS = [
    re.compile(r"^\s*#{1,6}\s", re.MULTILINE),     # 标题
    re.compile(r"\*{1,2}[^*]+\*{1,2}"),            # **粗体** / *斜体*
    re.compile(r"_{1,2}[^_]+_{1,2}"),              # __粗体__ / _斜体_
    re.compile(r"`[^`]+`"),                        # 行内代码
    re.compile(r"^\s*[-*]\s", re.MULTILINE),       # 无序列表
    re.compile(r"^\s*\d+\.\s", re.MULTILINE),      # 有序列表
    re.compile(r"\[[^\]]+\]\([^)]+\)"),            # 链接 [t](u)
]
_THINK_RE = re.compile(r"<think>", re.IGNORECASE)


def check_text(text: str) -> List[str]:
    violations: List[str] = []
    if not text:
        return violations
    if _THINK_RE.search(text):
        violations.append(THINK_TAG)
    if any(p.search(text) for p in _MD_PATTERNS):
        violations.append(MARKDOWN)
    clauses = [c for c in _CLAUSE_SPLIT.split(text) if c.strip()]
    if any(len(c.strip()) > _MAX_CHARS for c in clauses):
        violations.append(OVER_20)
    return violations


def check_many(texts: Sequence[str]) -> List[str]:
    out: List[str] = []
    for t in texts:
        for v in check_text(t):
            if v not in out:
                out.append(v)
    return out
