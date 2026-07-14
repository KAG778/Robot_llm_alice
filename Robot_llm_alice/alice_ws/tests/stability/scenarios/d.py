"""场景 d：多轮对话 — classify 契约 + chitchat/qa + TTS 卫生 + 记忆。"""
from __future__ import annotations

import time
from typing import List, Optional

from brain.conversation.buffer import ConversationBuffer
from brain.nodes.conv.chitchat_node import ChitchatNode
from brain.nodes.conv.classify_node import ClassifyNode
from brain.nodes.conv.qa_node import QANode

from ..metrics import RoundRecord
from ..tts_hygiene import check_text
from ._common import make_conv_shared

# (node_kind, user_input, quality_keywords) — node_kind 同时作为该轮 call_site
DEFAULT_SCRIPT: List = [
    ("chitchat", "我叫小明", None),
    ("chitchat_memory", "我叫什么名字", ["小明"]),
    ("qa", "你是谁做的", ["浩海星空"]),
    ("chitchat", "今天天气真好", None),
    ("qa", "你会做饭吗", ["不会", "还不会"]),
]


def run(llm, sessions: int, turns: int, collector, *,
        mcp_pool=None, script_override=None) -> None:
    script = script_override or DEFAULT_SCRIPT
    r = 0
    for s_idx in range(sessions):
        buf = ConversationBuffer()
        sid = f"stab-d-{s_idx}"
        for t_idx in range(min(turns, len(script))):
            node_kind, user_input, kw = script[t_idx]
            shared = make_conv_shared(llm, buf, user_input, mcp_pool=mcp_pool)
            # 1) classify（契约）
            t0 = time.perf_counter()
            crec = RoundRecord(scenario="d", round=r, session_id=sid,
                               call_site="classify", instruction=user_input)
            try:
                cnode = ClassifyNode()
                intent, conf = cnode.exec(cnode.prep(shared))
                crec.contract_ok = intent in ("chitchat", "qa", "task")
                crec.status = intent
            except Exception as e:
                crec.exception = repr(e)
                intent, conf = "chitchat", 0.0
            finally:
                crec.elapsed_ms = (time.perf_counter() - t0) * 1000.0
                collector.record(crec)
            # 2) 节点回复
            t1 = time.perf_counter()
            nrec = RoundRecord(scenario="d", round=r, session_id=sid,
                               call_site=node_kind, instruction=user_input)
            buf.add("user", user_input)
            try:
                node = ChitchatNode() if intent == "chitchat" else QANode()
                reply = node.exec(node.prep(shared)) or ""
                buf.add("robot", reply)
                nrec.status = "ok"
                nrec.tts_texts = [reply]
                nrec.tts_violations = check_text(reply)
                if kw:
                    nrec.quality_ok = any(k in reply for k in kw)
            except Exception as e:
                nrec.exception = repr(e)
            finally:
                nrec.elapsed_ms = (time.perf_counter() - t1) * 1000.0
                collector.record(nrec)
            r += 1
