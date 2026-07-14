"""Standalone TalkServer - 不依赖 ROS2 的简化版

WebSocket 端口 9090，接收 {"text": "..."} → 火山引擎 BigTTS → aplay 播放
客户端发送后等待 {"status": "ok"/"error"} 回复
"""

import asyncio
import base64
import json
import subprocess
import time
import uuid

import requests
import websockets

BIGTTS_APPID = "3764666893"
BIGTTS_TOKEN = "5qi1KJsmbCAT7yhYuzXzJLfvYcHINXGk"
BIGTTS_CLUSTER = "volcano_tts"
BIGTTS_URL = "https://openspeech.bytedance.com/api/v1/tts"
VOICE_TYPE = "zh_female_cancan_mars_bigtts"
SAMPLE_RATE = 24000
WS_PORT = 9090
PLAY_TIMEOUT = 60


def play_pcm(pcm_bytes: bytes):
    """sox 重采样 24kHz→48kHz stereo，然后 aplay 播放，带超时保护"""
    try:
        sox = subprocess.Popen(
            ["sox", "-r", str(SAMPLE_RATE), "-e", "signed", "-b", "16",
             "-c", "1", "-t", "raw", "-",
             "-r", "48000", "-c", "2", "-t", "wav", "-"],
            stdin=subprocess.PIPE, stdout=subprocess.PIPE,
            stderr=subprocess.DEVNULL,
        )
        wav_data, _ = sox.communicate(input=pcm_bytes, timeout=PLAY_TIMEOUT)
    except subprocess.TimeoutExpired:
        sox.kill()
        sox.wait()
        print("[TTS] sox 超时，已杀掉")
        return
    except Exception as e:
        print(f"[TTS] sox 异常: {e}")
        return

    try:
        proc = subprocess.Popen(
            ["aplay", "-D", "plughw:3,0", "-"],
            stdin=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        proc.communicate(input=wav_data, timeout=PLAY_TIMEOUT)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()
        print("[TTS] aplay 超时，已杀掉")
    except Exception as e:
        print(f"[TTS] aplay 异常: {e}")


async def synthesize_and_play(text: str):
    t_start = time.time()
    print(f"[TTS] 合成: {text!r}")

    payload = {
        "app": {
            "appid": BIGTTS_APPID,
            "token": "fake_token",
            "cluster": BIGTTS_CLUSTER,
        },
        "user": {"uid": "talk_server"},
        "audio": {
            "voice_type": VOICE_TYPE,
            "encoding": "pcm",
            "rate": SAMPLE_RATE,
            "speed_ratio": 1.0,
            "volume_ratio": 1.0,
        },
        "request": {
            "reqid": str(uuid.uuid4()),
            "text": text,
            "text_type": "plain",
            "operation": "query",
        },
    }
    headers = {
        "Content-Type": "application/json",
        "Authorization": f"Bearer;{BIGTTS_TOKEN}",
    }

    loop = asyncio.get_event_loop()
    try:
        resp = await loop.run_in_executor(
            None,
            lambda: requests.post(
                BIGTTS_URL, json=payload, headers=headers, timeout=15),
        )
        if not resp.ok:
            print(f"[TTS] HTTP {resp.status_code}: {resp.text[:200]}")
            return "error"
        result = resp.json()
    except Exception as e:
        print(f"[TTS] 请求失败: {e}")
        return "error"

    if result.get("code") != 3000:
        print(f"[TTS] API错误 code={result.get('code')}: {result.get('message')}")
        return "error"

    pcm_bytes = base64.b64decode(result["data"])
    t_api = time.time()
    print(f"[PERF] 合成: {(t_api-t_start)*1000:.0f}ms, {len(pcm_bytes)} bytes")

    await loop.run_in_executor(None, play_pcm, pcm_bytes)
    print(f"[PERF] 总耗时: {(time.time()-t_start)*1000:.0f}ms")
    return "ok"


async def ws_handler(websocket):
    client = websocket.remote_address
    print(f"[WS] 连接: {client}")
    try:
        async for message in websocket:
            try:
                data = json.loads(message)
                text = data.get("text", "").strip()
            except (json.JSONDecodeError, AttributeError):
                text = str(message).strip()

            if text:
                status = await synthesize_and_play(text)
                await websocket.send(json.dumps({"status": status}))
            else:
                await websocket.send(json.dumps({"status": "empty"}))
    except websockets.exceptions.ConnectionClosed:
        pass
    finally:
        print(f"[WS] 断开: {client}")


async def main():
    print(f"[TalkServer] 启动 ws://0.0.0.0:{WS_PORT}")
    print(f"[TalkServer] 语音: {VOICE_TYPE}, {SAMPLE_RATE}Hz")
    async with websockets.serve(ws_handler, "0.0.0.0", WS_PORT):
        print("[TalkServer] 就绪")
        await asyncio.Future()


if __name__ == "__main__":
    asyncio.run(main())
