import asyncio
from .huoshan_chat import DialogSession, ChatCallbackMsg
from . import config

class HuoshanChat:
    def __init__(self, logger = None):
        self.session = None
        self.logger = logger

    async def start(self, callback):
        """异步启动对话会话"""
        if self.session is not None and self.session.is_running:
            self.logger.info("HuoshanChat session already exists and is running.")
            return

        try:
            self.logger.info("Starting new HuoshanChat DialogSession...")
            # 使用 stream 模式
            self.session = DialogSession(
                ws_config=config.ws_connect_config, 
                output_audio_format='pcm', 
                audio_file_path='',
                mod='audio',
                recv_timeout=10,
                logger=self.logger
            )
            # 这里的 start 是 DialogSession 的 async start
            await self.session.start(callback)
        except Exception as e:
            self.logger.error(f"Failed to start HuoshanChat DialogSession: {e}")
            if self.session:
                self.session.is_running = False
            raise

    def push_audio(self, audio_data: bytes):
        """推送音频数据到会话"""
        if self.session and self.session.is_running:
            self.session.push_audio(audio_data)
        else:
            if not self.session:
                self.logger.warn("Cannot push audio: session is None")
            elif not self.session.is_running:
                self.logger.warn("Cannot push audio: session is not running")

    async def say_hello(self):
        """触发会话打招呼"""
        if self.session:
            await self.session.say_hello()

    def stop(self):
        """停止会话"""
        if self.session:
            self.logger.info("Stopping HuoshanChat session...")
            self.session.stop()
            self.session = None
