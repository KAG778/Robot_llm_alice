"""FastAPI通讯服务器 - 接收JSON消息"""

from __future__ import annotations

import asyncio
import json
import threading
from typing import Any, Callable, Optional

import uvicorn
from fastapi import FastAPI, HTTPException, Request
from pydantic import BaseModel


class MessageRequest(BaseModel):
    """消息请求模型"""
    message_type: str
    data: dict[str, Any]
    priority: Optional[int] = 0


class MessageResponse(BaseModel):
    """消息响应模型"""
    success: bool
    message: str
    data: Optional[dict[str, Any]] = None


class TalkDirectRequest(BaseModel):
    """直接 Talk 请求模型 - 供 Brain / LLM 输出直接调用"""
    text: str  # 要播报的文字；传空字符串表示停止当前语音


class SkillManagerServer:
    """技能管理器通讯服务器"""

    def __init__(self, host: str = "0.0.0.0", port: int = 9000,
                 message_callback: Optional[Callable] = None,
                 talk_callback: Optional[Callable] = None):
        self.host = host
        self.port = port
        self.app = FastAPI(title="Skill Manager Server")
        self.message_callback = message_callback
        self.talk_callback = talk_callback  # (text: str) -> None

        # 注册路由
        self._setup_routes()

    def _setup_routes(self):
        """设置API路由"""

        @self.app.get("/")
        async def root():
            """根路径 - 健康检查"""
            return {"status": "running", "service": "Skill Manager Server"}

        @self.app.post("/message")
        async def receive_message(request: Request):
            """接收JSON消息并调用回调函数 - 接收原始JSON"""
            try:
                # 获取原始JSON字符串
                raw_json = await request.body()
                message_json = raw_json.decode('utf-8')

                # 验证是否为有效JSON
                try:
                    json.loads(message_json)
                except json.JSONDecodeError:
                    raise HTTPException(status_code=400, detail="Invalid JSON format")

                # 后台线程执行，立即返回 200
                if self.message_callback:
                    threading.Thread(
                        target=self.message_callback,
                        args=(message_json,),
                        daemon=True
                    ).start()

                return {
                    "success": True,
                    "message": "Message received and processed"
                }

            except HTTPException:
                raise
            except Exception as e:
                raise HTTPException(status_code=500, detail=f"Failed to process message: {str(e)}")

        @self.app.get("/status")
        async def get_status():
            """获取服务器状态"""
            return {
                "callback_registered": self.message_callback is not None,
                "host": self.host,
                "port": self.port
            }

    def set_message_callback(self, callback: Callable):
        """设置消息回调函数"""
        self.message_callback = callback

    def run(self):
        """启动服务器"""
        print(f"Starting Skill Manager Server on {self.host}:{self.port}")
        uvicorn.run(
            self.app,
            host=self.host,
            port=self.port,
            log_level="info"
        )


# 便捷函数
def create_server(host: str = "0.0.0.0", port: int = 9000, message_callback: Optional[Callable] = None) -> SkillManagerServer:
    """创建服务器实例"""
    return SkillManagerServer(host=host, port=port, message_callback=message_callback)


def run_server(host: str = "0.0.0.0", port: int = 9000, message_callback: Optional[Callable] = None):
    """直接运行服务器"""
    server = create_server(host, port, message_callback)
    server.run()


if __name__ == "__main__":
    # 直接运行服务器
    run_server(host="127.0.0.1", port=9000)
