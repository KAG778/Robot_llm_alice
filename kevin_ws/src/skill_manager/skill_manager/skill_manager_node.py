"""ROS2节点封装 - 技能管理器（纯适配层）"""

from __future__ import annotations

import json
import os
import threading
import time
from typing import Any, Optional

import requests
import rclpy
from rclpy.node import Node
from std_msgs.msg import String

from .skill_manager import Skill, SkillManager, SkillStatus
from .utils.server import SkillManagerServer
from .utils.skill_client import SkillActionClient
from .utils.vlm_client import VLMClient


class SkillManagerNode(Node):
    """技能管理器ROS2节点 - 负责消息转接和ROS2通信"""

    def __init__(self):
        super().__init__('skill_manager_node')

        # 创建技能管理器（核心业务逻辑）
        self.skill_manager = SkillManager(
            manager_id='skill_manager_node',
            logger=self.get_logger()
        )

        # ROS2 Action客户端（每个skill路由到独立的action server）
        self.skill_action_client = SkillActionClient(
            node=self,
            topic_prefix='/skill'
        )

        # VLM 客户端（按需调用 Qwen 进行物体检测）
        self.vlm_client = VLMClient(
            node=self,
            qwen_endpoint='http://127.0.0.1:8080/v1/chat/completions',
            rgb_topic='/camera/camera/color/image_raw',
            depth_topic='/camera/camera/aligned_depth_to_color/image_raw',
            timeout=10.0
        )

        # ROS2话题发布器
        self.status_pub = self.create_publisher(String, '/skill/status', 10)
        self.result_pub = self.create_publisher(String, '/skill/result', 10)

        # 注册回调函数
        self.skill_manager.on_skill_completed = self._on_skill_completed
        self.skill_manager.on_skill_failed = self._on_skill_failed
        self.skill_manager.on_task_failure = self._on_task_failure
        self.skill_manager.on_task_completed = self._on_task_completed

        # HTTP服务器
        self.http_server = None
        self.server_thread = None
        self._start_http_server()

        # 当前任务ID
        self.current_task_id = ""

        self.get_logger().info('Skill Manager Node started (adapter layer)')

    # ============= HTTP服务器设置 =============

    def _start_http_server(self):
        """启动HTTP服务器"""
        try:
            self.http_server = SkillManagerServer(
                host="0.0.0.0",
                port=9000,
                message_callback=self._http_message_callback
            )

            self.server_thread = threading.Thread(
                target=self._run_server_thread,
                daemon=True
            )
            self.server_thread.start()

            self.get_logger().info('HTTP Server started on port 9000')

        except Exception as e:
            self.get_logger().error(f'Failed to start HTTP server: {e}')

    def _run_server_thread(self):
        """在线程中运行HTTP服务器"""
        try:
            self.http_server.run()
        except Exception as e:
            # 不能在子线程中使用 ROS2 logger，会导致 "Logger severity cannot be changed between calls" 错误
            print(f'[HTTP Server Thread ERROR] HTTP Server error: {e}')

    # ============= 消息接收和转发 =============

    def _http_message_callback(self, message_json: str):
        """
        HTTP消息回调 - 仅负责解析和转发

        Args:
            message_json: 原始JSON字符串
        """
        try:
            # 不使用 logger，因为这个回调可能在子线程中执行
            print(f'[HTTP Callback] Received HTTP message: {len(message_json)} bytes')

            # 解析JSON
            message = json.loads(message_json)
            task_id = message.get('task_id', '') or message.get('ID', '')
            skills_config = message.get('skills', [])

            print(f'[HTTP Callback] Task ID: {task_id}, Skills count: {len(skills_config)}')

            # 保存任务ID
            self.current_task_id = task_id

            # 转发给SkillManager处理
            success = self.skill_manager.process_task_message(
                task_id=task_id,
                skills_config=skills_config,
                executor_factory=self._create_executor_for_skill
            )

            if not success:
                print('[HTTP Callback ERROR] Failed to process task message')

        except json.JSONDecodeError as e:
            print(f'[HTTP Callback ERROR] JSON parse error: {e}')
        except Exception as e:
            print(f'[HTTP Callback ERROR] Error in HTTP callback: {e}')

    # ============= 技能执行映射 =============

    def _create_executor_for_skill(self, skill_name: str):
        """
        为指定技能创建执行器（工厂函数）- 映射到SkillActionClient

        对于需要 VLM 的技能（如 GraspSkill），会先调用 VLM 获取物体 bbox 和距离

        Args:
            skill_name: 技能名称

        Returns:
            执行函数
        """
        def executor(**params):
            # 特定技能需要 VLM 数据增强
            # Localize (skill_id=2) 需要 VLM
            if skill_name == "Localize":
                # 从参数中获取目标物体名称
                target_object = params.get("entity")

                if not target_object:
                    self.get_logger().error(f"Missing 'entity' parameter for {skill_name}")
                    return (SkillStatus.FAILURE, "Missing entity parameter")

                # 获取 VLM 配置（如果提供）
                vlm_config = params.get("vlm_config", {})
                max_wait = vlm_config.get("timeout", 2.0)

                # 按需调用 VLM 检测
                self.get_logger().info(f"Calling VLM to detect: {target_object}")
                vlm_status, vlm_result = self.vlm_client.detect_object(
                    target_object=target_object,
                    max_wait_image=max_wait
                )

                if vlm_status != SkillStatus.SUCCESS:
                    self.get_logger().error(f"VLM detection failed: {vlm_result}")
                    # 包含"detection"关键字，可以被extract_error_flag识别为"detection_failed"
                    return (SkillStatus.FAILURE, f"VLM detection failed: {vlm_result}")

                # 合并 VLM 数据到参数
                params["bbox"] = vlm_result["bbox"]
                params["distance_m"] = vlm_result["distance_m"]

                # 可选：添加置信度信息
                if vlm_result.get("product_confidence") is not None:
                    params["product_confidence"] = vlm_result["product_confidence"]
                if vlm_result.get("grasp_confidence") is not None:
                    params["grasp_confidence"] = vlm_result["grasp_confidence"]
                if vlm_result.get("selection_reason") is not None:
                    params["selection_reason"] = vlm_result["selection_reason"]

                self.get_logger().info(
                    f"VLM data injected: bbox={params['bbox']}, "
                    f"distance={params['distance_m']:.3f}m, "
                    f"conf={params.get('product_confidence') or 0.0:.2f}"
                )

                # 直接使用上层参数，不做映射
                # 上层已经按照规范发送正确的参数名
                self.get_logger().info(f"Sending params to skill server: {params}")

                # 调用下层技能服务器
                status, result = self.skill_action_client.execute_skill(skill_name, params)

                # 如果下层执行成功，将VLM获取的数据放到result中，供后续技能使用
                if status == SkillStatus.SUCCESS:
                    # 构建包含VLM数据的result字典
                    result_dict = {
                        "bbox": params["bbox"],
                        "distance_m": params["distance_m"]
                    }
                    # 添加可选的置信度信息
                    if params.get("product_confidence") is not None:
                        result_dict["product_confidence"] = params["product_confidence"]
                    if params.get("grasp_confidence") is not None:
                        result_dict["grasp_confidence"] = params["grasp_confidence"]
                    if params.get("selection_reason") is not None:
                        result_dict["selection_reason"] = params["selection_reason"]

                    self.get_logger().info(f"Localize result: {result_dict}")
                    return (status, result_dict)

                return (status, result)

            # 直接使用上层参数，不做映射
            # 上层已经按照规范发送正确的参数名
            self.get_logger().info(f"Sending params to skill server: {params}")

            # 调用下层技能服务器
            return self.skill_action_client.execute_skill(skill_name, params)

        return executor

    # ============= SkillManager回调处理 =============

    def _on_skill_completed(self, skill: Skill):
        """
        技能完成回调 - 发布ROS2消息

        Args:
            skill: 完成的技能
        """
        self.get_logger().info(f'Skill completed: {skill.skill_name}')

        # 从SkillManager获取标准消息格式
        status_data = self.skill_manager.build_skill_status_message(skill, 'completed')
        result_data = self.skill_manager.build_skill_result_message(skill)

        # 发布状态
        self._publish_status(status_data)

        # 发布结果
        self._publish_result(result_data)

    def _on_skill_failed(self, skill: Skill):
        """
        技能失败回调 - 发布ROS2消息

        Args:
            skill: 失败的技能
        """
        self.get_logger().warning(f'Skill failed: {skill.skill_name}')

        # 从SkillManager获取标准消息格式
        status_data = self.skill_manager.build_skill_status_message(skill, 'failed')
        result_data = self.skill_manager.build_skill_result_message(skill)

        # 发布状态
        self._publish_status(status_data)

        # 发布结果
        self._publish_result(result_data)

    def _on_task_failure(self, failure_info):
        """
        任务失败回调 - 发送HTTP失败消息到 brain

        Args:
            failure_info: 失败信息（可以是字符串或字典）
        """
        # 兼容旧格式（字符串）和新格式（字典）
        if isinstance(failure_info, str):
            # 旧格式：简单错误消息
            error_message = failure_info
            failed_skill = "unknown"
            skill_id = None
            skill_type_id = None
            error_type = None
            retry_history = []
            suggested_action = None  # 没有建议动作
        else:
            # 新格式：详细错误信息字典
            error_message = failure_info.get("error_message", "Unknown error")
            failed_skill = failure_info.get("failed_skill", "unknown")
            skill_id = failure_info.get("skill_id")
            skill_type_id = failure_info.get("skill_type_id")
            error_type = failure_info.get("error_type")
            retry_history = failure_info.get("retry_history", [])
            suggested_action = failure_info.get("suggested_action")  # 从策略获取
            severity = failure_info.get("severity", "minor")

        self.get_logger().error(f'Task failure: {error_message}')

        # 构建符合 brain SkillDAGFeedback Schema 的失败消息
        failure_data = {
            "task_id": self.current_task_id,
            "code": 0,  # 失败
            "severity": severity,
            "failed_skill": failed_skill,
            "vlm_summary": error_message,  # 使用错误消息作为总结
            "timestamp": time.time(),
            # 新增字段
            "error_type": error_type,
            "retry_history": retry_history,
            "suggested_action": suggested_action,
            "skill_id": skill_id,
            "skill_type_id": skill_type_id,
        }

        # 发送HTTP请求到 brain
        self._send_http_to_brain(failure_data)

    def _on_task_completed(self, message: str):
        """
        任务完成回调 - 发送HTTP成功消息到 brain

        Args:
            message: 完成消息
        """
        self.get_logger().info(f'✅ Task completed: {message}')

        # 构建符合 brain SkillDAGFeedback Schema 的成功消息
        success_data = {
            "task_id": self.current_task_id,
            "code": 1,  # 成功
            "severity": "none",
            "failed_skill": None,
            "vlm_summary": "All skills completed successfully",
            "timestamp": time.time(),
        }

        # 发送HTTP请求到 brain
        self._send_http_to_brain(success_data)

    def _send_http_to_brain(self, data: dict):
        """统一发送HTTP消息到 brain 的 /brain/feedback 端点

        Args:
            data: 要发送的数据字典（符合 SkillDAGFeedback Schema）
        """
        try:
            # 从环境变量或配置读取 brain 地址，默认为 localhost:8000
            brain_host = os.getenv('BRAIN_HOST', 'localhost')
            brain_port = os.getenv('BRAIN_PORT', '8000')
            url = f'http://{brain_host}:{brain_port}/brain/feedback'

            self.get_logger().info(f'Sending feedback to brain: {url}')

            response = requests.post(url, json=data, timeout=5.0)

            if response.status_code == 200:
                self.get_logger().info('Feedback sent to brain successfully')
            else:
                self.get_logger().error(
                    f'Brain feedback request failed: {response.status_code}'
                )

        except requests.exceptions.RequestException as e:
            self.get_logger().error(f'HTTP request to brain failed: {e}')
        except Exception as e:
            self.get_logger().error(f'Unexpected error sending feedback to brain: {e}')

    # ============= 消息发布辅助方法 =============

    def _publish_status(self, data: dict):
        """发布状态消息"""
        msg = String()
        msg.data = json.dumps(data)
        self.status_pub.publish(msg)

    def _publish_result(self, data: dict):
        """发布结果消息"""
        msg = String()
        msg.data = json.dumps(data)
        self.result_pub.publish(msg)

    # ============= 节点生命周期 =============

    def destroy_node(self):
        """销毁节点"""
        self.get_logger().info('Shutting down Skill Manager Node...')
        self.skill_action_client.destroy()
        super().destroy_node()


def main(args=None):
    rclpy.init(args=args)
    node = SkillManagerNode()
    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
