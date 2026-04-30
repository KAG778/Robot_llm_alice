"""ASR Bridge Node — 语音识别桥接节点

数据流:
    xf_avvtn
      ├─ wakeup_result [std_msgs/String] → 触发 ASR 会话
      └─ audio_stream  [task_interfaces/msg/AudioData] → 推流 PCM (16kHz 16bit 单声道)
                                ↓
                     VolcASRClient (BigASR v3 /api/v3/sauc/bigmodel)
                                ↓ is_final=True
                     POST /api/run (brain upstream)
"""

from __future__ import annotations

import asyncio
import gzip
import json
import os
import struct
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

from task_interfaces.msg import AudioData

load_dotenv(Path(get_package_share_directory("skill_servers")) / ".env")

# ──────────────────────────────────────────────────────────────────────────────
# 配置
# ──────────────────────────────────────────────────────────────────────────────

ASR_WS_URL         = os.getenv("ASR_WS_URL",
                                "wss://openspeech.bytedance.com/api/v3/sauc/bigmodel")
BRAIN_UPSTREAM_URL = os.getenv("BRAIN_UPSTREAM_URL", "http://localhost:8001/api/run")
TALK_WS_URL        = os.getenv("TALK_WS_URL", "ws://127.0.0.1:9090")

# v3 鉴权：App ID 放 X-Api-App-Key（不是 X-Api-App-ID）
_ASR_APP_KEY     = os.getenv("BIGTTS_APPID", "")
_ASR_ACCESS_KEY  = os.getenv("BIGTTS_TOKEN", "")
_ASR_RESOURCE_ID = os.getenv("ASR_RESOURCE_ID", "volc.bigasr.sauc.duration")

ASR_REQUEST_PAYLOAD = {
    "user": {"uid": "asr_bridge"},
    "audio": {
        "format":  "pcm",
        "codec":   "raw",
        "rate":    16000,
        "bits":    16,
        "channel": 1,
    },
    "request": {
        "model_name":       "bigmodel",
        "enable_itn":       True,
        "enable_punc":      True,
        "enable_ddc":       False,
        "show_utterances":  True,
        "enable_nonstream": False,
        "vad_silence_time": 800,
    },
}

# ──────────────────────────────────────────────────────────────────────────────
# v3 二进制协议
# ──────────────────────────────────────────────────────────────────────────────

_PROTOCOL_VERSION = 0b0001

_CLIENT_FULL_REQUEST  = 0b0001
_CLIENT_AUDIO_ONLY    = 0b0010
_SERVER_FULL_RESPONSE = 0b1001
_SERVER_ERROR         = 0b1111

_POS_SEQUENCE      = 0b0001   # 普通包，后跟 4 字节正序列号
_NEG_WITH_SEQUENCE = 0b0011   # 最后一包，后跟 4 字节负序列号

_JSON = 0b0001
_NONE = 0b0000
_GZIP = 0b0001


def _make_header(msg_type: int, flags: int, serial: int, compress: int) -> bytes:
    h = bytearray(4)
    h[0] = (_PROTOCOL_VERSION << 4) | 1
    h[1] = (msg_type << 4) | flags
    h[2] = (serial << 4) | compress
    h[3] = 0x00
    return bytes(h)


def _build_full_request(seq: int) -> bytes:
    header  = _make_header(_CLIENT_FULL_REQUEST, _POS_SEQUENCE, _JSON, _GZIP)
    payload = gzip.compress(json.dumps(ASR_REQUEST_PAYLOAD).encode())
    frame   = bytearray(header)
    frame.extend(struct.pack(">i", seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _build_audio_frame(seq: int, pcm: bytes, is_last: bool) -> bytes:
    flags   = _NEG_WITH_SEQUENCE if is_last else _POS_SEQUENCE
    header  = _make_header(_CLIENT_AUDIO_ONLY, flags, _NONE, _GZIP)
    payload = gzip.compress(pcm)
    frame   = bytearray(header)
    frame.extend(struct.pack(">i", -seq if is_last else seq))
    frame.extend(struct.pack(">I", len(payload)))
    frame.extend(payload)
    return bytes(frame)


def _parse_response(raw: bytes) -> dict:
    if not isinstance(raw, (bytes, bytearray)) or len(raw) < 4:
        return {}

    header_size     = raw[0] & 0x0f
    msg_type        = raw[1] >> 4
    flags           = raw[1] & 0x0f
    serial_method   = raw[2] >> 4
    compress_method = raw[2] & 0x0f
    payload         = raw[header_size * 4:]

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
        payload = payload[4:]   # 跳过 payload_size 字段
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


# ──────────────────────────────────────────────────────────────────────────────
# BigASR v3 WebSocket 客户端
# ──────────────────────────────────────────────────────────────────────────────

class VolcASRClient:

    def __init__(self, on_final_result, on_session_end=None, logger=None):
        self._on_final_result  = on_final_result
        self._on_session_end   = on_session_end   # 超时或异常结束时回调
        self._logger           = logger
        self._ws              = None
        self._running         = False
        self._seq             = 1

    def _log(self, msg: str, level: str = "info"):
        print(f"[ASR/{level.upper()}] {msg}", flush=True)
        if self._logger:
            try:
                getattr(self._logger, level)(msg)
            except Exception:
                pass

    async def start(self):
        headers = {
            "X-Api-App-Key":     _ASR_APP_KEY,
            "X-Api-Access-Key":  _ASR_ACCESS_KEY,
            "X-Api-Resource-Id": _ASR_RESOURCE_ID,
            "X-Api-Request-Id":  str(uuid.uuid4()),
        }
        self._log(f"连接 BigASR v3: {ASR_WS_URL}")

        try:
            self._ws = await asyncio.wait_for(
                websockets.connect(ASR_WS_URL, additional_headers=headers, ping_interval=None),
                timeout=10,
            )
        except Exception as e:
            self._log(f"连接失败: {type(e).__name__}: {e}", level="error")
            if self._on_session_end:
                threading.Thread(target=self._on_session_end, daemon=True).start()
            return

        self._running = True
        self._log("连接成功，发送 Full Client Request...")

        try:
            await self._ws.send(_build_full_request(self._seq))
            self._seq += 1
            resp = _parse_response(await asyncio.wait_for(self._ws.recv(), timeout=10))
            self._log(f"握手响应: {resp}")
            if resp.get("message_type") == _SERVER_ERROR:
                self._log(f"服务端错误 code={resp.get('code')}", level="error")
                self._running = False
                if self._on_session_end:
                    threading.Thread(target=self._on_session_end, daemon=True).start()
                return
        except Exception as e:
            self._log(f"握手失败: {type(e).__name__}: {e}", level="error")
            self._running = False
            if self._on_session_end:
                threading.Thread(target=self._on_session_end, daemon=True).start()
            return

        asyncio.ensure_future(self._recv_loop())

    async def push_audio(self, pcm: bytes):
        if not self._running or self._ws is None or not pcm:
            return
        try:
            await self._ws.send(_build_audio_frame(self._seq, pcm, is_last=False))
            self._seq += 1
        except Exception as e:
            self._log(f"push_audio 失败: {e}", level="error")
            self._running = False

    async def finish(self):
        if not self._running or self._ws is None:
            return
        self._running = False
        try:
            await self._ws.send(_build_audio_frame(self._seq, b"\x00" * 320, is_last=True))
        except Exception:
            pass
        try:
            await self._ws.close()
        except Exception:
            pass

    async def _recv_loop(self):
        got_result = False
        try:
            while self._running:
                try:
                    raw = await asyncio.wait_for(self._ws.recv(), timeout=30.0)
                except asyncio.TimeoutError:
                    self._log("接收超时（30s），重置为等待唤醒", level="warn")
                    break
                except websockets.exceptions.ConnectionClosed:
                    self._log("服务端已关闭连接", level="info")
                    break
                data = _parse_response(raw)
                self._log(f"← {data}")
                if self._handle_response(data):
                    got_result = True
                    break
        except Exception as e:
            self._log(f"recv_loop 异常: {e}", level="error")
        finally:
            self._running = False
            if not got_result and self._on_session_end:
                threading.Thread(target=self._on_session_end, daemon=True).start()

    def _handle_response(self, data: dict) -> bool:
        """返回 True 表示已拿到最终识别结果。"""
        payload_msg = data.get("payload_msg")
        if not isinstance(payload_msg, dict):
            return False

        result = payload_msg.get("result", {})
        if not isinstance(result, dict):
            return False

        text     = result.get("text", "").strip()
        is_final = result.get("is_final", False)

        if is_final:
            self._running = False
            if text:
                self._on_final_result(text)
            return True

        for utt in result.get("utterances", []):
            if utt.get("definite", False):
                t = utt.get("text", "").strip()
                if t:
                    self._running = False
                    self._on_final_result(t)
                    return True

        return False


# ──────────────────────────────────────────────────────────────────────────────
# ROS2 节点
# ──────────────────────────────────────────────────────────────────────────────

class AsrBridgeNode(Node):

    def __init__(self):
        super().__init__("asr_bridge_node")

        self._asr_client: VolcASRClient | None = None
        self._is_listening                     = False
        self._session_timer: threading.Timer | None = None
        self._loop = asyncio.new_event_loop()
        self._loop_thread = threading.Thread(target=self._run_loop, daemon=True)
        self._loop_thread.start()

        # 性能测试时间戳
        self._t_wakeup = 0.0
        self._t_asr_start = 0.0
        self._t_brain_send = 0.0

        _reliable_qos = QoSProfile(
            reliability=ReliabilityPolicy.RELIABLE,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        _be_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10,
        )
        self.create_subscription(String,    "wakeup_result", self._on_wakeup, _reliable_qos)
        self.create_subscription(AudioData, "audio_stream",  self._on_audio,  _be_qos)

        self.get_logger().info("AsrBridgeNode 已启动，等待唤醒词...")

    def _on_wakeup(self, msg: String):
        try:
            data = json.loads(msg.data)
        except json.JSONDecodeError:
            return
        is_wakeup = (
            data.get("is_wakeup", False) or
            data.get("msg_type") == "wakeup_detail"
        )
        if not is_wakeup:
            return
        if self._is_listening:
            self.get_logger().warn("已在 ASR 监听中，忽略重复唤醒")
            return
        self._t_wakeup = time.time()
        self.get_logger().info("检测到唤醒词，启动 BigASR v3 会话...")
        threading.Thread(target=self._send_greeting, daemon=True).start()
        self._start_asr_session()

    def _send_greeting(self):
        import socket, ssl as _ssl
        try:
            url = TALK_WS_URL  # ws://127.0.0.1:9090
            host = url.split("//")[1].split(":")[0]
            port = int(url.split(":")[-1].split("/")[0])
            payload = json.dumps({"priority": True}, ensure_ascii=False)
            # 手动 WebSocket 握手 (纯 socket，避免 asyncio 冲突)
            sock = socket.create_connection((host, port), timeout=5)
            import base64, hashlib, os as _os
            key = base64.b64encode(_os.urandom(16)).decode()
            handshake = (
                f"GET / HTTP/1.1\r\n"
                f"Host: {host}:{port}\r\n"
                f"Upgrade: websocket\r\n"
                f"Connection: Upgrade\r\n"
                f"Sec-WebSocket-Key: {key}\r\n"
                f"Sec-WebSocket-Version: 13\r\n\r\n"
            )
            sock.sendall(handshake.encode())
            resp = sock.recv(1024)
            if b"101" not in resp:
                self.get_logger().warn(f"问候语 WS 握手失败: {resp[:80]}")
                sock.close()
                return
            # 发送文本帧
            data = payload.encode("utf-8")
            frame = bytearray()
            frame.append(0x81)  # FIN + text opcode
            length = len(data)
            mask_key = _os.urandom(4)
            if length < 126:
                frame.append(0x80 | length)
            elif length < 65536:
                frame.append(0x80 | 126)
                frame.extend(length.to_bytes(2, "big"))
            else:
                frame.append(0x80 | 127)
                frame.extend(length.to_bytes(8, "big"))
            frame.extend(mask_key)
            frame.extend(b ^ mask_key[i % 4] for i, b in enumerate(data))
            sock.sendall(bytes(frame))
            sock.close()
            self.get_logger().info("问候语已发送")
        except Exception as e:
            self.get_logger().warn(f"问候语发送失败: {e}")

    def _on_audio(self, msg: AudioData):
        if not self._is_listening or self._loop is None or self._asr_client is None:
            return
        pcm = bytes(msg.data)
        if pcm:
            asyncio.run_coroutine_threadsafe(self._asr_client.push_audio(pcm), self._loop)

    def _start_asr_session(self):
        self._t_asr_start = time.time()
        if self._t_wakeup > 0:
            elapsed = (self._t_asr_start - self._t_wakeup) * 1000
            self.get_logger().info(f"[PERF] 唤醒响应: {elapsed:.1f}ms")
        self._is_listening = True
        self._asr_client = VolcASRClient(
            on_final_result=self._on_asr_result,
            on_session_end=self._stop_asr_session,
            logger=self.get_logger(),
        )
        asyncio.run_coroutine_threadsafe(self._asr_client.start(), self._loop)
        self._session_timer = threading.Timer(30.0, self._on_session_timeout)
        self._session_timer.daemon = True
        self._session_timer.start()

    def _on_session_timeout(self):
        self.get_logger().warn("ASR 会话超时（30s），强制结束")
        self._stop_asr_session()

    def _stop_asr_session(self):
        if not self._is_listening:
            return
        self._is_listening = False
        if self._session_timer:
            self._session_timer.cancel()
            self._session_timer = None
        client = self._asr_client
        self._asr_client = None
        if client:
            asyncio.run_coroutine_threadsafe(client.finish(), self._loop)
        self.get_logger().info("ASR 会话已关闭，等待下次唤醒")

    def _run_loop(self):
        asyncio.set_event_loop(self._loop)
        self._loop.run_forever()

    def _on_asr_result(self, text: str):
        t_asr_result = time.time()
        if self._t_asr_start > 0:
            elapsed = (t_asr_result - self._t_asr_start) * 1000
            self.get_logger().info(f"[PERF] ASR总时间: {elapsed:.1f}ms")
        self.get_logger().info(f"ASR 识别结果: 「{text}」")
        threading.Thread(target=self._finish_and_post, args=(text,), daemon=True).start()

    def _finish_and_post(self, text: str):
        self._stop_asr_session()
        self._post_to_brain(text)

    def _post_to_brain(self, text: str):
        payload = {"instruction": text, "instruction_type": "voice"}
        self._t_brain_send = time.time()
        try:
            resp = requests.post(BRAIN_UPSTREAM_URL, json=payload, timeout=60.0)
            t_brain_response = time.time()
            elapsed = (t_brain_response - self._t_brain_send) * 1000
            self.get_logger().info(f"[PERF] Brain处理: {elapsed:.1f}ms")
            if resp.status_code == 200:
                self.get_logger().info(f"已发送至 brain: 「{text}」")
            else:
                self.get_logger().error(
                    f"brain 返回异常: HTTP {resp.status_code} — {resp.text}")
        except requests.RequestException as e:
            self.get_logger().error(f"POST {BRAIN_UPSTREAM_URL} 失败: {e}")

    def destroy_node(self):
        self._stop_asr_session()
        self._loop.call_soon_threadsafe(self._loop.stop)
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = AsrBridgeNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        if rclpy.ok():
            node.destroy_node()
            rclpy.shutdown()


if __name__ == "__main__":
    main()
