#!/usr/bin/env python3
"""麦克风 → ASR → LLM → TTS 全链路测试

流程：
  1. 从 USB 麦克风录音（按 Enter 停止）
  2. 发送到火山引擎 BigASR 进行语音识别
  3. 将识别文本发给 DashScope LLM 生成回复
  4. 将回复发送到 TalkServer 进行 TTS 播放

用法：
  conda run -n hhs_brain_waic python mic_asr_llm_tts_test.py
"""

import asyncio
import gzip
import json
import struct
import subprocess
import sys
import threading
import time
import uuid
from pathlib import Path

import websockets

sys.path.insert(0, str(Path(__file__).parent / "Robot_llm_alice" / "alice_ws"))
sys.path.insert(0, str(Path(__file__).parent / "Robot_llm_alice" / "alice_ws" / "PocketFlow"))

from brain.llm.qwen_client import QwenChatClient, QwenConfig
from brain.nodes.conv.chitchat_node import ChitchatNode
from brain.conversation.buffer import ConversationBuffer

# ── 配置 ──────────────────────────────────────────────────────────────────

_mic_conf = Path(__file__).parent / ".mic_device"
MIC_DEVICE = _mic_conf.read_text().strip() if _mic_conf.exists() else "plughw:0,0"
SAMPLE_RATE = 16000
CHANNELS = 1

ASR_WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
ASR_APP_KEY = "3764666893"
ASR_ACCESS_KEY = "5qi1KJsmbCAT7yhYuzXzJLfvYcHINXGk"
ASR_RESOURCE_ID = "volc.bigasr.sauc.duration"

LLM_API_KEY = "sk-90739b9859ba4c4082468cacc79320b5"
LLM_MODEL = "qwen3-max"
LLM_BASE_URL = "https://dashscope.aliyuncs.com/compatible-mode/v1/chat/completions"

TTS_WS_URL = "ws://127.0.0.1:9090"

ASR_REQUEST_PAYLOAD = {
    "user": {"uid": "mic_test"},
    "audio": {
        "format": "pcm",
        "codec": "raw",
        "rate": 16000,
        "bits": 16,
        "channel": 1,
    },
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

# ── 终端颜色 ──────────────────────────────────────────────────────────────

class C:
    RESET = "\033[0m"
    BOLD = "\033[1m"
    DIM = "\033[2m"
    RED = "\033[31m"
    GREEN = "\033[32m"
    YELLOW = "\033[33m"
    BLUE = "\033[34m"
    MAGENTA = "\033[35m"
    CYAN = "\033[36m"

# ── BigASR v3 协议 ────────────────────────────────────────────────────────

_PROTOCOL_VERSION = 0b0001
_CLIENT_FULL_REQUEST = 0b0001
_CLIENT_AUDIO_ONLY = 0b0010
_SERVER_FULL_RESPONSE = 0b1001
_SERVER_ERROR = 0b1111
_POS_SEQUENCE = 0b0001
_NEG_WITH_SEQUENCE = 0b0011
_JSON = 0b0001
_NONE = 0b0000
_GZIP = 0b0001


def _make_header(msg_type, flags, serial, compress):
    h = bytearray(4)
    h[0] = (_PROTOCOL_VERSION << 4) | 1
    h[1] = (msg_type << 4) | flags
    h[2] = (serial << 4) | compress
    h[3] = 0x00
    return bytes(h)


def _build_full_request(seq):
    header = _make_header(_CLIENT_FULL_REQUEST, _POS_SEQUENCE, _JSON, _GZIP)
    payload = gzip.compress(json.dumps(ASR_REQUEST_PAYLOAD).encode())
    frame = bytearray(header)
    frame.extend(struct.pack(">i", seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _build_audio_frame(seq, pcm, is_last=False):
    flags = _NEG_WITH_SEQUENCE if is_last else _POS_SEQUENCE
    header = _make_header(_CLIENT_AUDIO_ONLY, flags, _NONE, _GZIP)
    payload = gzip.compress(pcm)
    frame = bytearray(header)
    frame.extend(struct.pack(">i", -seq if is_last else seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _parse_response(raw):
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
        result["event"] = struct.unpack(">i", payload[pos:pos + 4])[0]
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
    if compress_method == _GZIP:
        try:
            payload = gzip.decompress(payload)
        except Exception:
            pass
    if serial_method == _JSON:
        try:
            result["payload_msg"] = json.loads(payload.decode("utf-8"))
        except Exception:
            result["payload_msg"] = payload.decode("utf-8", errors="replace")
    return result


# ── 录音 ──────────────────────────────────────────────────────────────────

def record_audio(duration=None):
    """从麦克风录音，按 Enter 停止或指定时长"""
    print(f"  {C.YELLOW}[录音] 开始录音... (按 Enter 停止){C.RESET}")

    cmd = [
        "arecord", "-D", MIC_DEVICE,
        "-f", "S16_LE", "-r", str(SAMPLE_RATE),
        "-c", str(CHANNELS), "-t", "raw",
    ]
    if duration:
        cmd.extend(["-d", str(duration)])
    cmd.append("-")

    proc = subprocess.Popen(cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)

    if not duration:
        def wait_enter():
            input()
            proc.terminate()
        t = threading.Thread(target=wait_enter, daemon=True)
        t.start()
        pcm = proc.stdout.read()
        proc.wait()
    else:
        pcm = proc.stdout.read()
        proc.wait()

    duration_s = len(pcm) / (SAMPLE_RATE * 2 * CHANNELS)
    print(f"  {C.GREEN}[录音] 完成: {duration_s:.1f}s, {len(pcm)} bytes{C.RESET}")
    return pcm


# ── ASR ───────────────────────────────────────────────────────────────────

async def recognize(pcm_data):
    """发送 PCM 到火山 BigASR，返回识别文本"""
    print(f"  {C.BLUE}[ASR] 连接 BigASR v3...{C.RESET}")
    t0 = time.time()

    headers = {
        "X-Api-App-Key": ASR_APP_KEY,
        "X-Api-Access-Key": ASR_ACCESS_KEY,
        "X-Api-Resource-Id": ASR_RESOURCE_ID,
        "X-Api-Request-Id": str(uuid.uuid4()),
    }

    try:
        ws = await asyncio.wait_for(
            websockets.connect(ASR_WS_URL, additional_headers=headers, ping_interval=None),
            timeout=10,
        )
    except Exception as e:
        print(f"  {C.RED}[ASR] 连接失败: {e}{C.RESET}")
        return None

    seq = 1
    await ws.send(_build_full_request(seq))
    seq += 1

    resp = _parse_response(await asyncio.wait_for(ws.recv(), timeout=10))
    if resp.get("message_type") == _SERVER_ERROR:
        print(f"  {C.RED}[ASR] 服务端错误: {resp}{C.RESET}")
        await ws.close()
        return None

    print(f"  {C.BLUE}[ASR] 已连接，推送音频...{C.RESET}")

    chunk_size = 3200  # 100ms
    for i in range(0, len(pcm_data), chunk_size):
        chunk = pcm_data[i:i + chunk_size]
        is_last = (i + chunk_size >= len(pcm_data))
        await ws.send(_build_audio_frame(seq, chunk, is_last=is_last))
        seq += 1
        if not is_last:
            await asyncio.sleep(0.02)

    # 等待结果
    final_text = None
    try:
        while True:
            raw = await asyncio.wait_for(ws.recv(), timeout=15)
            data = _parse_response(raw)
            payload_msg = data.get("payload_msg", {})
            if isinstance(payload_msg, dict):
                result = payload_msg.get("result", {})
                text = result.get("text", "").strip()
                is_final = result.get("is_final", False)
                if is_final and text:
                    final_text = text
                    break
                for utt in result.get("utterances", []):
                    if utt.get("definite") and utt.get("text", "").strip():
                        final_text = utt["text"].strip()
                        break
                if final_text:
                    break
    except asyncio.TimeoutError:
        print(f"  {C.YELLOW}[ASR] 等待结果超时{C.RESET}")
    except websockets.exceptions.ConnectionClosed:
        pass

    await ws.close()
    elapsed = (time.time() - t0) * 1000
    if final_text:
        print(f"  {C.GREEN}[ASR] 识别结果: 「{final_text}」 ({elapsed:.0f}ms){C.RESET}")
    else:
        print(f"  {C.RED}[ASR] 未识别到文本 ({elapsed:.0f}ms){C.RESET}")
    return final_text


# ── LLM ───────────────────────────────────────────────────────────────────

def get_llm_reply(text, conv_buffer):
    """调用 DashScope LLM 获取回复"""
    print(f"  {C.MAGENTA}[LLM] 生成回复...{C.RESET}")
    t0 = time.time()

    llm = QwenChatClient(QwenConfig(
        api_key=LLM_API_KEY,
        model=LLM_MODEL,
        base_url=LLM_BASE_URL,
        timeout_s=120.0,
        no_proxy=False,
        max_retries=2,
    ))

    shared = {
        "conv_user_input": text,
        "ports": {"llm": llm},
        "conv_buffer": conv_buffer,
        "conv_scenario": "home",
    }
    node = ChitchatNode()
    reply = node.exec(node.prep(shared))

    elapsed = (time.time() - t0) * 1000
    print(f"  {C.GREEN}[LLM] 回复: {reply} ({elapsed:.0f}ms){C.RESET}")

    conv_buffer.add("user", text)
    conv_buffer.add("robot", reply)
    return reply


# ── TTS ───────────────────────────────────────────────────────────────────

async def send_tts(text):
    """发送文本到 TalkServer"""
    import re
    clean = re.sub(r"<think>.*?</think>", "", text, flags=re.DOTALL)
    clean = re.sub(r"\s+", " ", clean).strip()
    if not clean:
        return

    print(f"  {C.CYAN}[TTS] 发送到 TalkServer: {clean[:50]}...{C.RESET}")
    try:
        async with websockets.connect(TTS_WS_URL, open_timeout=3) as ws:
            await ws.send(json.dumps({"text": clean}, ensure_ascii=False))
            await asyncio.sleep(0.5)
        print(f"  {C.GREEN}[TTS] 已发送{C.RESET}")
    except Exception as e:
        print(f"  {C.RED}[TTS] 发送失败: {e}{C.RESET}")


# ── 主流程 ────────────────────────────────────────────────────────────────

async def main():
    print(f"\n{C.CYAN}{C.BOLD}{'═' * 55}")
    print(f"  麦克风 → ASR → LLM → TTS 全链路测试")
    print(f"{'═' * 55}{C.RESET}")
    print(f"  {C.DIM}麦克风: {MIC_DEVICE}")
    print(f"  ASR:    火山引擎 BigASR v3")
    print(f"  LLM:    {LLM_MODEL} @ DashScope")
    print(f"  TTS:    {TTS_WS_URL}{C.RESET}\n")

    conv_buffer = ConversationBuffer()

    while True:
        print(f"\n{C.BOLD}{'─' * 55}{C.RESET}")
        print(f"{C.BOLD}  按 Enter 开始录音 (输入 q 退出):{C.RESET} ", end="")
        cmd = input().strip()
        if cmd.lower() in ("q", "quit", "exit"):
            print(f"\n{C.DIM}再见！{C.RESET}")
            break

        # 1. 录音
        pcm = record_audio()
        if len(pcm) < 3200:
            print(f"  {C.YELLOW}录音太短，跳过{C.RESET}")
            continue

        # 2. ASR
        text = await recognize(pcm)
        if not text:
            print(f"  {C.YELLOW}未识别到语音，请重试{C.RESET}")
            continue

        # 3. LLM
        reply = get_llm_reply(text, conv_buffer)

        # 4. TTS
        await send_tts(reply)


if __name__ == "__main__":
    asyncio.run(main())
