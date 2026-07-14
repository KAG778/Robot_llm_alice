"""场景共享 helper：intent JSON 契约校验、降级推断、节点 shared 构造。"""
from __future__ import annotations

import json
from typing import Any, Dict, Optional, Tuple


def check_intent_json(
    raw_content: Optional[str],
    expected_type: str,
    expected_object: Optional[str],
) -> Tuple[bool, str, Optional[str], Optional[str]]:
    """校验 intent_extractor 的 LLM 输出契约。返回 (ok, reason, got_type, got_object)。"""
    if not raw_content:
        return False, "empty_content", None, None
    try:
        data = json.loads(raw_content.strip())
    except Exception as e:
        return False, f"json_parse_error:{e}", None, None
    intents = data.get("intents")
    if not isinstance(intents, list) or not intents:
        return False, "no_intents", None, None
    first = intents[0]
    got_type = first.get("type")
    if got_type != expected_type:
        return False, f"type_mismatch:{got_type}!={expected_type}", got_type, None
    got_obj = first.get("object")
    if expected_type == "fetch_deliver":
        if not got_obj:
            return False, "missing_object", got_type, None
        if expected_object and expected_object not in str(got_obj):
            return False, f"object_mismatch:{got_obj}", got_type, got_obj
    return True, "", got_type, got_obj


def infer_degraded_a(contract_ok: bool, status: str) -> Optional[str]:
    """契约不合法但端到端仍 executed/awaiting → 推断走了 keyword fallback。"""
    if not contract_ok and status in ("executed", "awaiting_confirmation"):
        return "keyword_fallback"
    return None


def make_conv_shared(
    llm,
    conv_buffer,
    user_input: str,
    scenario: str = "home",
    mcp_pool=None,
) -> Dict[str, Any]:
    """构造 conv 节点 prep 所需的 shared。"""
    return {
        "conv_user_input": user_input,
        "conv_buffer": conv_buffer,
        "conv_scenario": scenario,
        "ports": {"llm": llm, "mcp": mcp_pool},
    }
