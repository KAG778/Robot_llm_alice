"""VLM Client - 按需调用 Qwen VLM 进行物体检测"""

from __future__ import annotations

import base64
import json
import time
from typing import Any, Optional, Tuple

import cv2
import numpy as np
import requests
from rclpy.node import Node
from sensor_msgs.msg import Image
from cv_bridge import CvBridge

from ..skill_manager import SkillStatus


class VLMClient:
    """VLM 客户端 - 按需调用 Qwen 进行物体检测和 3D 定位"""

    # 检测 Prompt 模板
    DETECTION_PROMPT_TEMPLATE = """你是一个"可移动双臂货物抓取机器人"的视觉模块（Vision Module）。

机器人描述：
- 机器人安装在可移动底盘上，具有左右两条机械臂。
- 末端执行器为可伸缩手指的夹爪，用于在商超场景中抓取货物。
- 你的职责是：在图像中找到指定商品，并给出用于抓取决策的2D标注与置信度信息。
- 这个图像的像素大小是已知的: width=640 height=480(非常重要，不要错误理解图像的像素大小).

任务：
给定一张RGB图像（单帧），只寻找并标注【{target_object}】。
- 这个图像的像素大小是已知的: width=640 height=480(非常重要，不要错误理解图像的像素大小).
- 不允许用相似物替代：如果不是【{target_object}】，一律视为非目标。

目标选择（若存在多个目标）：
只能选择 1 个"最适合抓取"的目标，优先级从高到低：
1) 完整可见、遮挡少、轮廓清晰
2) 周围空间更空旷，机械臂/夹爪更容易接近
3) 位于画面边缘但仍清晰可见的次之
4) 被严重遮挡或与其他商品紧密堆叠的最次
输出中用一句话说明选择原因。

2D Bounding Box：
- Bounding Box 需要将物体完全包括，不能缺少、截断
- 坐标系约定：
  * 原点在图像左上角
  * x 向右，y 向下
- Bounding Box 格式为：`[xmin, ymin, xmax, ymax]`

未找到目标：
如果图中没有任何【{target_object}】，只输出以下纯文本（必须完全一致，不得有其他内容）：
没有要找的物体

结构化输出（严格遵守）：
- 找到目标：只输出一个 JSON 对象，不允许任何额外文本或 markdown。
- 未找到目标：只输出"没有要找的物体"。

JSON 输出格式：
{{
  "found": true,
  "selection_reason": "一句话说明为什么该目标最适合抓取",
  "product_confidence": 0.0-1.0,
  "grasp_success_confidence": 0.0-1.0,
  "bbox_2d_xyxy": [xmin, ymin, xmax, ymax]
}}

置信度说明与约束：
- product_confidence：
  表示"该目标确实是{target_object}"的识别置信度（0~1）。
- grasp_success_confidence：
  表示"在当前可见条件下，机器人成功抓取该物体的可能性"的估计置信度（0~1），
  需综合目标可见性、遮挡情况、周围空间与抓取可达性进行判断。
- 若 product_confidence 无法达到可靠水平，应直接输出"没有要找的物体"。
- bbox_2d_xyxy 必须形成合法矩形（xmin < xmax，ymin < ymax）。"""

    def __init__(
        self,
        node: Node,
        qwen_endpoint: str = 'http://127.0.0.1:8080/v1/chat/completions',
        rgb_topic: str = '/camera/camera/color/image_raw',
        depth_topic: str = '/camera/camera/aligned_depth_to_color/image_raw',
        timeout: float = 10.0
    ):
        """
        初始化 VLM 客户端

        Args:
            node: ROS2 节点实例
            qwen_endpoint: Qwen VLM HTTP 端点
            rgb_topic: RGB 图像话题
            depth_topic: 深度图像话题
            timeout: HTTP 请求超时时间（秒）
        """
        self.node = node
        self.logger = node.get_logger()
        self.qwen_endpoint = qwen_endpoint
        self.timeout = timeout

        # CV Bridge
        self.bridge = CvBridge()

        # 缓存最新图像
        self._latest_rgb: Optional[np.ndarray] = None
        self._latest_depth: Optional[np.ndarray] = None
        self._latest_rgb_time: float = 0.0

        # 订阅相机话题
        self.rgb_sub = node.create_subscription(
            Image,
            rgb_topic,
            self._on_rgb_image,
            10
        )
        self.depth_sub = node.create_subscription(
            Image,
            depth_topic,
            self._on_depth_image,
            10
        )

        self.logger.info(f'VLM Client initialized: endpoint={qwen_endpoint}')
        self.logger.info(f'  RGB topic: {rgb_topic}')
        self.logger.info(f'  Depth topic: {depth_topic}')

    def _on_rgb_image(self, msg: Image) -> None:
        """RGB 图像回调"""
        try:
            self._latest_rgb = self.bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
            self._latest_rgb_time = time.time()
        except Exception as e:
            self.logger.error(f'Failed to convert RGB image: {e}')

    def _on_depth_image(self, msg: Image) -> None:
        """深度图像回调"""
        try:
            self._latest_depth = self.bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
        except Exception as e:
            self.logger.error(f'Failed to convert depth image: {e}')

    def detect_object(
        self,
        target_object: str,
        max_wait_image: float = 2.0
    ) -> Tuple[SkillStatus, Any]:
        """
        检测物体并计算 3D 位置

        Args:
            target_object: 目标物体名称，如 "芬达"、"矿泉水"
            max_wait_image: 等待图像的最大时间（秒）

        Returns:
            (状态, 结果数据)
            成功时返回字典: {
                'bbox': [xmin, ymin, xmax, ymax],
                'distance_m': float,
                'product_confidence': float,
                'grasp_confidence': float,
                'selection_reason': str
            }
        """
        self.logger.info(f'Detecting object: {target_object}')

        # 等待图像可用
        start_wait = time.time()
        while self._latest_rgb is None or self._latest_depth is None:
            time.sleep(0.05)
            if time.time() - start_wait > max_wait_image:
                self.logger.error('No camera images available')
                return (SkillStatus.ERROR, 'No camera images available')

        # 检查图像是否过旧
        if time.time() - self._latest_rgb_time > 3.0:
            self.logger.warning(f'RGB image is {time.time() - self._latest_rgb_time:.1f}s old')

        # 复制图像（避免并发修改）
        rgb_image = self._latest_rgb.copy()
        depth_image = self._latest_depth.copy()

        # 调用 Qwen VLM
        self.logger.info(f'Calling Qwen VLM for: {target_object}')
        t0 = time.time()
        detection_result = self._call_qwen(rgb_image, target_object)
        t1 = time.time()

        if detection_result is None:
            self.logger.error('Qwen VLM request failed')
            return (SkillStatus.ERROR, 'Qwen VLM request failed')

        self.logger.info(f'Qwen VLM response time: {(t1 - t0) * 1000:.1f}ms')

        # 检查是否找到目标
        if not detection_result.get('found'):
            reason = detection_result.get('message', 'Object not found')
            self.logger.warning(f'Object not found: {target_object} - {reason}')
            return (SkillStatus.FAILURE, f'Object "{target_object}" not found')

        # 提取 bbox
        bbox = detection_result.get('bbox')
        if not bbox or len(bbox) != 4:
            self.logger.error(f'Invalid bbox: {bbox}')
            return (SkillStatus.ERROR, 'Invalid bbox from VLM')

        # 计算距离
        distance_m = self._calculate_distance(bbox, depth_image)
        if distance_m is None:
            self.logger.error('Failed to calculate distance from depth')
            return (SkillStatus.ERROR, 'Failed to calculate distance')

        # 返回结果
        result = {
            'bbox': bbox,
            'distance_m': distance_m,
            'product_confidence': detection_result.get('product_confidence'),
            'grasp_confidence': detection_result.get('grasp_confidence'),
            'selection_reason': detection_result.get('selection_reason')
        }

        self.logger.info(
            f'Detection successful: {target_object}, '
            f'bbox={bbox}, distance={distance_m:.3f}m, '
            f'conf={result["product_confidence"]:.2f}'
        )

        return (SkillStatus.SUCCESS, result)

    def _call_qwen(self, rgb_image: np.ndarray, target_object: str) -> Optional[dict]:
        """
        调用 Qwen VLM 进行检测

        Args:
            rgb_image: RGB 图像 (BGR format from OpenCV)
            target_object: 目标物体名称

        Returns:
            检测结果字典或 None
        """
        try:
            # 编码图像为 base64 JPEG
            ok, buffer = cv2.imencode('.jpg', rgb_image)
            if not ok:
                self.logger.error('Failed to encode image to JPEG')
                return None

            image_b64 = base64.b64encode(buffer).decode('utf-8')

            # 构造 Prompt
            prompt = self.DETECTION_PROMPT_TEMPLATE.format(target_object=target_object)

            # 构造请求
            payload = {
                'model': 'qwen',
                'messages': [{
                    'role': 'user',
                    'content': [
                        {'type': 'text', 'text': prompt},
                        {
                            'type': 'image_url',
                            'image_url': {
                                'url': f'data:image/jpeg;base64,{image_b64}'
                            }
                        }
                    ]
                }],
                'temperature': 0.1,
                'max_tokens': 512
            }

            # 发送 HTTP 请求
            response = requests.post(
                self.qwen_endpoint,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()

            # 解析响应
            return self._parse_qwen_response(response.json())

        except requests.exceptions.Timeout:
            self.logger.error(f'Qwen request timeout after {self.timeout}s')
            return None
        except requests.exceptions.ConnectionError:
            self.logger.error(f'Connection error: Qwen server at {self.qwen_endpoint} unavailable')
            return None
        except requests.exceptions.RequestException as e:
            self.logger.error(f'Qwen request error: {e}')
            return None
        except Exception as e:
            self.logger.error(f'Unexpected error calling Qwen: {e}')
            return None

    def _parse_qwen_response(self, response_json: dict) -> Optional[dict]:
        """
        解析 Qwen VLM 响应

        Args:
            response_json: Qwen HTTP 响应 JSON

        Returns:
            解析后的检测结果
        """
        try:
            # 提取内容
            content = response_json['choices'][0]['message']['content']

            # 检查 "没有要找的物体"
            if '没有要找的物体' in content:
                return {
                    'found': False,
                    'message': 'Object not found'
                }

            # 尝试解析 JSON
            detection_data = self._extract_json(content)
            if detection_data is None:
                self.logger.error(f'Failed to parse JSON from Qwen response: {content}')
                return {'found': False, 'message': 'Failed to parse response'}

            # 验证字段
            if not detection_data.get('found', False):
                return {'found': False, 'message': 'Qwen reported not found'}

            bbox = detection_data.get('bbox_2d_xyxy')
            if not bbox or len(bbox) != 4:
                self.logger.error(f'Invalid bbox in response: {bbox}')
                return None

            # 验证 bbox 坐标
            xmin, ymin, xmax, ymax = bbox
            if xmin >= xmax or ymin >= ymax:
                self.logger.error(f'Invalid bbox coordinates: {bbox}')
                return None

            return {
                'found': True,
                'bbox': bbox,
                'product_confidence': detection_data.get('product_confidence'),
                'grasp_confidence': detection_data.get('grasp_success_confidence'),
                'selection_reason': detection_data.get('selection_reason')
            }

        except (KeyError, IndexError, ValueError) as e:
            self.logger.error(f'Error parsing Qwen response: {e}')
            return None

    @staticmethod
    def _extract_json(text: str) -> Optional[dict]:
        """
        从文本中提取 JSON 对象

        Args:
            text: 响应文本

        Returns:
            解析后的 JSON 字典或 None
        """
        # 直接解析
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # 查找 JSON（在 { 和 } 之间）
        import re
        json_match = re.search(r'\{[^{}]*\}', text)
        if json_match:
            try:
                return json.loads(json_match.group(0))
            except json.JSONDecodeError:
                pass

        return None

    def _calculate_distance(self, bbox: list, depth_image: np.ndarray) -> Optional[float]:
        """
        从深度图计算目标距离

        Args:
            bbox: [xmin, ymin, xmax, ymax]
            depth_image: 深度图像 (uint16, mm)

        Returns:
            距离（米）或 None
        """
        try:
            xmin, ymin, xmax, ymax = bbox
            depth_h, depth_w = depth_image.shape[:2]

            # 裁剪到图像范围内
            xmin_i = int(max(0, min(depth_w - 1, xmin)))
            ymin_i = int(max(0, min(depth_h - 1, ymin)))
            xmax_i = int(max(0, min(depth_w, xmax)))
            ymax_i = int(max(0, min(depth_h, ymax)))

            if xmax_i <= xmin_i or ymax_i <= ymin_i:
                return None

            # 提取 ROI
            roi = depth_image[ymin_i:ymax_i, xmin_i:xmax_i]

            # 过滤无效深度值
            roi = roi[roi > 0]
            if roi.size == 0:
                return None

            # 深度单位转换 (uint16 mm -> meters)
            depth_scale = 0.001
            roi_m = roi.astype(np.float32) * depth_scale

            # 过滤异常值
            min_depth_m = 0.05
            max_depth_m = 5.0
            roi_m = roi_m[(roi_m >= min_depth_m) & (roi_m <= max_depth_m)]

            if roi_m.size == 0:
                return None

            # 使用中位数
            distance_m = float(np.median(roi_m))
            return distance_m

        except Exception as e:
            self.logger.error(f'Error calculating distance: {e}')
            return None
