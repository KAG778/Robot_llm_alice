# brain/config/rag_library.py
"""RAG 知识库配置，供 LLM 推理选择"""

RAG_LIBRARY = {
    "semantic_rag": {
        "description": "语义知识库，用于同义词匹配和实体语义理解",
        "use_when": "需要理解物体名称的同义词、近义词，或进行语义匹配",
        "port_key": "semantic_rag"
    },
    "ontology_rag": {
        "description": "本体知识库，包含物体属性(易碎/重量/尺寸等)",
        "use_when": "需要了解物体的物理属性，如是否易碎、重量限制等",
        "port_key": "ontology_rag"
    },
    "sop_rag": {
        "description": "标准操作流程库，包含任务执行模板",
        "use_when": "需要查询标准操作流程或任务执行步骤",
        "port_key": "sop_rag"
    },
    "safety_rag": {
        "description": "安全规则库，包含危险动作和禁止操作",
        "use_when": "需要检查操作是否安全，或查询安全约束",
        "port_key": "safety_rag"
    }
}


def get_rag_library_prompt() -> str:
    """生成供 LLM 选择的 RAG 库描述"""
    lines = ["可用的 RAG 知识库:"]
    for name, cfg in RAG_LIBRARY.items():
        lines.append(f"- {name}: {cfg['description']} (使用场景: {cfg['use_when']})")
    return "\n".join(lines)
