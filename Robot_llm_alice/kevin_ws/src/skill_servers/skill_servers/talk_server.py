"""Talk Skill Server - WebSocket TTS 服务

接收 Brain 侧通过 WebSocket 发来的文本，调用火山引擎 BigTTS HTTP API 合成语音，
将 PCM 音频分块发布到 /tts/audio_stream 供 hhs_tts 播放。

WebSocket 协议（端口默认 9090）:
    请求: {"text": "需要播报的文本"}
    无响应（fire-and-forget）
"""

from __future__ import annotations

import asyncio
import base64
import json
import os
import subprocess
import threading
import time
import uuid
from pathlib import Path

import requests
import rclpy
import websockets
from ament_index_python.packages import get_package_share_directory
from dotenv import load_dotenv
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from std_msgs.msg import String
from websockets.exceptions import WebSocketException

from task_interfaces.msg import AudioData

# 加载 skill_servers/.env（安装在 share/skill_servers/.env）
load_dotenv(Path(get_package_share_directory("skill_servers")) / ".env")

BIGTTS_APPID   = os.getenv("BIGTTS_APPID")
BIGTTS_TOKEN   = os.getenv("BIGTTS_TOKEN")
BIGTTS_CLUSTER = os.getenv("BIGTTS_CLUSTER", "volcano_tts")
BIGTTS_URL     = "https://openspeech.bytedance.com/api/v1/tts"
VOICE_TYPE     = "zh_female_cancan_mars_bigtts"
SAMPLE_RATE    = 24000
CHUNK_SIZE     = 3200  # bytes，约 33ms @ 24kHz S16_LE
GREETING_PCM   = Path(get_package_share_directory("skill_servers")) / "greeting.pcm"


class TalkServer(Node):
    """Talk Skill Server

    - 对外暴露 WebSocket 服务（端口 ws_port，默认 9090）
    - 接收 Brain 侧文本 → 火山引擎 BigTTS → 发布 /tts/audio_stream
    """

    def __init__(self):
        super().__init__("talk_skill_server")

        ws_port = self.declare_parameter("ws_port", 9090).value

        self._audio_pub = self.create_publisher(AudioData, "/tts/audio_stream", 10)
        self._loop = asyncio.new_event_loop()
        self._ws_port = ws_port
        self._play_proc: subprocess.Popen | None = None
        self._current_tts_task: asyncio.Task | None = None
        self._current_is_priority: bool = False  # 标记当前是否是优先级消息
        self._muted_until: float = 0.0

        # 性能测试时间戳
        self._t_tts_receive: float = 0.0

        _reliable_qos = QoSProfile(
            reliability=ReliabilityPolicy.RELIABLE,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        self.create_subscription(String, "wakeup_result", self._on_wakeup_interrupt, _reliable_qos)

        self._tts_app = {
            "appid": BIGTTS_APPID,
            "token": "fake_token",
            "cluster": BIGTTS_CLUSTER,
        }
        self._tts_auth = f"Bearer;{BIGTTS_TOKEN}"

        threading.Thread(target=self._run_loop, daemon=True).start()
        self.get_logger().info(f"Talk Server 已启动，WebSocket 端口: {ws_port}")

    # ── asyncio 主循环 ──────────────────────────

    def _run_loop(self) -> None:
        asyncio.set_event_loop(self._loop)
        self._loop.run_until_complete(self._main())

    async def _main(self) -> None:
        await websockets.serve(self._ws_handler, "0.0.0.0", self._ws_port)
        self.get_logger().info("WebSocket 服务已就绪，等待连接...")
        await asyncio.Future()  # 永久运行

    # ── 唤醒打断 ────────────────────────────────

    def _on_wakeup_interrupt(self, msg: String) -> None:
        try:
            data = json.loads(msg.data)
        except json.JSONDecodeError:
            return
        if not (data.get("is_wakeup", False) or data.get("msg_type") == "wakeup_detail"):
            return

        self._muted_until = time.time() + 10.0  # 静默 10s，等问候语播完

        # 如果当前正在播放优先级消息（问候语），不要打断
        if self._current_is_priority:
            self.get_logger().info("[TTS] 当前正在播放问候语，不打断")
            return

        proc = self._play_proc
        if proc and proc.poll() is None:
            proc.kill()
            self.get_logger().info("[TTS] 唤醒词打断，已终止当前播放")

        task = self._current_tts_task
        if task and not task.done():
            self._loop.call_soon_threadsafe(task.cancel)

    # ── WebSocket 服务端（接收 Brain 文本）──────

    async def _ws_handler(self, websocket) -> None:
        client = websocket.remote_address
        self.get_logger().info(f"Brain 已连接: {client}")
        try:
            async for message in websocket:
                try:
                    data = json.loads(message)
                    text = data.get("text", "").strip()
                except (json.JSONDecodeError, AttributeError):
                    data = {}
                    text = str(message).strip()

                priority = isinstance(data, dict) and data.get("priority", False)
                msg_type = data.get("type", "") if isinstance(data, dict) else ""

                if msg_type == "stop":
                    self.get_logger().info("[TTS] 收到 stop 指令，中断当前播放")
                    proc = self._play_proc
                    if proc and proc.poll() is None:
                        proc.kill()
                    task = self._current_tts_task
                    if task and not task.done():
                        task.cancel()
                    continue

                if text or priority:
                    self._t_tts_receive = time.time()
                    if not priority and time.time() < self._muted_until:
                        self.get_logger().info("[TTS] 静默期内，丢弃消息")
                        continue
                    self._current_is_priority = priority  # 标记当前消息优先级
                    coro = self._play_greeting() if priority else self._synthesize_and_publish(text)
                    task = self._loop.create_task(coro)
                    self._current_tts_task = task
                    try:
                        await task
                    except asyncio.CancelledError:
                        pass
                    finally:
                        self._current_tts_task = None
                        self._current_is_priority = False  # 清除优先级标记
                        if priority:
                            self._muted_until = 0.0  # 问候语播完，解除静默
        except WebSocketException:
            pass
        finally:
            self.get_logger().info(f"Brain 已断开: {client}")

    # ── aplay 直出扬声器 ────────────────────────

    def _play_pcm(self, pcm_bytes: bytes) -> None:
        proc = subprocess.Popen(
            ["aplay", "-r", str(SAMPLE_RATE), "-f", "S16_LE", "-c", "1", "-t", "raw", "-"],
            stdin=subprocess.PIPE,
        )
        self._play_proc = proc
        proc.communicate(input=pcm_bytes)
        self._play_proc = None

    # ── 本地问候语播放 ───────────────────────────

    async def _play_greeting(self) -> None:
        t_start = time.time()
        self.get_logger().info("[TTS] 播放本地问候语")
        pcm_bytes = GREETING_PCM.read_bytes()
        t_loaded = time.time()
        elapsed_load = (t_loaded - t_start) * 1000
        self.get_logger().info(f"[PERF] 问候语加载: {elapsed_load:.1f}ms")

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._play_pcm, pcm_bytes)
        t_done = time.time()
        elapsed_play = (t_done - t_loaded) * 1000
        elapsed_total = (t_done - self._t_tts_receive) * 1000 if self._t_tts_receive > 0 else 0
        self.get_logger().info(f"[PERF] 问候语播放: {elapsed_play:.1f}ms")
        self.get_logger().info(f"[PERF] 问候语总时间: {elapsed_total:.1f}ms")
        self.get_logger().info("[TTS] 问候语播放完成")

    # ── BigTTS HTTP 合成 ────────────────────────

    async def _synthesize_and_publish(self, text: str) -> None:
        t_start = time.time()
        self.get_logger().info(f"[TTS] 合成: {text!r}")

        payload = {
            "app": self._tts_app,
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
        req_headers = {
            "Content-Type": "application/json",
            "Authorization": self._tts_auth,
        }

        loop = asyncio.get_event_loop()
        try:
            resp = await loop.run_in_executor(
                None,
                lambda: requests.post(
                    BIGTTS_URL, json=payload, headers=req_headers, timeout=15
                ),
            )
            if not resp.ok:
                self.get_logger().error(
                    f"[TTS] HTTP {resp.status_code}: {resp.text}"
                )
                return
            result = resp.json()
        except Exception as e:
            self.get_logger().error(f"[TTS] HTTP 请求失败: {e}")
            return

        if result.get("code") != 3000:
            self.get_logger().error(
                f"[TTS] API 错误 code={result.get('code')}: {result.get('message')}"
            )
            return

        pcm_bytes = base64.b64decode(result["data"])
        t_api_done = time.time()
        elapsed_api = (t_api_done - t_start) * 1000
        self.get_logger().info(f"[PERF] TTS合成: {elapsed_api:.1f}ms")
        self.get_logger().info(f"[TTS] 收到 PCM {len(pcm_bytes)} bytes，开始播放")

        loop = asyncio.get_event_loop()
        await loop.run_in_executor(None, self._play_pcm, pcm_bytes)

        t_done = time.time()
        elapsed_play = (t_done - t_api_done) * 1000
        elapsed_total = (t_done - self._t_tts_receive) * 1000 if self._t_tts_receive > 0 else 0
        self.get_logger().info(f"[PERF] 播放时间: {elapsed_play:.1f}ms")
        self.get_logger().info(f"[PERF] TTS总时间: {elapsed_total:.1f}ms")
        self.get_logger().info("[TTS] 播放完成")


# ─────────────────────────────────────────────
# 入口
# ─────────────────────────────────────────────

def main(args=None):
    rclpy.init(args=args)
    node = TalkServer()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == "__main__":
    main()
