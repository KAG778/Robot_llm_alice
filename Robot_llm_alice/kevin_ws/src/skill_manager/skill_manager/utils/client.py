"""客户端 - 通过HTTP发送JSON消息到服务器"""

from __future__ import annotations

import json
from typing import Any, Optional

import requests


class SkillManagerClient:
    """技能管理器客户端 - 通过HTTP发送JSON消息"""

    def __init__(self, host: str = "localhost", port: int = 8090, timeout: int = 10):
        """
        初始化客户端

        Args:
            host: 服务器地址
            port: 服务器端口
            timeout: 请求超时时间（秒）
        """
        self.host = host
        self.port = port
        self.timeout = timeout
        self.base_url = f"http://{host}:{port}"

    def send_message(
        self,
        message_type: str,
        data: dict[str, Any],
        priority: int = 0
    ) -> dict[str, Any]:
        """
        发送JSON消息到服务器

        Args:
            message_type: 消息类型
            data: 消息数据
            priority: 优先级

        Returns:
            服务器响应

        Raises:
            requests.RequestException: 请求失败
        """
        url = f"{self.base_url}/message"
        payload = {
            "message_type": message_type,
            "data": data,
            "priority": priority
        }

        try:
            response = requests.post(
                url,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            print(f"Failed to send message: {e}")
            raise

    def send_json_file(self, file_path: str, message_type: str = "file_data") -> dict[str, Any]:
        """
        读取JSON文件并发送到服务器

        Args:
            file_path: JSON文件路径
            message_type: 消息类型

        Returns:
            服务器响应
        """
        try:
            with open(file_path, 'r', encoding='utf-8') as f:
                data = json.load(f)

            return self.send_message(message_type, data)

        except FileNotFoundError:
            print(f"File not found: {file_path}")
            raise
        except json.JSONDecodeError as e:
            print(f"Invalid JSON file: {e}")
            raise

    def get_status(self) -> dict[str, Any]:
        """
        获取服务器状态

        Returns:
            服务器状态信息
        """
        url = f"{self.base_url}/status"

        try:
            response = requests.get(url, timeout=self.timeout)
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            print(f"Failed to get status: {e}")
            raise

    def clear_queue(self) -> dict[str, Any]:
        """
        清空服务器消息队列

        Returns:
            清空结果
        """
        url = f"{self.base_url}/clear_queue"

        try:
            response = requests.post(url, timeout=self.timeout)
            response.raise_for_status()
            return response.json()

        except requests.exceptions.RequestException as e:
            print(f"Failed to clear queue: {e}")
            raise

    def ping(self) -> bool:
        """
        检查服务器是否可达

        Returns:
            True if server is reachable, False otherwise
        """
        url = f"{self.base_url}/"

        try:
            response = requests.get(url, timeout=self.timeout)
            return response.status_code == 200
        except requests.exceptions.RequestException:
            return False

    def add_skill(
        self,
        skill_id: str,
        skill_name: str,
        params: dict[str, Any],
        dependencies: Optional[list[str]] = None,
        max_retries: int = 3
    ) -> dict[str, Any]:
        """
        添加技能到队列

        Args:
            skill_id: 技能ID
            skill_name: 技能名称
            params: 技能参数
            dependencies: 依赖的技能ID列表
            max_retries: 最大重试次数

        Returns:
            服务器响应
        """
        data = {
            "skill_id": skill_id,
            "skill_name": skill_name,
            "params": params,
            "dependencies": dependencies or [],
            "max_retries": max_retries
        }

        return self.send_message("add_skill", data, priority=5)

    def cancel_skill(self, skill_id: str) -> dict[str, Any]:
        """
        取消技能

        Args:
            skill_id: 技能ID

        Returns:
            服务器响应
        """
        data = {"skill_id": skill_id}
        return self.send_message("cancel_skill", data, priority=10)

    def get_skill_status(self, skill_id: str) -> dict[str, Any]:
        """
        查询技能状态

        Args:
            skill_id: 技能ID

        Returns:
            服务器响应
        """
        data = {"skill_id": skill_id}
        return self.send_message("get_skill_status", data, priority=1)

    def batch_send_json_files(self, file_paths: list[str], message_type: str = "batch_data") -> list[dict[str, Any]]:
        """
        批量发送多个JSON文件（非连续）

        Args:
            file_paths: JSON文件路径列表
            message_type: 消息类型

        Returns:
            服务器响应列表
        """
        results = []

        for file_path in file_paths:
            try:
                result = self.send_json_file(file_path, message_type)
                results.append({
                    "file": file_path,
                    "success": True,
                    "response": result
                })
                print(f"Successfully sent: {file_path}")

            except Exception as e:
                results.append({
                    "file": file_path,
                    "success": False,
                    "error": str(e)
                })
                print(f"Failed to send {file_path}: {e}")

        return results


# 便捷函数
def create_client(host: str = "localhost", port: int = 8090) -> SkillManagerClient:
    """创建客户端实例"""
    return SkillManagerClient(host=host, port=port)


def send_json(
    data: dict[str, Any],
    message_type: str = "data",
    host: str = "localhost",
    port: int = 8090
) -> dict[str, Any]:
    """
    便捷函数：发送JSON数据

    Args:
        data: JSON数据
        message_type: 消息类型
        host: 服务器地址
        port: 服务器端口

    Returns:
        服务器响应
    """
    client = create_client(host, port)
    return client.send_message(message_type, data)


def send_json_file(
    file_path: str,
    message_type: str = "file_data",
    host: str = "localhost",
    port: int = 8090
) -> dict[str, Any]:
    """
    便捷函数：发送JSON文件

    Args:
        file_path: JSON文件路径
        message_type: 消息类型
        host: 服务器地址
        port: 服务器端口

    Returns:
        服务器响应
    """
    client = create_client(host, port)
    return client.send_json_file(file_path, message_type)


if __name__ == "__main__":
    # 示例用法
    client = create_client(host="localhost", port=8090)

    # 检查服务器连接
    if client.ping():
        print("Server is reachable")

        # 发送JSON消息
        response = client.send_message(
            message_type="test",
            data={"message": "Hello from client"},
            priority=1
        )
        print(f"Response: {response}")

        # 获取服务器状态
        status = client.get_status()
        print(f"Server status: {status}")

    else:
        print("Server is not reachable")
