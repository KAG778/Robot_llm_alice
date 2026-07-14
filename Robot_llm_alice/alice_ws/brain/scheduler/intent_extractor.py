from __future__ import annotations

import json
import re
from typing import List, Optional

from brain.llm.ports import ChatMessage, LlmPort
from brain.scheduler.intent_schema import (
    IntentPlan, ScriptIntent, ScriptIntentType,
)

# 关键词
_PATROL_KW = ["巡检", "巡逻", "查岗", "巡视", "排查"]
_FETCH_KW = ["拿", "取", "递", "抓", "拿来", "拿过来", "送来", "给我"]
# 子句切分符
_SPLIT_RE = re.compile(r"[，,。.；;]|然后|接着|之后|再|先")
# 物体名抽取：动词后的名词片段（支持"拿衣服"、"把篮子拿过来"两种语序）
_FETCH_OBJ_RE_AFTER = re.compile(
    r"(?:拿|取|递|抓|送|给我)\s*(?:一下|一个|下|个)?\s*([一-龥A-Za-z0-9]{1,6})"
)
_FETCH_OBJ_RE_BEFORE = re.compile(
    r"(?:把|帮我把)\s*([一-龥A-Za-z0-9]{1,6})\s*(?:拿来|拿过来|拿走|拿|取来|取|递过来|递|抓|送来|给我)"
)

LLM_SYSTEM_PROMPT = (
    "你是机器人上层调度的意图抽取器。把用户指令拆解为【有序意图列表】"
    "（注意：是意图，不是底层动作）。每个意图只能归为以下三类之一：\n"
    "- patrol: 自动巡检/巡逻/查岗类。\n"
    "- fetch_deliver: 抓取某物体并递送回来；必须给出 object（物体名称）。\n"
    "- unsupported: 其余一切无法归入上两类的动作（如导航、开关门、放置、清洁等）。\n"
    '仅输出 JSON：{"intents":[{"type":"patrol|fetch_deliver|unsupported",'
    '"object":"<仅 fetch_deliver 需要>","raw":"<原文片段>"}]}。'
    "保持用户语序，不要输出其它文字。"
)


def extract_intents(instruction: str, llm: Optional[LlmPort]) -> IntentPlan:
    """把指令解析为有序意图列表。优先 LLM，失败/无 LLM 回退关键词。"""
    instruction = (instruction or "").strip()
    if not instruction:
        return IntentPlan(raw_input=instruction, intents=[])

    if isinstance(llm, LlmPort):
        plan = _llm_extract(instruction, llm)
        if plan is not None:
            return plan

    return _fallback_extract(instruction)


def _llm_extract(instruction: str, llm: LlmPort) -> Optional[IntentPlan]:
    try:
        res = llm.chat(
            [
                ChatMessage(role="system", content=LLM_SYSTEM_PROMPT),
                ChatMessage(role="user", content=f"指令：{instruction}"),
            ],
            temperature=0.1,
        )
        data = json.loads((res.content or "").strip())
        intents: List[ScriptIntent] = []
        for seq, item in enumerate(data.get("intents", [])):
            try:
                itype = ScriptIntentType(item.get("type", "unsupported"))
            except ValueError:
                itype = ScriptIntentType.UNSUPPORTED
            args = {}
            if itype == ScriptIntentType.FETCH_DELIVER and item.get("object"):
                args["object"] = str(item["object"]).strip()
            intents.append(ScriptIntent(
                seq=seq, type=itype, args=args, raw=str(item.get("raw", "")),
            ))
        return IntentPlan(raw_input=instruction, intents=intents)
    except Exception:
        return None


def _fallback_extract(instruction: str) -> IntentPlan:
    clauses = [c.strip() for c in _SPLIT_RE.split(instruction) if c and c.strip()]
    if not clauses:
        clauses = [instruction]

    intents: List[ScriptIntent] = []
    for clause in clauses:
        itype = ScriptIntentType.UNSUPPORTED
        args = {}
        if any(kw in clause for kw in _PATROL_KW):
            itype = ScriptIntentType.PATROL
        elif any(kw in clause for kw in _FETCH_KW):
            itype = ScriptIntentType.FETCH_DELIVER
            m = _FETCH_OBJ_RE_BEFORE.search(clause)
            if not m:
                m = _FETCH_OBJ_RE_AFTER.search(clause)
            if m and m.group(1):
                args["object"] = m.group(1)
        intents.append(ScriptIntent(
            seq=len(intents), type=itype, args=args, raw=clause,
        ))
    return IntentPlan(raw_input=instruction, intents=intents)
