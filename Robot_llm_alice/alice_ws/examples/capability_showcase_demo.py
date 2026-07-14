#!/usr/bin/env python
"""朱丽叶(Juliet)能力可视化演示 — 终端版

面向领导/客户的现场演示脚本。复用 brain.integration.run_real 的可视化风格
(_banner / _box / _step / _kv …),覆盖四类能力:

  1. 自由对话 (chitchat)   — 人设对话
  2. MCP 知识问答 (qa)     — 本地朱丽叶知识库检索 (knowledge_query 后端)
  3. 脚本调用 (task)       — 意图抽取 → 固定脚本执行 (巡检 / 取送物)
  4. 多轮对话 (multi-turn) — 一段对话里三种能力切换 + 上下文记忆

混合自动探测:检测到 Qwen LLM / MCP 在线就走真实调用;缺失则自动降级到
确定性输出并在屏幕上标注 [模拟]。脚本调用与本地知识库检索即使离线也是真实的。

运行:
  python examples/capability_showcase_demo.py          # 交互菜单 + 回车推进 (现场演示)
  python examples/capability_showcase_demo.py --auto    # 不等回车、从头跑到尾 (录屏 / 冒烟)
"""
from __future__ import annotations

import contextlib
import os
import sys
import pathlib

# ── 路径装配:alice_ws 根 + 本地 PocketFlow ──────────────────────────────
_ALICE = pathlib.Path(__file__).resolve().parent.parent
for _p in (str(_ALICE), str(_ALICE / "PocketFlow")):
    if _p not in sys.path:
        sys.path.insert(0, _p)

# 复用现有终端可视化风格
from brain.integration.run_real import (
    _C, _banner, _step, _kv, _ok, _fail, _warn, _info, _box, _get_mcp_pool,
)
from brain.config.env import load_dotenv, get_scenario
from brain.conversation.buffer import ConversationBuffer


# ═══════════════════════════════════════════════════════════════════════════
# 环境探测
# ═══════════════════════════════════════════════════════════════════════════

class DemoEnv:
    """一次演示的运行环境:LLM 是否在线、MCP 是否连上、当前场景。"""

    def __init__(self, llm, mcp_connected: bool, scenario: str):
        self.llm = llm
        self.llm_live = llm is not None
        self.mcp_connected = mcp_connected
        self.scenario = scenario


def _probe_llm():
    """尝试构造并轻探一次 Qwen LLM;不可用返回 None(走模拟)。"""
    try:
        from brain.llm.qwen_client import QwenChatClient
        from brain.llm.ports import ChatMessage
        llm = QwenChatClient.from_env()
        result = llm.chat([ChatMessage(role="user", content="你好")], temperature=0.0)
        if result is not None and result.content:
            return llm
    except Exception:
        return None
    return None


def detect_env() -> DemoEnv:
    """自检并打印环境盒子。"""
    _info("正在检测 LLM 连接(可能需要几秒)...")
    llm = _probe_llm()

    mcp_connected = False
    try:
        # 首次建池会尝试连接外部 MCP server,未启动时会打印连接异常 —
        # 演示时静默这些噪声,只保留我们自己的自检结论。
        with open(os.devnull, "w") as _dn, \
                contextlib.redirect_stdout(_dn), contextlib.redirect_stderr(_dn):
            pool = _get_mcp_pool()
            mcp_connected = bool(pool and pool.any_server_connected())
    except Exception:
        mcp_connected = False

    scenario = get_scenario()

    def tag(live: bool) -> str:
        return f"{_C.G}✓ 实时{_C.END}" if live else f"{_C.Y}● 模拟{_C.END}"

    _box("环境自检", [
        f"LLM (Qwen):     {tag(llm is not None)}",
        f"MCP 工具:       {tag(mcp_connected)}",
        f"知识库检索:     {_C.G}✓ 本地{_C.END}  (离线可用,关键词/向量)",
        f"脚本调用:       {_C.G}✓ 本地{_C.END}  (离线可用,关键词路由)",
        f"当前场景:       JULIET_SCENARIO={scenario}",
    ])
    if llm is None:
        _warn("LLM 离线 → 对话类输出为 [模拟] 人设话术;知识检索与脚本执行仍为真实。")
    return DemoEnv(llm, mcp_connected, scenario)


# ═══════════════════════════════════════════════════════════════════════════
# 通用小工具
# ═══════════════════════════════════════════════════════════════════════════

def _pause(auto: bool, prompt: str = "  ⏎ 回车继续 …") -> None:
    """回车推进;--auto 模式下不等待。"""
    if auto:
        return
    try:
        input(f"\n{_C.DIM}{prompt}{_C.END}")
    except (EOFError, KeyboardInterrupt):
        print()
        raise SystemExit(0)


def _show_user(text: str) -> None:
    _box("用户输入", [text], color=_C.C)


def _show_reply(text: str, simulated: bool) -> None:
    """展示朱丽叶回应;模拟态加 [模拟] 标注。"""
    title = "朱丽叶回应 [模拟]" if simulated else "朱丽叶回应"
    _box(title, [text], color=(_C.Y if simulated else _C.G))


def _classify(env: DemoEnv, text: str, buffer: ConversationBuffer, declared: str):
    """实时分类(有 LLM)或按声明意图(模拟)。返回 (intent, confidence, simulated)。"""
    if env.llm_live:
        from brain.nodes.conv.classify_node import ClassifyNode
        shared = {"conv_user_input": text, "ports": {"llm": env.llm},
                  "conv_buffer": buffer}
        node = ClassifyNode()
        intent, conf = node.exec(node.prep(shared))
        return intent, conf, False
    return declared, 0.50, True


# 离线人设话术(对话类无离线来源时使用,口径取自任务设定文档)
_CANNED_CHITCHAT = {
    "你好,你是谁?": "您好,我是朱丽叶。",
    "你会做什么呀?": "提醒、问答、取物、陪聊。",
    "你好": "我在呢,请您说。",
}

# 离线能力口径(知识库未命中时的人设兜底,口径取自任务设定文档 §8/§12.2)
_CANNED_QA = {
    "你能搬重物吗?": "太重的我搬不动。",
    "你会做饭吗?": "做饭我还不会呢。",
    "你能帮我倒热水吗?": "热水危险,我拿凉的。",
}


# ═══════════════════════════════════════════════════════════════════════════
# 能力执行:对话 / 问答 / 任务
# ═══════════════════════════════════════════════════════════════════════════

def _respond_chitchat(env: DemoEnv, text: str, buffer: ConversationBuffer) -> tuple[str, bool]:
    """自由对话回应。"""
    if env.llm_live:
        from brain.nodes.conv.chitchat_node import ChitchatNode
        shared = {"conv_user_input": text, "ports": {"llm": env.llm},
                  "conv_buffer": buffer, "conv_scenario": env.scenario}
        node = ChitchatNode()
        return node.exec(node.prep(shared)), False
    return _CANNED_CHITCHAT.get(text, "我在呢,请您说。"), True


def _respond_qa(env: DemoEnv, text: str, buffer: ConversationBuffer) -> tuple[str, bool]:
    """知识问答:始终做真实的本地知识库检索,再决定回应来源。"""
    # —— 真实检索 (knowledge_query 的本地后端) ——
    hit_text = None
    backend = "keyword"
    try:
        from brain.knowledge.juliet_vector_kb import get_juliet_kb
        kb = get_juliet_kb()
        backend = kb.backend
        hits = kb.search(text, k=2, scenario=env.scenario)
        if hits:
            hit_text = "；".join(h["text"] for h in hits)
            _ok(f"调用工具 knowledge_query → 命中本地知识库 (backend={backend})")
            for h in hits:
                _kv(f"  · {h.get('section','')}", f"{h['text']}  (score={h['score']:.2f})")
        else:
            _warn(f"本地知识库未命中 (backend={backend})")
    except Exception as e:
        _fail(f"知识库检索异常: {e!r}")

    # —— 回应来源 ——
    if env.llm_live:
        from brain.nodes.conv.qa_node import QANode
        shared = {"conv_user_input": text,
                  "ports": {"llm": env.llm, "mcp": _safe_pool()},
                  "conv_buffer": buffer, "conv_scenario": env.scenario}
        node = QANode()
        return node.exec(node.prep(shared)), False
    # 离线:优先用真实命中的事实,其次人设能力口径兜底(检索真实,仅措辞为模拟)
    return (hit_text or _CANNED_QA.get(text) or "这个我还在学习中。"), True


def _safe_pool():
    try:
        return _get_mcp_pool()
    except Exception:
        return None


def _run_task(text: str, session_id: str, env: DemoEnv) -> None:
    """脚本调用:展示意图抽取 → 执行 → 状态。离线亦为真实(关键词路由)。"""
    from brain.scheduler.intent_extractor import extract_intents
    from brain.scheduler.dispatcher import run_task_pipeline

    # 1) 意图抽取(理解)
    plan = extract_intents(text, env.llm)
    _info("意图抽取:")
    for it in plan.intents:
        obj = it.args.get("object")
        suffix = f"  object={obj}" if obj else ""
        _kv(f"  · seq{it.seq} {it.type.value}", f"{it.raw}{suffix}")

    # 2) 执行(脚本逐条运行,打印执行明细)
    said: list[str] = []
    result = run_task_pipeline(
        text, env.llm, speak=said.append, session_id=session_id,
    )

    # 3) 结果
    status_color = {
        "executed": _C.G, "awaiting_confirmation": _C.Y,
        "unsupported_all": _C.R,
    }.get(result.status, _C.C)
    print()
    _kv("调度状态", f"{status_color}{result.status}{_C.END}")
    for e in result.executed:
        icon = _ok if e.get("ok") else _fail
        icon(f"{e.get('name')}: {e.get('detail','')}")
    for line in said:
        _box("朱丽叶回应", [line], color=status_color)


# ═══════════════════════════════════════════════════════════════════════════
# 场景
# ═══════════════════════════════════════════════════════════════════════════

def scenario_chitchat(env: DemoEnv, auto: bool) -> None:
    _step(1, 4, "自由对话能力", "单轮 · chitchat")
    buffer = ConversationBuffer()
    text = "你好,你是谁?"
    _show_user(text)
    _pause(auto)
    intent, conf, sim_cls = _classify(env, text, buffer, declared="chitchat")
    _kv("意图分类", f"{intent}  (置信度 {conf:.2f}){'  [模拟]' if sim_cls else ''}")
    reply, sim = _respond_chitchat(env, text, buffer)
    buffer.add("user", text); buffer.add("robot", reply)
    _show_reply(reply, sim)


def scenario_qa(env: DemoEnv, auto: bool) -> None:
    _step(2, 4, "MCP 知识问答能力", "单轮 · qa · 本地知识库检索")
    buffer = ConversationBuffer()
    text = "你是哪家公司做的?"
    _show_user(text)
    _pause(auto)
    intent, conf, sim_cls = _classify(env, text, buffer, declared="qa")
    _kv("意图分类", f"{intent}  (置信度 {conf:.2f}){'  [模拟]' if sim_cls else ''}")
    reply, sim = _respond_qa(env, text, buffer)
    buffer.add("user", text); buffer.add("robot", reply)
    _show_reply(reply, sim)


def scenario_task(env: DemoEnv, auto: bool) -> None:
    _step(3, 4, "脚本调用能力", "单轮 · task · 巡检 / 取送物")

    _info("示例 A:可执行任务(巡检 + 取送物)")
    text_a = "先巡检,然后把水杯拿来"
    _show_user(text_a)
    _pause(auto)
    _run_task(text_a, session_id="demo_task_a", env=env)

    _pause(auto)
    _info("示例 B:部分不支持 → 二次确认")
    text_b = "先巡检,再把灯打开"
    _show_user(text_b)
    _pause(auto)
    _run_task(text_b, session_id="demo_task_b", env=env)


def scenario_multiturn(env: DemoEnv, auto: bool) -> None:
    _step(4, 4, "多轮对话能力", "多轮 · 一段对话里三种能力切换 + 上下文记忆")
    buffer = ConversationBuffer()

    turns = [
        ("你好", "chitchat"),
        ("你能搬重物吗?", "qa"),
        ("帮我把水杯拿来", "task"),
    ]
    for i, (text, declared) in enumerate(turns, 1):
        print(f"\n{_C.BOLD}── 第 {i} 轮 ──{_C.END}")
        _show_user(text)
        intent, conf, sim_cls = _classify(env, text, buffer, declared=declared)
        _kv("意图分类", f"{intent}  (置信度 {conf:.2f}){'  [模拟]' if sim_cls else ''}")

        if intent == "task":
            buffer.add("user", text)
            _run_task(text, session_id=f"demo_multi_{i}", env=env)
            buffer.add("robot", "好,马上为您去做。")
        elif intent == "qa":
            reply, sim = _respond_qa(env, text, buffer)
            buffer.add("user", text); buffer.add("robot", reply)
            _show_reply(reply, sim)
        else:
            reply, sim = _respond_chitchat(env, text, buffer)
            buffer.add("user", text); buffer.add("robot", reply)
            _show_reply(reply, sim)

        _kv("对话记忆", f"已累计 {buffer.message_count} 条消息 / {buffer.turn_count} 轮")
        _pause(auto)


SCENARIOS = [
    ("自由对话能力 (单轮)", scenario_chitchat),
    ("MCP 知识问答能力 (单轮)", scenario_qa),
    ("脚本调用能力 (单轮)", scenario_task),
    ("多轮对话能力 (多轮)", scenario_multiturn),
]


# ═══════════════════════════════════════════════════════════════════════════
# 菜单 / 入口
# ═══════════════════════════════════════════════════════════════════════════

def _print_menu() -> None:
    _box("能力演示菜单", [
        "1. 自由对话能力        (单轮 · chitchat)",
        "2. MCP 知识问答能力    (单轮 · qa · 本地知识库)",
        "3. 脚本调用能力        (单轮 · task · 巡检/取送物)",
        "4. 多轮对话能力        (多轮 · 三能力切换 + 上下文)",
        "5. 全部依次演示",
        "q. 退出",
    ])


def run_all(env: DemoEnv, auto: bool) -> None:
    for _name, fn in SCENARIOS:
        fn(env, auto)


def main() -> None:
    auto = "--auto" in sys.argv
    load_dotenv(str(_ALICE / ".env"))

    _banner("浩海星空 · 朱丽叶 Juliet 能力演示")
    env = detect_env()

    if auto:
        run_all(env, auto=True)
        _banner("演示结束")
        return

    while True:
        _print_menu()
        try:
            choice = input(f"{_C.C}请选择 [1-5/q]: {_C.END}").strip().lower()
        except (EOFError, KeyboardInterrupt):
            print()
            break
        if choice in ("q", "quit", "exit"):
            break
        if choice == "5":
            run_all(env, auto=False)
        elif choice in ("1", "2", "3", "4"):
            SCENARIOS[int(choice) - 1][1](env, auto=False)
        else:
            _warn("无效选择,请输入 1-5 或 q。")
            continue
        _ok("本场景演示完成。", indent=2)

    _banner("演示结束")


if __name__ == "__main__":
    main()
