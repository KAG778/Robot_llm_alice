"""
Client for communicating with llama.cpp server for vision-language model inference.
"""
import base64
import json
import requests
import cv2
import numpy as np


class LlamaClient:
    """Client for llama.cpp server with vision support."""

    # Detection prompt for water bottle detection
    DETECTION_PROMPT = """你是一个"可移动双臂货物抓取机器人"的视觉模块（Vision Module）。

机器人描述：
- 机器人安装在可移动底盘上，具有左右两条机械臂。
- 末端执行器为可伸缩手指的夹爪，用于在商超场景中抓取货物。
- 你的职责是：在图像中找到指定商品，并给出用于抓取决策的2D标注与置信度信息。
- 这个图像的像素大小是已知的: width=640 height=480(非常重要，不要错误理解图像的像素大小).

任务：
给定一张RGB图像（单帧），只寻找并标注【矿泉水】。
- 这个图像的像素大小是已知的: width=640 height=480(非常重要，不要错误理解图像的像素大小).
- 不允许用相似物替代：如果不是【矿泉水】，一律视为非目标。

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
- Bounding Box 格式为：`[xmin, ymin, xmax, ymax]`，


未找到目标：
如果图中没有任何【矿泉水】，只输出以下纯文本（必须完全一致，不得有其他内容）：
没有要找的物体

结构化输出（严格遵守）：
- 找到目标：只输出一个 JSON 对象，不允许任何额外文本或 markdown。
- 未找到目标：只输出"没有要找的物体"。

JSON 输出格式：
{
  "found": true,
  "selection_reason": "一句话说明为什么该目标最适合抓取",
  "product_confidence": 0.0-1.0,
  "grasp_success_confidence": 0.0-1.0,
  "bbox_2d_xyxy": [xmin, ymin, xmax, ymax]
}

置信度说明与约束：
- product_confidence：
  表示"该目标确实是矿泉水"的识别置信度（0~1）。
- grasp_success_confidence：
  表示"在当前可见条件下，机器人成功抓取该瓶的可能性"的估计置信度（0~1），
  需综合目标可见性、遮挡情况、周围空间与抓取可达性进行判断。
- 若 product_confidence 无法达到可靠水平，应直接输出"没有要找的物体"。
- bbox_2d_points 必须形成合法矩形（xmin < xmax，ymin < ymax）。"""

    def __init__(self, server_url='http://localhost:8080', timeout=5.0):
        """
        Initialize llama.cpp client.

        Args:
            server_url: URL of llama.cpp server
            timeout: Request timeout in seconds
        """
        self.server_url = server_url
        self.timeout = timeout
        self.endpoint = f"{server_url}/v1/chat/completions"

    def detect_object(self, rgb_image):
        """
        Send RGB image to llama.cpp server for object detection.

        Args:
            rgb_image: numpy array (BGR format from OpenCV)

        Returns:
            dict: Detection result with keys:
                - found: bool
                - bbox: [xmin, ymin, xmax, ymax] or None
                - product_confidence: float or None
                - grasp_confidence: float or None
                - selection_reason: str or None
            None if request fails
        """
        try:
            # Encode image to base64 JPEG
            image_base64 = self._encode_image(rgb_image)

            # Prepare request payload
            payload = {
                "model": "qwen",
                "messages": [{
                    "role": "user",
                    "content": [
                        {"type": "text", "text": self.DETECTION_PROMPT},
                        {
                            "type": "image_url",
                            "image_url": {
                                "url": f"data:image/jpeg;base64,{image_base64}"
                            }
                        }
                    ]
                }],
                "temperature": 0.1,
                "max_tokens": 512
            }

            # Send request
            response = requests.post(
                self.endpoint,
                json=payload,
                timeout=self.timeout
            )
            response.raise_for_status()

            # Parse response
            return self._parse_response(response.json())

        except requests.exceptions.Timeout:
            print(f"[LlamaClient] Request timeout after {self.timeout}s")
            return None
        except requests.exceptions.ConnectionError:
            print(f"[LlamaClient] Connection error: server at {self.server_url} unavailable")
            return None
        except requests.exceptions.RequestException as e:
            print(f"[LlamaClient] Request error: {e}")
            return None
        except Exception as e:
            print(f"[LlamaClient] Unexpected error: {e}")
            return None

    def _encode_image(self, rgb_image, quality=85):
        """
        Encode image to base64 JPEG.

        Args:
            rgb_image: numpy array (BGR format)
            quality: JPEG quality (0-100)

        Returns:
            str: base64 encoded image
        """
        # Encode to JPEG
        encode_param = [int(cv2.IMWRITE_JPEG_QUALITY), quality]
        _, buffer = cv2.imencode('.jpg', rgb_image, encode_param)

        # Convert to base64
        image_base64 = base64.b64encode(buffer).decode('utf-8')
        return image_base64

    def _parse_response(self, response_json):
        """
        Parse llama.cpp response and extract detection result.

        Args:
            response_json: JSON response from server

        Returns:
            dict: Detection result or None
        """
        try:
            # Extract content from response
            content = response_json['choices'][0]['message']['content']

            # Check for "no object found" response
            if "没有要找的物体" in content:
                return {
                    'found': False,
                    'bbox': None,
                    'product_confidence': None,
                    'grasp_confidence': None,
                    'selection_reason': None
                }

            # Try to extract JSON from content
            detection_json = self._extract_json(content)
            if detection_json is None:
                print(f"[LlamaClient] Failed to parse JSON from response: {content}")
                return None

            # Validate and extract fields
            if not detection_json.get('found', False):
                return {
                    'found': False,
                    'bbox': None,
                    'product_confidence': None,
                    'grasp_confidence': None,
                    'selection_reason': None
                }

            bbox = detection_json.get('bbox_2d_xyxy')
            if bbox is None or len(bbox) != 4:
                print(f"[LlamaClient] Invalid bbox: {bbox}")
                return None

            # Validate bbox coordinates
            xmin, ymin, xmax, ymax = bbox
            if xmin >= xmax or ymin >= ymax:
                print(f"[LlamaClient] Invalid bbox coordinates: {bbox}")
                return None

            return {
                'found': True,
                'bbox': bbox,
                'product_confidence': detection_json.get('product_confidence'),
                'grasp_confidence': detection_json.get('grasp_success_confidence'),
                'selection_reason': detection_json.get('selection_reason')
            }

        except (KeyError, IndexError, ValueError) as e:
            print(f"[LlamaClient] Error parsing response: {e}")
            return None

    def _extract_json(self, text):
        """
        Extract JSON object from text that may contain markdown or extra text.

        Args:
            text: Response text

        Returns:
            dict: Parsed JSON or None
        """
        # Try direct JSON parse first
        try:
            return json.loads(text)
        except json.JSONDecodeError:
            pass

        # Try to find JSON in text (between { and })
        import re
        json_match = re.search(r'\{[^{}]*\}', text)
        if json_match:
            try:
                return json.loads(json_match.group(0))
            except json.JSONDecodeError:
                pass

        return None
