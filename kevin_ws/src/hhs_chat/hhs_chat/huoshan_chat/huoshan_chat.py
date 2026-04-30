import asyncio
import queue
import random
import signal
import sys
import threading
import time
import uuid
import wave
from typing import Optional, Dict, Any

from . import config
from .realtime_dialog_client import RealtimeDialogClient
from dataclasses import dataclass

@dataclass
class ChatCallbackMsg:
    msg_type:str = ""
    msg_data:str = ""
    audio_data:bytes = b""

class DialogSession:
    """对话会话管理类"""
    is_audio_file_input: bool
    mod: str

    def __init__(self, ws_config: Dict[str, Any], output_audio_format: str = "pcm", audio_file_path: str = "",
                 mod: str = "audio", recv_timeout: int = 10, logger = None):
        self.audio_file_path = audio_file_path
        self.recv_timeout = recv_timeout
        self.is_audio_file_input = self.audio_file_path != ""
        self.say_hello_over_event = asyncio.Event()
        self.mod = mod
        self.logger = logger
        self.callback = None
        self.session_id = str(uuid.uuid4())
        self.client = RealtimeDialogClient(config=ws_config, session_id=self.session_id,
                                           output_audio_format=output_audio_format, mod=mod, 
                                           recv_timeout=recv_timeout, logger=logger)
        if output_audio_format == "pcm_s16le":
            config.output_audio_config["format"] = "pcm_s16le"

        self.is_running = True
        self.is_session_finished = False
        self.is_user_querying = False
        self.is_sending_chat_tts_text = False
        self.audio_buffer = b''
        self.input_audio_queue = asyncio.Queue()

        # signal.signal(signal.SIGINT, self._keyboard_signal)
        self.audio_queue = queue.Queue()

        self.logger.info("Initializing DialogSession in mode: " + self.mod)
        self.is_recording = True
        self.is_playing = False

    def handle_server_response(self, response: Dict[str, Any]) -> None:
        if response == {}:
            return
        """处理服务器响应"""
        m_type = response.get('message_type')
        # self.logger.info(f"m_type: {m_type}")
        if not m_type:
            return

        if m_type == 'SERVER_ACK' and isinstance(response.get('payload_msg'), bytes):
            if self.is_sending_chat_tts_text:
                return
            audio_data = response['payload_msg']
            if not self.is_audio_file_input:
                self.audio_queue.put(audio_data)
            self.audio_buffer += audio_data
            msg = ChatCallbackMsg()
            msg.msg_type = "AUDIO_DATA"
            msg.audio_data = audio_data
            self.callback(msg)
            
        elif response['message_type'] == 'SERVER_FULL_RESPONSE':
            # self.logger.info(f"服务器响应: {response}")
            event = response.get('event')
            payload_msg = response.get('payload_msg', {})
            # self.logger.info(f"event: {event}")
            #模型识别出音频流中的首字返回的事件，用于打断客户端的播报
            if event == 450:
                self.logger.info(f"清空缓存音频: {response['session_id']}")
                while not self.audio_queue.empty():
                    try:
                        self.audio_queue.get_nowait()
                    except queue.Empty:
                        continue
                self.is_user_querying = True
                msg = ChatCallbackMsg()
                msg.msg_type = "ASRInfo_START"
                self.callback(msg)
                
            #合成音频的起始事件
            if event == 350:
                msg = ChatCallbackMsg()
                msg.msg_type = "TTSSentenceStart"
                self.callback(msg)
            if event == 350 and self.is_sending_chat_tts_text and payload_msg.get("tts_type") in ["chat_tts_text", "external_rag"]:
                while not self.audio_queue.empty():
                    try:
                        self.audio_queue.get_nowait()
                    except queue.Empty:
                        continue
                self.is_sending_chat_tts_text = False
            if event == 351:
                msg = ChatCallbackMsg()
                msg.msg_type = "TTSSentenceEnd"
                self.callback(msg)

            if event == 359:
                self.is_user_querying = False
                msg = ChatCallbackMsg()
                msg.msg_type = "TTSEnded"
                self.callback(msg)

            #模型认为用户说话结束的事件
            if event == 459:
                self.is_user_querying = False
                msg = ChatCallbackMsg()
                msg.msg_type = "ASREnded"
                self.callback(msg)

            if event == 550:
                msg = ChatCallbackMsg()
                msg.msg_type = "ChatResponse"
                msg.msg_data = payload_msg.get("content")
                self.callback(msg)

            if event == 559:
                msg = ChatCallbackMsg()
                msg.msg_type = "ChatEnded"
                self.callback(msg)

        elif response['message_type'] == 'SERVER_ERROR':
            self.logger.error(f"服务器错误: {response['payload_msg']}")
            msg = ChatCallbackMsg()
            msg.msg_type = "SERVER_ERROR"
            msg.msg_data = response['payload_msg']
            self.callback(msg)
            raise Exception("服务器错误")

    async def trigger_chat_tts_text(self):
        """概率触发发送ChatTTSText请求"""
        self.logger.info("hit ChatTTSText event, start sending...")
        await self.client.chat_tts_text(
            is_user_querying=self.is_user_querying,
            start=True,
            end=False,
            content="这是查询到外部数据之前的安抚话术。",
        )
        await self.client.chat_tts_text(
            is_user_querying=self.is_user_querying,
            start=False,
            end=True,
            content="",
        )

    async def send_chat_tts_text(self, text: str):
        """概率触发发送ChatTTSText请求"""
        self.logger.info(f"hit ChatTTSText event, start sending... {text}")
        await self.client.chat_tts_text(
            is_user_querying=self.is_user_querying,
            start=True,
            end=False,
            content=text,
        )
        await self.client.chat_tts_text(
            is_user_querying=self.is_user_querying,
            start=False,
            end=True,
            content="",
        )
    async def trigger_chat_rag_text(self):
        # await asyncio.sleep(5) # 模拟查询外部RAG的耗时，这里为了不影响GTA安抚话术的播报，直接sleep 5秒
        print("hit ChatRAGText event, start sending...")
        await self.client.chat_rag_text(self.is_user_querying, external_rag='[{"title":"朱丽叶的电量","content":"朱丽叶电量是80%"}]')

    def _keyboard_signal(self, sig, frame):
        print(f"receive keyboard Ctrl+C")
        self.stop()

    async def say_hello(self):
        """发送打招呼消息"""
        try:
            await self.client.say_hello()
            self.logger.info("已发送打招呼...")
        except Exception as e:
            self.logger.error(f"Say hello failed: {e}")

    def stop(self):
        self.logger.info("Stopping DialogSession...")
        self.is_recording = False
        self.is_playing = False
        self.is_running = False

    def push_audio(self, audio_data: bytes):
        """外部推送音频数据"""
        try:
            # 使用 loop.call_soon_threadsafe 确保跨线程安全
            # 但这里 DialogSession 是在 asyncio 循环中运行的，
            # 如果 push_audio 被从非 asyncio 线程调用，需要注意。
            # 不过目前的架构是 chat_node 通过 self.loop.call_soon_threadsafe 调用这个方法。
            self.input_audio_queue.put_nowait(audio_data)
        except Exception as e:
            self.logger.error(f'push_audio error：{e}')

    async def receive_loop(self):
        try:
            while True:
                response = await self.client.receive_server_response()
                self.handle_server_response(response)
                if 'event' in response and (response['event'] == 152 or response['event'] == 153):
                    self.logger.info(f"receive session finished event: {response['event']}")
                    self.is_session_finished = True
                    break
                if 'event' in response and response['event'] == 359:
                    if self.is_audio_file_input:
                        self.logger.info(f"receive tts ended event")
                        self.is_session_finished = True
                        break
                    else:
                        if not self.say_hello_over_event.is_set():
                            self.logger.info(f"receive tts sayhello ended event")
                            self.say_hello_over_event.set()
                        if self.mod == "text":
                            self.logger.info("请输入内容：")

        except asyncio.CancelledError:
            self.logger.info("接收任务已取消")
        except Exception as e:
            self.logger.error(f"接收消息错误: {e}")
        finally:
            self.stop()
            self.is_session_finished = True

    async def process_audio_file(self) -> None:
        await self.process_audio_file_input(self.audio_file_path)

    async def process_text_input(self) -> None:
        await self.say_hello_over_event.wait()

        """主逻辑：处理文本输入和WebSocket通信"""
        # 确保连接最终关闭
        try:
            # 启动输入监听线程
            input_queue = queue.Queue()
            input_thread = threading.Thread(target=self.input_listener, args=(input_queue,), daemon=True)
            input_thread.start()
            # 主循环：处理输入和上下文结束
            while self.is_running:
                try:
                    # 检查是否有输入（非阻塞）
                    input_str = input_queue.get_nowait()
                    if input_str is None:
                        # 输入流关闭
                        self.logger.info("Input channel closed")
                        break
                    if input_str:
                        # 发送输入内容
                        await self.client.chat_text_query(input_str)
                except queue.Empty:
                    # 无输入时短暂休眠
                    await asyncio.sleep(0.1)
                except Exception as e:
                    self.logger.error(f"Main loop error: {e}")
                    break
        finally:
            self.logger.info("exit text input")

    async def process_silence_audio(self) -> None:
        """发送静音音频"""
        silence_data = b'\x00' * 320
        await self.client.task_request(silence_data)

    async def process_microphone_input(self) -> None:
        self.logger.info("正在接收并在后台处理外部音频流:recording:"+str(self.is_recording)+",  running:"+str(self.is_running))
        while self.is_recording and self.is_running:
            try:
                # 使用 timeout 避免永久阻塞，方便响应停止信号
                try:
                    audio_data = await asyncio.wait_for(self.input_audio_queue.get(), timeout=0.1)
                except asyncio.TimeoutError:
                    continue

                if audio_data is None:
                    break

                await self.client.task_request(audio_data)
            except Exception as e:
                self.logger.error(f"处理外部音频流过程中出错: {e}")
                await asyncio.sleep(0.01)
        self.logger.info("外部音频流处理循环已退出")

    async def start(self, callback) -> None:
        """启动对话会话"""
        self.callback = callback
        try:
            self.logger.info("Starting DialogSession connection...")
            await asyncio.wait_for(self.client.connect(), timeout=15)
            self.logger.info("DialogSession connected successfully")
            await self.say_hello()
            if self.mod == "text":
                receive_task = asyncio.create_task(self.receive_loop())
                input_task = asyncio.create_task(self.process_text_input())
                await asyncio.gather(receive_task, input_task)
            else:
                receive_task = asyncio.create_task(self.receive_loop())
                mic_task = asyncio.create_task(self.process_microphone_input())
                self.logger.info("Waiting for microphone and receive tasks...")
                # 使用 check loop 而不是简单的 gather 可能会更灵活
                while self.is_running and not (receive_task.done() and mic_task.done()):
                    await asyncio.sleep(0.1)

            await self.client.finish_session()
            while not self.is_session_finished:
                await asyncio.sleep(0.1)
            await self.client.finish_connection()
            await asyncio.sleep(0.1)
            await self.client.close()
        except Exception as e:
            self.logger.error(f"会话错误: {e}")
        finally:
            pass


def save_input_pcm_to_wav(pcm_data: bytes, filename: str) -> None:
    """保存PCM数据为WAV文件"""
    with wave.open(filename, 'wb') as wf:
        wf.setnchannels(config.input_audio_config["channels"])
        wf.setsampwidth(2)  # paInt16 = 2 bytes
        wf.setframerate(config.input_audio_config["sample_rate"])
        wf.writeframes(pcm_data)


def save_output_to_file(audio_data: bytes, filename: str) -> None:
    """保存原始PCM音频数据到文件"""
    if not audio_data:
        self.logger.info("No audio data to save.")
        return
    try:
        with open(filename, 'wb') as f:
            f.write(audio_data)
    except IOError as e:
        self.logger.error(f"Failed to save pcm file: {e}")
