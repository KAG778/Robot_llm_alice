#!/usr/bin/env python3
"""交互式端到端测试：自由输入，终端可视化调度流程。

运行方式:
  纯逻辑测试（无声音）:  python tests/e2e/interactive_test.py
  接真机出声:           python tests/e2e/interactive_test.py --tts
  麦克风+ASR模式:       python tests/e2e/interactive_test.py --tts --mic
  指定 TTS 地址:       python tests/e2e/interactive_test.py --tts --tts-url ws://192.168.1.100:9090

要求：DashScope API 密钥已配置。
"""
from __future__ import annotations

import argparse
import asyncio
import gzip
import json
import re
import struct
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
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
from brain.mcp.connection_pool import McpConnectionPool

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

    def _fire():
        try:
            import websockets as _ws
            async def _inner():
                async with _ws.connect(TALK_WS_URL, open_timeout=3.0) as ws:
                    await ws.send(json.dumps({"text": clean}, ensure_ascii=False))
                    await asyncio.wait_for(ws.recv(), timeout=60)
            asyncio.run(_inner())
        except Exception as e:
            print(f"  {C.RED}⚠ TTS 发送失败: {e}{C.RESET}")

    import threading
    threading.Thread(target=_fire, daemon=True).start()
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

API_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"
API_MODEL = "qwen3-max"
API_KEY = "sk-90739b9859ba4c4082468cacc79320b5"

# ── 麦克风 + ASR (--mic 模式) ─────────────────────────────────────────────

MIC_DEVICE = "plughw:0,0"
MIC_ENABLED = False
WAKEUP_WORD = "朱丽叶"
# ASR 常见误识别变体，任一匹配即视为唤醒词
_WAKEUP_VARIANTS = ("朱丽叶", "朱莉叶", "朱莉", "朱丽", "茱丽叶", "茱莉", "juliet")


def _match_wakeup(text):
    """检查 text 中是否包含唤醒词（含模糊变体）"""
    t = text.lower()
    for v in _WAKEUP_VARIANTS:
        if v in t:
            return True
    return False

ASR_WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
ASR_APP_KEY = "3764666893"
ASR_ACCESS_KEY = "5qi1KJsmbCAT7yhYuzXzJLfvYcHINXGk"
ASR_RESOURCE_ID = "volc.bigasr.sauc.duration"

ASR_REQUEST_PAYLOAD = {
    "user": {"uid": "interactive_test"},
    "audio": {"format": "pcm", "codec": "raw", "rate": 16000, "bits": 16, "channel": 1},
    "request": {
        "model_name": "bigmodel",
        "enable_itn": True,
        "enable_punc": True,
        "enable_ddc": False,
        "show_utterances": True,
        "enable_nonstream": False,
        "vad_silence_time": 800,
    },
}

# BigASR v3 协议
_PROTOCOL_VERSION = 0b0001
_CLIENT_FULL_REQUEST = 0b0001
_CLIENT_AUDIO_ONLY = 0b0010
_SERVER_FULL_RESPONSE = 0b1001
_SERVER_ERROR = 0b1111
_POS_SEQUENCE = 0b0001
_NEG_WITH_SEQUENCE = 0b0011
_JSON_S = 0b0001
_NONE_S = 0b0000
_GZIP_S = 0b0001


def _asr_header(msg_type, flags, serial, compress):
    h = bytearray(4)
    h[0] = (_PROTOCOL_VERSION << 4) | 1
    h[1] = (msg_type << 4) | flags
    h[2] = (serial << 4) | compress
    h[3] = 0x00
    return bytes(h)


def _asr_full_request(seq):
    header = _asr_header(_CLIENT_FULL_REQUEST, _POS_SEQUENCE, _JSON_S, _GZIP_S)
    payload = gzip.compress(json.dumps(ASR_REQUEST_PAYLOAD).encode())
    frame = bytearray(header)
    frame.extend(struct.pack(">i", seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _asr_audio_frame(seq, pcm, is_last=False):
    flags = _NEG_WITH_SEQUENCE if is_last else _POS_SEQUENCE
    header = _asr_header(_CLIENT_AUDIO_ONLY, flags, _NONE_S, _GZIP_S)
    payload = gzip.compress(pcm)
    frame = bytearray(header)
    frame.extend(struct.pack(">i", -seq if is_last else seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _asr_parse(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 4:
        return {}
    header_size = raw[0] & 0x0f
    msg_type = raw[1] >> 4
    flags = raw[1] & 0x0f
    serial_method = raw[2] >> 4
    compress_method = raw[2] & 0x0f
    payload = raw[header_size * 4:]
    result = {"message_type": msg_type}
    pos = 0
    if flags & 0x01:
        result["seq"] = struct.unpack(">i", payload[pos:pos + 4])[0]
        pos += 4
    if flags & 0x02:
        result["is_last_package"] = True
    if flags & 0x04:
        pos += 4
    payload = payload[pos:]
    if msg_type == _SERVER_FULL_RESPONSE:
        payload = payload[4:]
    elif msg_type == _SERVER_ERROR:
        result["code"] = struct.unpack(">i", payload[:4])[0]
        payload = payload[8:]
    else:
        return result
    if not payload:
        return result
    if compress_method == _GZIP_S:
        try:
            payload = gzip.decompress(payload)
        except Exception:
            pass
    if serial_method == _JSON_S:
        try:
            result["payload_msg"] = json.loads(payload.decode("utf-8"))
        except Exception:
            pass
    return result


def record_until_enter():
    """录音直到按 Enter"""
    print(f"  {C.YELLOW}🎙  录音中... (按 Enter 停止){C.RESET}")
    proc = subprocess.Popen(
        ["arecord", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000", "-c", "1", "-t", "raw", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )

    def wait_enter():
        input()
        proc.terminate()

    t = threading.Thread(target=wait_enter, daemon=True)
    t.start()
    pcm = proc.stdout.read()
    proc.wait()
    duration = len(pcm) / 32000
    print(f"  {C.GREEN}✓ 录音完成: {duration:.1f}s{C.RESET}")
    return pcm


def record_continuous(duration_s=5):
    """连续录音指定时长"""
    print(f"  {C.YELLOW}🎙  录音 {duration_s}s...{C.RESET}")
    proc = subprocess.Popen(
        ["arecord", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000",
         "-c", "1", "-t", "raw", "-d", str(duration_s), "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )
    pcm = proc.stdout.read()
    proc.wait()
    return pcm


def asr_recognize(pcm_data):
    """发送 PCM 到火山 BigASR v3，返回识别文本"""
    import websockets as _ws

    async def _do_asr():
        headers = {
            "X-Api-App-Key": ASR_APP_KEY,
            "X-Api-Access-Key": ASR_ACCESS_KEY,
            "X-Api-Resource-Id": ASR_RESOURCE_ID,
            "X-Api-Request-Id": str(uuid.uuid4()),
        }
        step("②", "ASR 识别", "(BigASR v3)", C.BLUE)
        t0 = time.perf_counter()

        try:
            ws = await asyncio.wait_for(
                _ws.connect(ASR_WS_URL, additional_headers=headers, ping_interval=None),
                timeout=10,
            )
        except Exception as e:
            print(f"  {C.RED}ASR 连接失败: {e}{C.RESET}")
            return None

        seq = 1
        await ws.send(_asr_full_request(seq))
        seq += 1

        resp = _asr_parse(await asyncio.wait_for(ws.recv(), timeout=10))
        if resp.get("message_type") == _SERVER_ERROR:
            print(f"  {C.RED}ASR 服务端错误: {resp}{C.RESET}")
            await ws.close()
            return None

        chunk_size = 3200
        for i in range(0, len(pcm_data), chunk_size):
            chunk = pcm_data[i:i + chunk_size]
            is_last = (i + chunk_size >= len(pcm_data))
            await ws.send(_asr_audio_frame(seq, chunk, is_last=is_last))
            seq += 1
            if not is_last:
                await asyncio.sleep(0.02)

        final_text = None
        try:
            while True:
                raw = await asyncio.wait_for(ws.recv(), timeout=15)
                data = _asr_parse(raw)
                pm = data.get("payload_msg", {})
                if isinstance(pm, dict):
                    r = pm.get("result", {})
                    text = r.get("text", "").strip()
                    is_final = r.get("is_final", False)
                    if is_final and text:
                        final_text = text
                        break
                    for utt in r.get("utterances", []):
                        if utt.get("definite") and utt.get("text", "").strip():
                            final_text = utt["text"].strip()
                            break
                    if final_text:
                        break
        except asyncio.TimeoutError:
            pass
        except Exception:
            pass

        await ws.close()
        timer_step("ASR 耗时", t0)
        if final_text:
            step("  ", f"识别结果: 「{final_text}」", "", C.GREEN)
        else:
            step("  ", "未识别到语音", "", C.RED)
        return final_text

    return asyncio.run(_do_asr())


def listen_for_wakeup():
    """通过子进程调用 wakeup_listener.py 检测唤醒词+采集指令。
    子进程环境干净，不受主进程 MCP/LLM 初始化影响。
    """
    import pathlib
    _listener = str(pathlib.Path(__file__).resolve().parents[4] / "wakeup_listener.py")
    _python = sys.executable

    print(f"\n  {C.CYAN}👂 等待唤醒词 \"{WAKEUP_WORD}\"...{C.RESET}")

    while True:
        proc = subprocess.Popen(
            [_python, "-u", _listener],
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        )

        # 实时打印 stderr（listener 的日志）
        import threading

        def _print_stderr():
            for line in proc.stderr:
                msg = line.decode("utf-8", errors="replace").rstrip()
                if msg:
                    print(f"  {C.DIM}{msg}{C.RESET}")

        t = threading.Thread(target=_print_stderr, daemon=True)
        t.start()

        # 等待 stdout 的结果行
        stdout_data = proc.stdout.read().decode("utf-8", errors="replace").strip()
        proc.wait()

        if stdout_data.startswith("COMMAND:"):
            command = stdout_data[8:]
            step("  ", f"指令: 「{command}」", "", C.GREEN)
            return command
        elif stdout_data == "RESTART":
            print(f"  {C.DIM}(重新监听...){C.RESET}")
            continue
        elif stdout_data == "TIMEOUT":
            print(f"  {C.YELLOW}未检测到指令（超时）{C.RESET}")
            return None
        elif stdout_data.startswith("ERROR:"):
            print(f"  {C.RED}{stdout_data[6:]}{C.RESET}")
            return None
        else:
            print(f"  {C.RED}listener 异常退出: {stdout_data}{C.RESET}")
            return None


def mic_input_once():
    """按 Enter 触发录音，ASR 识别返回文本"""
    pcm = record_until_enter()
    if len(pcm) < 3200:
        return None
    return asr_recognize(pcm)


def check_llm_service():
    try:
        payload = json.dumps({
            "model": API_MODEL,
            "messages": [{"role": "user", "content": "hi"}],
            "max_tokens": 5,
        }).encode()
        req = urllib.request.Request(
            API_URL, data=payload, method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {API_KEY}",
            },
        )
        opener = urllib.request.build_opener(urllib.request.ProxyHandler({}))
        with opener.open(req, timeout=15) as resp:
            resp.read()
        return True
    except Exception as e:
        print(f"{C.RED}✗ DashScope API 不可达: {API_URL}{C.RESET}")
        print(f"  错误: {e}")
        return False


def create_llm():
    return QwenChatClient(QwenConfig(
        api_key=API_KEY,
        model=API_MODEL,
        base_url=API_URL,
        timeout_s=120.0,
        no_proxy=True,
        max_retries=2,
    ))


# ── 主流程 ────────────────────────────────────────────────────────────

def run_full_pipeline(user_input: str, llm, conv_buffer: ConversationBuffer,
                      session_id: str = "interactive", mcp_pool=None):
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
        mcp_label = "MCP" if mcp_pool else "无MCP纯LLM模式"
        step("②", "知识问答", f"(QANode, {mcp_label})", C.BLUE)
        t1 = time.perf_counter()
        qa_shared = {"conv_user_input": user_input,
                     "ports": {"llm": llm, "mcp": mcp_pool},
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
    global TTS_ENABLED, TALK_WS_URL, MIC_ENABLED

    parser = argparse.ArgumentParser(description="HHS Brain 交互式端到端测试（可视化调度流）")
    parser.add_argument("--tts", action="store_true",
                        help="启用 TTS：将回复发送到 TalkServer 真机播放")
    parser.add_argument("--tts-url", default="ws://127.0.0.1:9090",
                        help="TalkServer WebSocket 地址 (默认 ws://127.0.0.1:9090)")
    parser.add_argument("--mic", action="store_true",
                        help="启用麦克风输入 + ASR 模式（替代文字输入）")
    parser.add_argument("--wakeup", action="store_true",
                        help="启用唤醒词模式：持续监听，说\"朱丽叶\"触发对话")
    args = parser.parse_args()

    if args.tts:
        TTS_ENABLED = True
        TALK_WS_URL = args.tts_url
    if args.mic or args.wakeup:
        MIC_ENABLED = True

    banner("HHS Brain 交互式端到端测试", C.CYAN)
    print(f"  {C.DIM}模型: {API_MODEL} @ {API_URL}{C.RESET}")
    if TTS_ENABLED:
        print(f"  {C.DIM}TTS:  {TALK_WS_URL}{C.RESET}")
    if MIC_ENABLED:
        mode = "唤醒词" if args.wakeup else "按键触发"
        print(f"  {C.DIM}麦克风: {MIC_DEVICE} ({mode}){C.RESET}")
        if args.wakeup:
            print(f"  {C.DIM}唤醒词: \"{WAKEUP_WORD}\"{C.RESET}")
    print()

    if not check_llm_service():
        sys.exit(1)
    step("✓", "DashScope API 在线", f"({API_MODEL})", C.GREEN)

    if TTS_ENABLED:
        if check_tts_service():
            step("✓", f"TalkServer 在线", f"({TALK_WS_URL})", C.GREEN)
        else:
            step("⚠", f"TalkServer 不可达", f"({TALK_WS_URL})", C.YELLOW)
            print(f"    {C.DIM}TTS 已启用但服务离线，回复不会出声。启动 talk_server 后自动恢复。{C.RESET}")

    if MIC_ENABLED:
        # 测试麦克风
        import socket
        try:
            result = subprocess.run(
                ["arecord", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000",
                 "-c", "1", "-t", "raw", "-d", "1", "/dev/null"],
                stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=5,
            )
            if result.returncode == 0:
                step("✓", "麦克风在线", f"({MIC_DEVICE})", C.GREEN)
            else:
                err = result.stderr.decode(errors="replace").strip()
                step("✗", "麦克风不可用", f"({MIC_DEVICE}) {err}", C.RED)
                sys.exit(1)
        except subprocess.TimeoutExpired:
            step("✗", "麦克风检测超时", f"({MIC_DEVICE})", C.RED)
            sys.exit(1)
        except Exception as e:
            step("✗", f"麦克风检测失败: {e}", "", C.RED)
            sys.exit(1)

    llm = create_llm()
    mcp_pool = None
    try:
        mcp_pool = McpConnectionPool()
        mcp_pool.start()
        if mcp_pool.any_server_connected():
            tools = mcp_pool.list_all_tools()
            step("✓", f"MCP 已连接", f"({len(tools)} tools)", C.GREEN)
        else:
            step("⚠", "MCP 服务器全部离线", "(降级为纯LLM)", C.YELLOW)
            mcp_pool = None
    except Exception as e:
        step("⚠", f"MCP 初始化失败: {e}", "(降级为纯LLM)", C.YELLOW)
        mcp_pool = None

    conv_buffer = ConversationBuffer()
    session_id = "interactive-001"

    show_help()

    # ── 唤醒词模式 ──
    if args.wakeup:
        # 预热 DNS 解析，避免首次 ASR 连接慢
        import socket
        try:
            socket.getaddrinfo("openspeech.bytedance.com", 443)
        except Exception:
            pass

        print(f"\n  {C.CYAN}{C.BOLD}唤醒词模式已启动{C.RESET}")
        print(f"  {C.DIM}持续监听中，说 \"{WAKEUP_WORD}\" + 指令 开始对话{C.RESET}")
        print(f"  {C.DIM}按 Ctrl+C 退出{C.RESET}")

        import threading
        _pipeline_lock = threading.Lock()

        def _run_pipeline_bg(text):
            with _pipeline_lock:
                try:
                    run_full_pipeline(text, llm, conv_buffer, session_id, mcp_pool)
                except Exception as e:
                    print(f"\n  {C.RED}Pipeline 异常: {e}{C.RESET}")
                    import traceback
                    traceback.print_exc()

        try:
            while True:
                user_input = listen_for_wakeup()
                if user_input:
                    print(f"\n  {C.CYAN}▶ 开始处理指令...{C.RESET}")
                    threading.Thread(
                        target=_run_pipeline_bg,
                        args=(user_input,),
                        daemon=True,
                    ).start()
        except KeyboardInterrupt:
            print(f"\n{C.DIM}再见！{C.RESET}")
        return

    # ── 普通模式（支持 --mic 按键录音）──
    while True:
        try:
            print()
            if MIC_ENABLED:
                print(f"{C.BOLD}{C.WHITE}You > {C.RESET}{C.DIM}(按 Enter 开始录音, 输入文字直接发送, /quit 退出){C.RESET}")
                raw = input(f"{C.BOLD}{C.WHITE}    > {C.RESET}").strip()
                if raw == "":
                    # 按 Enter 触发录音
                    user_input = mic_input_once()
                    if not user_input:
                        print(f"  {C.YELLOW}未识别到语音，请重试{C.RESET}")
                        continue
                else:
                    user_input = raw
            else:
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
            shared = {"conv_user_input": text, "ports": {"llm": llm, "mcp": mcp_pool},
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
        run_full_pipeline(user_input, llm, conv_buffer, session_id, mcp_pool)


if __name__ == "__main__":
    main()
