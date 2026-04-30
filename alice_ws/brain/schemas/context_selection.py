# brain/schemas/context_selection.py
from __future__ import annotations
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, Field


class ContextSelection(BaseModel):
    """LLM 推理选择的上下文配置"""
    selected_rags: List[str] = Field(default_factory=list)
    selected_perceptions: List[str] = Field(default_factory=list)
    reasoning: str = ""


class AlignedEntity(BaseModel):
    """对齐后的实体"""
    raw_name: str
    world_id: Optional[str] = None
    position: Optional[List[float]] = None
    properties: Dict[str, Any] = Field(default_factory=dict)
    confidence: float = 0.0
    sources: List[str] = Field(default_factory=list)


class AlignedIntentSequence(BaseModel):
    """对齐后的意图序列 (旧版，保留兼容)"""
    intents: List["AbstractIntent"] = Field(default_factory=list)
    aligned_entities: Dict[str, AlignedEntity] = Field(default_factory=dict)
    context_selection: ContextSelection = Field(default_factory=ContextSelection)


class AlignedTaskDAG(BaseModel):
    """注入世界模型上下文后的 Task DAG"""
    dag: "TaskDAG"
    aligned_entities: Dict[str, AlignedEntity] = Field(default_factory=dict)
    context_selection: ContextSelection = Field(default_factory=ContextSelection)


from brain.schemas.abstract_intent import AbstractIntent
from brain.schemas.task_dag import TaskDAG
AlignedIntentSequence.model_rebuild()
AlignedTaskDAG.model_rebuild()
