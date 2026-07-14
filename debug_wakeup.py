#!/usr/bin/env python3
"""唤醒词检测 - 单点调试脚本

只做一件事：麦克风推流到 BigASR，打印每条返回消息，
观察 "朱丽叶" 是否出现、何时出现。

用法: python3 debug_wakeup.py
"""

import asyncio
import gzip
import json
import os
import select
import struct
import subprocess
import time
import uuid
from pathlib import Path

import websockets

WAKEUP_WORD = "朱丽叶"

_mic_conf = Path(__file__).parent / ".mic_device"
MIC_DEVICE = _mic_conf.read_text().strip() if _mic_conf.exists() else "plughw:0,0"

ASR_WS_URL = "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel"
ASR_APP_KEY = "3764666893"
ASR_ACCESS_KEY = "5qi1KJsmbCAT7yhYuzXzJLfvYcHINXGk"
ASR_RESOURCE_ID = "volc.bigasr.sauc.duration"

# ── BigASR v3 协议 ──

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

ASR_PAYLOAD = {
    "user": {"uid": "debug_wakeup"},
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


# ── 主逻辑 ──

async def main():
    print(f"=== 唤醒词调试 ===")
    print(f"麦克风: {MIC_DEVICE}")
    print(f"唤醒词: {WAKEUP_WORD}")
    print(f"请说话，观察 ASR 返回...\n")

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

    print("[连接 ASR...]")
    t0 = time.time()
    try:
        ws = await asyncio.wait_for(
            websockets.connect(ASR_WS_URL, additional_headers=headers,
                               ping_interval=None),
            timeout=10,
        )
    except Exception as e:
        print(f"[错误] ASR 连接失败: {e}")
        mic.terminate()
        return

    print(f"[已连接] 耗时 {(time.time()-t0)*1000:.0f}ms")

    seq = 1
    await ws.send(_full_request(seq))
    seq += 1
    resp = _parse(await asyncio.wait_for(ws.recv(), timeout=10))
    if resp.get("message_type") == _SERVER_ERROR:
        print(f"[错误] ASR 服务端: {resp}")
        await ws.close()
        mic.terminate()
        return
    print("[ASR 就绪，开始推送音频]\n")

    # 清空麦克风缓冲
    fd = mic.stdout.fileno()
    while select.select([fd], [], [], 0)[0]:
        os.read(fd, 32000)

    loop = asyncio.get_event_loop()
    start_time = time.time()
    msg_count = 0

    async def push_audio():
        nonlocal seq
        chunk_size = 3200  # 100ms
        while True:
            pcm = await loop.run_in_executor(
                None, mic.stdout.read, chunk_size)
            if not pcm:
                break
            try:
                await ws.send(_audio_frame(seq, pcm))
                seq += 1
            except Exception:
                break

    push_task = asyncio.create_task(push_audio())

    try:
        while True:
            try:
                raw = await asyncio.wait_for(ws.recv(), timeout=15)
            except asyncio.TimeoutError:
                print("\n[超时15s无消息]")
                break

            msg_count += 1
            elapsed = time.time() - start_time
            data = _parse(raw)
            pm = data.get("payload_msg", {})
            if not isinstance(pm, dict):
                continue

            r = pm.get("result", {})
            text = r.get("text", "").strip()
            is_final = r.get("is_final", False)
            utts = r.get("utterances", [])

            if not text and not utts:
                continue

            # 检查唤醒词
            has_wakeup = WAKEUP_WORD in text
            tag = " ★★★ 唤醒词!" if has_wakeup else ""

            print(f"[{elapsed:5.1f}s #{msg_count:3d}] "
                  f"text=\"{text}\" "
                  f"final={is_final}{tag}")

            if utts:
                for u in utts:
                    ut = u.get("text", "")
                    ud = u.get("definite", False)
                    print(f"         utt: \"{ut}\" "
                          f"definite={ud}")

            if has_wakeup:
                print(f"\n>>> 检测到唤醒词! 从开始说话到检测: "
                      f"{elapsed:.2f}s <<<")
                # 继续监听几秒看后续
                await asyncio.sleep(3)
                break

    except KeyboardInterrupt:
        print("\n[用户中断]")
    finally:
        push_task.cancel()
        await ws.close()
        mic.terminate()
        mic.wait()

    print(f"\n总消息数: {msg_count}")


if __name__ == "__main__":
    asyncio.run(main())
