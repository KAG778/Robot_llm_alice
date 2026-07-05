#!/usr/bin/env python3
"""交互式端到端测试：自由输入，终端可视化调度流程。

运行方式:
  纯逻辑测试（无声音）:  python tests/e2e/interactive_test.py
  接真机出声:           python tests/e2e/interactive_test.py --tts
  指定 TTS 地址:       python tests/e2e/interactive_test.py --tts --tts-url ws://192.168.1.100:9090

要求：本机 http://127.0.0.1:8000/v1/chat/completions 4B 模型在线。
"""
from __future__ import annotations

import argparse
import asyncio
import json
import re
import sys
import time
import urllib.request
from pathlib import Path

# 路径设置
_alice_ws = Path(__file__).resolve().parent.parent.parent
sys.path.insert(0, str(_alice_ws))
sys.path.insert(0, str(_alice_ws / "PocketFlow"))

from brain.llm.qwen_client import QwenChatClient, QwenConfig
from brain.nodes.conv.classify_node import ClassifyNode
from brain.nodes.conv.chitchat_node import ChitchatNode
from brain.nodes.conv.qa_node import QANode
from brain.conversation.buffer import ConversationBuffer
from brain.scheduler.dispatcher import run_task_pipeline, _PENDING

# ── 终端颜色 ──────────────────────────────────────────────────────────

class C:
    RESET   = "\033[0m"
    BOLD    = "\033[1m"
    DIM     = "\033[2m"
    RED     = "\033[31m"
    GREEN   = "\033[32m"
    YELLOW  = "\033[33m"
    BLUE    = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN    = "\033[36m"
    WHITE   = "\033[37m"
    BG_DARK = "\033[48;5;236m"


def banner(text, color=C.CYAN):
    print(f"\n{color}{C.BOLD}{'═' * 60}")
    print(f"  {text}")
    print(f"{'═' * 60}{C.RESET}")


def section(text, color=C.YELLOW):
    print(f"{color}{'─' * 50}{C.RESET}")
    print(f"{color}  {text}{C.RESET}")
    print(f"{color}{'─' * 50}{C.RESET}")


def step(icon, label, value="", color=C.WHITE):
    print(f"  {color}{icon} {C.BOLD}{label}{C.RESET} {value}")


def box(title, content, color=C.GREEN):
    lines = content.split("\n")
    width = max(len(l) for l in lines) + 4
    width = max(width, len(title) + 4)
    print(f"\n{color}  ┌{'─' * width}┐")
    print(f"  │ {C.BOLD}{title}{C.RESET}{color}{' ' * (width - len(title) - 2)} │")
    print(f"  ├{'─' * width}┤")
    for l in lines:
        print(f"  │  {C.RESET}{l}{color}{' ' * (width - len(l) - 3)}│")
    print(f"  └{'─' * width}┘{C.RESET}")


def timer_step(label, start):
    elapsed = (time.perf_counter() - start) * 1000
    color = C.GREEN if elapsed < 1000 else C.YELLOW if elapsed < 3000 else C.RED
    print(f"  {color}⏱  {label}: {elapsed:.0f}ms{C.RESET}")


# ── TTS 发送 ──────────────────────────────────────────────────────────

TALK_WS_URL = "ws://127.0.0.1:9090"
TTS_ENABLED = False


def _clean_for_tts(text: str) -> str:
    """去除 Markdown 和特殊符号，使文本适合语音朗读。"""
    text = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    text = re.sub(r"^\s*#{1,6}\s*", "", text, flags=re.MULTILINE)
    text = re.sub(r"\*{1,2}([^*]+)\*{1,2}", r"\1", text)
    text = re.sub(r"_{1,2}([^_]+)_{1,2}", r"\1", text)
    text = re.sub(r"`([^`]*)`", r"\1", text)
    text = re.sub(r"```.*?```", "", text, flags=re.DOTALL)
    text = re.sub(r"\[([^\]]+)\]\([^)]+\)", r"\1", text)
    text = re.sub(r"https?://\S+", "", text)
    text = re.sub(r"^\s*[-*]\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"^\s*\d+\.\s+", "", text, flags=re.MULTILINE)
    text = re.sub(r"\s+", " ", text).strip()
    return text


def send_tts(text: str):
    """将文本发送到 TalkServer 播放（仅在 --tts 模式下生效）。"""
    if not TTS_ENABLED or not text:
        return
    clean = _clean_for_tts(text)
    if not clean:
        return

    async def _send():
        try:
            import websockets
            async with websockets.connect(TALK_WS_URL, open_timeout=3.0) as ws:
                await ws.send(json.dumps({"text": clean}, ensure_ascii=False))
        except Exception as e:
            print(f"  {C.RED}⚠ TTS 发送失败: {e}{C.RESET}")

    try:
        asyncio.run(_send())
    except RuntimeError:
        pass
    step("  ", f"🔊 TTS → {TALK_WS_URL}", f"({len(clean)}字)", C.CYAN)


def check_tts_service():
    """检查 TalkServer WebSocket 是否可达。"""
    import socket
    try:
        url = TALK_WS_URL
        host = url.split("//")[1].split(":")[0]
        port = int(url.split(":")[-1].split("/")[0])
        sock = socket.create_connection((host, port), timeout=3)
        sock.close()
        return True
    except Exception:
        return False


# ── LLM 初始化 ────────────────────────────────────────────────────────

LOCAL_4B_URL = "http://127.0.0.1:8000/v1/chat/completions"
LOCAL_4B_MODEL = "qwen-local"


def check_llm_service():
    try:
        payload = json.dumps({
            "model": LOCAL_4B_MODEL,
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 5,
        }).encode()
        req = urllib.request.Request(
            LOCAL_4B_URL, data=payload, method="POST",
            headers={"Content-Type": "application/json"},
        )
        handler = urllib.request.ProxyHandler({})
        opener = urllib.request.build_opener(handler)
        opener.open(req, timeout=10)
        return True
    except Exception as e:
        print(f"{C.RED}✗ 本地 4B 模型服务不可达: {LOCAL_4B_URL}{C.RESET}")
        print(f"  错误: {e}")
        return False


def create_llm():
    return QwenChatClient(QwenConfig(
        api_key="local-no-key-needed",
        model=LOCAL_4B_MODEL,
        base_url=LOCAL_4B_URL,
        timeout_s=60.0,
        no_proxy=True,
        max_retries=1,
    ))


# ── 主流程 ────────────────────────────────────────────────────────────

def run_full_pipeline(user_input: str, llm, conv_buffer: ConversationBuffer,
                      session_id: str = "interactive"):
    """完整流水线：分类 → 路由 → 执行，可视化每一步。"""

    section(f"输入: \"{user_input}\"", C.CYAN)

    # Step 1: 意图分类
    step("①", "意图分类", "(ClassifyNode)", C.MAGENTA)
    t0 = time.perf_counter()
    shared = {"conv_user_input": user_input, "ports": {"llm": llm},
              "conv_buffer": conv_buffer}
    classify_node = ClassifyNode()
    intent, confidence = classify_node.exec(classify_node.prep(shared))
    timer_step("分类耗时", t0)

    intent_colors = {"chitchat": C.GREEN, "qa": C.BLUE, "task": C.YELLOW}
    intent_icons = {"chitchat": "💬", "qa": "🔍", "task": "🤖"}
    ic = intent_colors.get(intent, C.WHITE)
    ii = intent_icons.get(intent, "❓")
    step("  ", f"结果: {ii} {intent}", f"(置信度: {confidence:.2f})", ic)

    # Step 2: 路由处理
    print()
    if intent == "chitchat":
        step("②", "闲聊处理", "(ChitchatNode)", C.GREEN)
        t1 = time.perf_counter()
        chat_shared = {"conv_user_input": user_input, "ports": {"llm": llm},
                       "conv_buffer": conv_buffer, "conv_scenario": "home"}
        node = ChitchatNode()
        reply = node.exec(node.prep(chat_shared))
        timer_step("生成耗时", t1)
        conv_buffer.add("user", user_input)
        conv_buffer.add("robot", reply)
        box("朱丽叶回复", reply, C.GREEN)
        send_tts(reply)

    elif intent == "qa":
        step("②", "知识问答", "(QANode, 无MCP纯LLM模式)", C.BLUE)
        t1 = time.perf_counter()
        qa_shared = {"conv_user_input": user_input,
                     "ports": {"llm": llm, "mcp": None},
                     "conv_buffer": conv_buffer, "conv_scenario": "home"}
        node = QANode()
        reply = node.exec(node.prep(qa_shared))
        timer_step("生成耗时", t1)
        conv_buffer.add("user", user_input)
        conv_buffer.add("robot", reply)
        box("朱丽叶回复", reply, C.BLUE)
        send_tts(reply)

    elif intent == "task":
        step("②", "任务调度", "(Dispatcher Pipeline)", C.YELLOW)
        print()

        # 意图抽取
        step("  ", "2a. 意图抽取", "(IntentExtractor)", C.YELLOW)
        t1 = time.perf_counter()
        said = []
        result = run_task_pipeline(
            user_input, llm=llm,
            speak=lambda t: said.append(t),
            session_id=session_id,
        )
        timer_step("调度耗时", t1)

        # 调度结果
        print()
        status_colors = {
            "executed": C.GREEN,
            "unsupported_all": C.RED,
            "awaiting_confirmation": C.YELLOW,
            "empty": C.DIM,
            "cancelled": C.DIM,
        }
        sc = status_colors.get(result.status, C.WHITE)
        step("  ", f"2b. 调度状态: {result.status}", "", sc)

        if result.executed:
            step("  ", "2c. 执行结果:", "", C.GREEN)
            for i, ex in enumerate(result.executed, 1):
                ok_mark = f"{C.GREEN}✓{C.RESET}" if ex.get("ok") else f"{C.RED}✗{C.RESET}"
                print(f"      {ok_mark} [{i}] {C.BOLD}{ex.get('name', '?')}{C.RESET}")
                print(f"         {C.DIM}{ex.get('detail', '')}{C.RESET}")
                if ex.get("speak_text"):
                    print(f"         {C.CYAN}🔊 {ex['speak_text']}{C.RESET}")

        if result.unsupported:
            step("  ", "2c. 不支持的意图:", "", C.RED)
            for u in result.unsupported:
                print(f"      {C.RED}✗ {u.raw or u.type.value}{C.RESET}")

        if said:
            print()
            step("  ", "TTS 语音输出:", "", C.CYAN)
            for s in said:
                print(f"      {C.CYAN}🔊 \"{s}\"{C.RESET}")
                send_tts(s)

        conv_buffer.add("user", user_input)
        conv_buffer.add("robot", result.message or "")

    print()


def show_help():
    tts_status = f"{C.GREEN}ON{C.RESET} → {TALK_WS_URL}" if TTS_ENABLED else f"{C.DIM}OFF{C.RESET}"
    print(f"""
{C.DIM}{'─' * 50}
  命令说明:
    直接输入    → 走完整分类+路由+执行流程
    /classify   → 仅测试意图分类（后接内容）
    /task       → 仅测试任务调度（后接内容）
    /chat       → 仅测试闲聊回复（后接内容）
    /qa         → 仅测试问答回复（后接内容）
    /clear      → 清空对话历史
    /history    → 查看当前对话历史
    /help       → 显示本帮助
    /quit       → 退出

  TTS 语音输出: {tts_status}
{'─' * 50}{C.RESET}""")


def main():
    global TTS_ENABLED, TALK_WS_URL

    parser = argparse.ArgumentParser(description="HHS Brain 交互式端到端测试（可视化调度流）")
    parser.add_argument("--tts", action="store_true",
                        help="启用 TTS：将回复发送到 TalkServer 真机播放")
    parser.add_argument("--tts-url", default="ws://127.0.0.1:9090",
                        help="TalkServer WebSocket 地址 (默认 ws://127.0.0.1:9090)")
    args = parser.parse_args()

    if args.tts:
        TTS_ENABLED = True
        TALK_WS_URL = args.tts_url

    banner("HHS Brain 交互式端到端测试", C.CYAN)
    print(f"  {C.DIM}模型: {LOCAL_4B_MODEL} @ {LOCAL_4B_URL}{C.RESET}")
    if TTS_ENABLED:
        print(f"  {C.DIM}TTS:  {TALK_WS_URL}{C.RESET}")
    print()

    if not check_llm_service():
        sys.exit(1)
    step("✓", "4B 模型服务在线", "", C.GREEN)

    if TTS_ENABLED:
        if check_tts_service():
            step("✓", f"TalkServer 在线", f"({TALK_WS_URL})", C.GREEN)
        else:
            step("⚠", f"TalkServer 不可达", f"({TALK_WS_URL})", C.YELLOW)
            print(f"    {C.DIM}TTS 已启用但服务离线，回复不会出声。启动 talk_server 后自动恢复。{C.RESET}")

    llm = create_llm()
    conv_buffer = ConversationBuffer()
    session_id = "interactive-001"

    show_help()

    while True:
        try:
            print()
            user_input = input(f"{C.BOLD}{C.WHITE}You > {C.RESET}").strip()
        except (EOFError, KeyboardInterrupt):
            print(f"\n{C.DIM}再见！{C.RESET}")
            break

        if not user_input:
            continue

        if user_input.lower() in ("/quit", "/exit", "/q"):
            print(f"{C.DIM}再见！{C.RESET}")
            break

        if user_input.lower() == "/help":
            show_help()
            continue

        if user_input.lower() == "/clear":
            conv_buffer = ConversationBuffer()
            _PENDING.clear()
            print(f"  {C.GREEN}✓ 对话历史已清空{C.RESET}")
            continue

        if user_input.lower() == "/history":
            msgs = conv_buffer.to_chat_messages()
            if not msgs:
                print(f"  {C.DIM}(空){C.RESET}")
            else:
                for m in msgs:
                    role_color = C.CYAN if m["role"] == "user" else C.GREEN
                    print(f"  {role_color}[{m['role']}]{C.RESET} {m['content']}")
            continue

        # 快捷命令
        if user_input.startswith("/classify "):
            text = user_input[10:].strip()
            shared = {"conv_user_input": text, "ports": {"llm": llm}, "conv_buffer": conv_buffer}
            t0 = time.perf_counter()
            intent, conf = ClassifyNode().exec(ClassifyNode().prep(shared))
            timer_step("分类耗时", t0)
            step("→", f"分类结果: {intent}", f"(置信度: {conf:.2f})")
            continue

        if user_input.startswith("/task "):
            text = user_input[6:].strip()
            section(f"任务调度: \"{text}\"", C.YELLOW)
            said = []
            t0 = time.perf_counter()
            r = run_task_pipeline(text, llm=llm, speak=lambda t: said.append(t),
                                  session_id=session_id)
            timer_step("调度耗时", t0)
            step("→", f"状态: {r.status}")
            if r.executed:
                for ex in r.executed:
                    step("  ", f"✓ {ex['name']}: {ex.get('detail', '')}", "", C.GREEN)
            if said:
                for s in said:
                    step("  ", f"🔊 {s}", "", C.CYAN)
            continue

        if user_input.startswith("/chat "):
            text = user_input[6:].strip()
            shared = {"conv_user_input": text, "ports": {"llm": llm},
                      "conv_buffer": conv_buffer, "conv_scenario": "home"}
            t0 = time.perf_counter()
            reply = ChitchatNode().exec(ChitchatNode().prep(shared))
            timer_step("生成耗时", t0)
            conv_buffer.add("user", text)
            conv_buffer.add("robot", reply)
            box("朱丽叶回复", reply, C.GREEN)
            send_tts(reply)
            continue

        if user_input.startswith("/qa "):
            text = user_input[4:].strip()
            shared = {"conv_user_input": text, "ports": {"llm": llm, "mcp": None},
                      "conv_buffer": conv_buffer, "conv_scenario": "home"}
            t0 = time.perf_counter()
            reply = QANode().exec(QANode().prep(shared))
            timer_step("生成耗时", t0)
            conv_buffer.add("user", text)
            conv_buffer.add("robot", reply)
            box("朱丽叶回复", reply, C.BLUE)
            send_tts(reply)
            continue

        # 默认：走完整流程
        run_full_pipeline(user_input, llm, conv_buffer, session_id)


if __name__ == "__main__":
    main()
