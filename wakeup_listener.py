#!/usr/bin/env python3
"""唤醒词监听子进程

流程：麦克风 → ASR 流式 → 检测唤醒词 → 采集指令 → 输出到 stdout
主进程通过 subprocess 调用本脚本，读取最终输出行。

输出协议（打到 stdout）：
  - 普通日志打到 stderr
  - 检测到指令后输出: COMMAND:<text>
  - 无指令超时: TIMEOUT
  - 错误: ERROR:<msg>
"""

import asyncio
import gzip
import json
import os
import re
import select
import struct
import subprocess
import sys
import time
import uuid
from pathlib import Path

import websockets

WAKEUP_WORD = "朱丽叶"
_WAKEUP_VARIANTS = ("朱丽叶", "朱莉叶", "朱莉", "朱丽", "茱丽叶", "茱莉")
_FILLER = {"嗨", "你好", "hi", "hey", "hello", "哈喽", "喂", "嘿"}

_mic_conf = Path(__file__).parent / ".mic_device"
MIC_DEVICE = _mic_conf.read_text().strip() if _mic_conf.exists() else "plughw:0,0"

ASR_WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
ASR_APP_KEY = "3764666893"
ASR_ACCESS_KEY = "5qi1KJsmbCAT7yhYuzXzJLfvYcHINXGk"
ASR_RESOURCE_ID = "volc.bigasr.sauc.duration"

ASR_PAYLOAD = {
    "user": {"uid": "wakeup_listener"},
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


def log(msg):
    print(msg, file=sys.stderr, flush=True)


def output(msg):
    print(msg, flush=True)


def _make_header(msg_type, flags, serial, compress):
    h = bytearray(4)
    h[0] = (_PROTOCOL_VERSION << 4) | 1
    h[1] = (msg_type << 4) | flags
    h[2] = (serial << 4) | compress
    h[3] = 0x00
    return bytes(h)


def _full_request(seq):
    header = _make_header(_CLIENT_FULL_REQUEST, _POS_SEQUENCE, _JSON, _GZIP)
    payload = gzip.compress(json.dumps(ASR_PAYLOAD).encode())
    frame = bytearray(header)
    frame.extend(struct.pack(">i", seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _audio_frame(seq, pcm, is_last=False):
    flags = _NEG_WITH_SEQUENCE if is_last else _POS_SEQUENCE
    header = _make_header(_CLIENT_AUDIO_ONLY, flags, _NONE, _GZIP)
    payload = gzip.compress(pcm)
    frame = bytearray(header)
    frame.extend(struct.pack(">i", -seq if is_last else seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _parse(raw):
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 4:
        return {}
    header_size = raw[0] & 0x0f
    msg_type = raw[1] >> 4
    serial_method = raw[2] >> 4
    compress_method = raw[2] & 0x0f
    flags = raw[1] & 0x0f
    payload = raw[header_size * 4:]
    result = {"message_type": msg_type}
    pos = 0
    if flags & 0x01:
        result["seq"] = struct.unpack(">i", payload[pos:pos+4])[0]
        pos += 4
    if flags & 0x02:
        result["is_last_package"] = True
    if flags & 0x04:
        result["event"] = struct.unpack(">i", payload[pos:pos+4])[0]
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
            pass
    return result


def _match_wakeup(text):
    t = text.lower()
    for v in _WAKEUP_VARIANTS:
        if v in t:
            return True
    return False


def _strip(s):
    return re.sub(r"[，。！？、,.\s]+", "", s)


def _clean_cmd(text):
    r = text
    last_pos = -1
    matched_v = ""
    for v in _WAKEUP_VARIANTS:
        idx = r.rfind(v)
        if idx > last_pos:
            last_pos = idx
            matched_v = v
    if last_pos >= 0:
        r = r[last_pos + len(matched_v):]
    r = re.sub(r"^[，。！？、,.\s]+", "", r)
    for fw in _FILLER:
        if r.startswith(fw):
            r = r[len(fw):]
            break
    r = re.sub(r"^[，。！？、,.\s]+", "", r)
    return r.strip()


async def run():
    mic = subprocess.Popen(
        ["arecord", "-D", MIC_DEVICE, "-f", "S16_LE", "-r", "16000",
         "-c", "1", "-t", "raw", "-"],
        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
    )

    headers = {
        "X-Api-App-Key": ASR_APP_KEY,
        "X-Api-Access-Key": ASR_ACCESS_KEY,
        "X-Api-Resource-Id": ASR_RESOURCE_ID,
        "X-Api-Request-Id": str(uuid.uuid4()),
    }

    log("👂 等待唤醒词...")
    try:
        ws = await asyncio.wait_for(
            websockets.connect(ASR_WS_URL, additional_headers=headers,
                               ping_interval=None),
            timeout=10,
        )
    except Exception as e:
        mic.terminate()
        output(f"ERROR:ASR连接失败:{e}")
        return

    seq = 1
    await ws.send(_full_request(seq))
    seq += 1
    try:
        resp = _parse(await asyncio.wait_for(ws.recv(), timeout=10))
    except Exception:
        await ws.close()
        mic.terminate()
        output("ERROR:ASR握手超时")
        return
    if resp.get("message_type") == _SERVER_ERROR:
        await ws.close()
        mic.terminate()
        output("ERROR:ASR服务端错误")
        return

    # 清空缓冲
    fd = mic.stdout.fileno()
    while select.select([fd], [], [], 0)[0]:
        os.read(fd, 32000)

    log("ASR就绪，监听中...")
    loop = asyncio.get_event_loop()
    wakeup = False
    last_cmd = ""
    last_change = time.monotonic()
    got_speech = False

    async def push():
        nonlocal seq
        while True:
            pcm = await loop.run_in_executor(None, mic.stdout.read, 3200)
            if not pcm:
                break
            try:
                await ws.send(_audio_frame(seq, pcm))
                seq += 1
            except Exception:
                break

    push_task = asyncio.create_task(push())

    try:
        while True:
            if wakeup and got_speech:
                stable = time.monotonic() - last_change
                thr = 1.0 if len(_strip(last_cmd)) >= 4 else 1.5
                if stable >= thr:
                    break

            timeout = 4.0 if wakeup else 10.0
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=timeout)
            except asyncio.TimeoutError:
                if not wakeup:
                    log("(超时，重新监听)")
                break
            except Exception:
                break

            data = _parse(raw)
            pm = data.get("payload_msg", {})
            if not isinstance(pm, dict):
                continue
            r = pm.get("result", {})
            text = r.get("text", "").strip()
            if not text:
                continue

            if _match_wakeup(text):
                if not wakeup:
                    wakeup = True
                    log(f"✓ 检测到唤醒词: {text}")
                cmd = _clean_cmd(text)
                if cmd and _strip(cmd) not in _FILLER:
                    if _strip(cmd) != _strip(last_cmd):
                        last_cmd = cmd
                        last_change = time.monotonic()
                        got_speech = True
                        log(f"  指令: {cmd}")
            elif wakeup:
                if _strip(text) != _strip(last_cmd):
                    last_cmd = text
                    last_change = time.monotonic()
                    got_speech = True
                    log(f"  指令: {text}")
            else:
                last_cmd = text
                last_change = time.monotonic()
    finally:
        push_task.cancel()
        await ws.close()
        mic.terminate()
        mic.wait()

    if wakeup and last_cmd:
        output(f"COMMAND:{last_cmd}")
    elif wakeup:
        output("TIMEOUT")
    else:
        output("RESTART")


if __name__ == "__main__":
    asyncio.run(run())
