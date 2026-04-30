from __future__ import annotations

import base64
import json
import math
import os
import re
import time
from typing import Any, Optional

import cv2
import numpy as np
import requests
import rclpy
from cv_bridge import CvBridge
from rclpy.node import Node
from sensor_msgs.msg import CameraInfo
from sensor_msgs.msg import Image
from std_msgs.msg import String


class ImageQwenBbx3D(Node):
    """Subscribe color+aligned depth, call Qwen for bbox2d, compute distance from depth ROI, publish JSON+annotated image."""

    def __init__(self) -> None:
        super().__init__('image_qwen_bbx3d')

        self.declare_parameter('image_topic', '/camera/camera/color/image_raw')
        self.declare_parameter('depth_topic', '/camera/camera/aligned_depth_to_color/image_raw')
        # If depth is aligned to color, using the color intrinsics is correct.
        self.declare_parameter('camera_info_topic', '/camera/camera/color/camera_info')
        self.declare_parameter('annotated_topic', '/camera/object_pose_image')
        self.declare_parameter('output_topic', '/object_pose/day2')

        self.declare_parameter('qwen_endpoint', 'http://127.0.0.1:8080/v1/chat/completions')
        self.declare_parameter('qwen_model', 'Qwen3VL-4B-Instruct-F16.gguf')
        self.declare_parameter(
            'system_prompt',
            """
你是一个“可移动双臂货物抓取机器人”的视觉模块（Vision Module）。

机器人描述：
- 机器人安装在可移动底盘上，具有左右两条机械臂。
- 末端执行器为可伸缩手指的夹爪，用于在商超场景中抓取货物。
- 你的职责是：在图像中找到指定商品，并给出用于抓取决策的2D标注与置信度信息。

任务：
给定一张RGB图像（单帧），只寻找并标注【芬达】。
- 不允许用相似物替代：如果不是【芬达】，一律视为非目标。

目标选择（若存在多个目标）：
只能选择 1 个“最适合抓取”的目标，优先级从高到低：
1) 完整可见、遮挡少、轮廓清晰
2) 周围空间更空旷，机械臂/夹爪更容易接近
3) 位于画面边缘但仍清晰可见的次之
4) 被严重遮挡或与其他商品紧密堆叠的最次

2D Bounding Box：
- Bounding Box 需要将物体完全包括，不能缺少、截断
- 坐标系约定：
  * 原点在图像左上角
  * x 向右，y 向下
- Bounding Box 格式为：`[xmin, ymin, xmax, ymax]`

未找到目标：
如果图中没有任何【芬达】，只输出以下纯文本（必须完全一致，不得有其他内容）：
没有要找的物体

结构化输出（严格遵守）：
- 找到目标：只输出一个 JSON 对象，不允许任何额外文本或 markdown。
- 未找到目标：只输出“没有要找的物体”。

JSON 输出格式：
{
  "found": true,
 
  "bbox_2d_xyxy": [xmin, ymin, xmax, ymax]
}
""",
        )
        self.declare_parameter('request_timeout', 30.0)
        self.declare_parameter('max_tokens', 256)
        self.declare_parameter('temperature', 0.2)
        self.declare_parameter('top_p', 0.9)
        self.declare_parameter('query_period', 1.0)
        self.declare_parameter('retry_on_parse_failure', True)

        # Qwen bbox output may still be normalized to [0..1000].
        self.declare_parameter('bbox_coord_mode', 'auto')  # auto|norm1000|pixel

        # Distance from depth
        self.declare_parameter('depth_scale', 0.001)  # uint16(mm) -> meters
        self.declare_parameter('roi_method', 'median')  # median|center
        self.declare_parameter('min_depth_m', 0.05)
        self.declare_parameter('max_depth_m', 5.0)
        self.declare_parameter('annotate_distance', True)
        self.declare_parameter('annotate_xyz', True)

        self._image_topic = str(self.get_parameter('image_topic').value)
        self._depth_topic = str(self.get_parameter('depth_topic').value)
        self._camera_info_topic = str(self.get_parameter('camera_info_topic').value)
        self._annotated_topic = str(self.get_parameter('annotated_topic').value)
        self._output_topic = str(self.get_parameter('output_topic').value)

        self._endpoint = str(self.get_parameter('qwen_endpoint').value)
        self._model_name = str(self.get_parameter('qwen_model').value)
        self._system_prompt = str(self.get_parameter('system_prompt').value)
        self._timeout = float(self.get_parameter('request_timeout').value)
        self._max_tokens = int(self.get_parameter('max_tokens').value)
        self._temperature = float(self.get_parameter('temperature').value)
        self._top_p = float(self.get_parameter('top_p').value)
        self._query_period = float(self.get_parameter('query_period').value)
        self._retry_on_parse_failure = bool(self.get_parameter('retry_on_parse_failure').value)

        self._bridge = CvBridge()
        self._latest_color: Optional[np.ndarray] = None
        self._latest_color_stamp: str = ''
        self._latest_depth_u16: Optional[np.ndarray] = None
        self._latest_camera_info: Optional[CameraInfo] = None

        self.create_subscription(Image, self._image_topic, self._on_color, 10)
        self.create_subscription(Image, self._depth_topic, self._on_depth, 10)
        self.create_subscription(CameraInfo, self._camera_info_topic, self._on_camera_info, 10)

        self._annotated_pub = self.create_publisher(Image, self._annotated_topic, 10)
        self._output_pub = self.create_publisher(String, self._output_topic, 10)

        self._last_query_time = 0.0
        self.create_timer(max(0.1, self._query_period), self._tick)

        self.get_logger().info(
            f'Subscribing color="{self._image_topic}" depth="{self._depth_topic}" camera_info="{self._camera_info_topic}", '
            f'publishing annotated="{self._annotated_topic}" json="{self._output_topic}".',
        )

    def _on_color(self, msg: Image) -> None:
        try:
            frame = self._bridge.imgmsg_to_cv2(msg, desired_encoding='bgr8')
        except Exception as exc:
            self.get_logger().warning(f'Failed to convert color image: {exc}')
            return
        self._latest_color = frame
        self._latest_color_stamp = f'{msg.header.stamp.sec}.{msg.header.stamp.nanosec:09d}'

    def _on_depth(self, msg: Image) -> None:
        try:
            depth = self._bridge.imgmsg_to_cv2(msg, desired_encoding='passthrough')
        except Exception as exc:
            self.get_logger().warning(f'Failed to convert depth image: {exc}')
            return
        if not isinstance(depth, np.ndarray) or depth.dtype != np.uint16:
            self.get_logger().warning(f'Unsupported depth dtype={getattr(depth, "dtype", None)}, expected uint16.')
            return
        self._latest_depth_u16 = depth.copy()

    def _on_camera_info(self, msg: CameraInfo) -> None:
        self._latest_camera_info = msg

    def _tick(self) -> None:
        if self._latest_color is None:
            return
        if time.time() - self._last_query_time < self._query_period:
            return
        self._last_query_time = time.time()

        t0 = time.perf_counter()
        frame = self._latest_color.copy()
        stamp = self._latest_color_stamp
        width = frame.shape[1]
        height = frame.shape[0]
        depth_u16 = self._latest_depth_u16.copy() if self._latest_depth_u16 is not None else None
        camera_info = self._latest_camera_info

        t_qwen0 = time.perf_counter()
        qwen_text = self._call_qwen(frame, stamp)
        t_qwen1 = time.perf_counter()
        if not qwen_text:
            return

        t_parse0 = time.perf_counter()
        parsed = self._parse_response(qwen_text, width, height)
        used_retry = False
        if (not parsed.get('found')) and self._retry_on_parse_failure and parsed.get('message') == 'Failed to parse bbox from Qwen response.':
            retry_instruction = (
                '只输出 bbox_2d_xyxy 数组，格式严格为：[xmin,ymin,xmax,ymax]，'
                '四个整数。不要输出任何其他文字/JSON/markdown。'
            )
            retry_text = self._call_qwen(frame, stamp, extra_instruction=retry_instruction)
            if retry_text:
                bbox = self._try_parse_bbox_array(retry_text)
                if bbox:
                    used_retry = True
                    parsed = {
                        'found': True,
                        'bbox_2d_xyxy': self._bbox_to_pixels(bbox, width, height),
                        'qwen_retry_raw': retry_text,
                    }
        t_parse1 = time.perf_counter()
        parsed.setdefault('qwen_raw', qwen_text)

        bbox = parsed.get('bbox_2d_xyxy')
        if isinstance(bbox, list) and len(bbox) >= 4:
            bbox_ms = (t_parse1 - t_qwen0) * 1000.0
            self.get_logger().info(
                f'Frame {stamp}: qwen_bbox2d_time={bbox_ms:.1f}ms'
                + (' (retry)' if used_retry else ''),
            )

        t_depth0 = time.perf_counter()
        if parsed.get('found') and depth_u16 is not None:
            self._attach_distance_and_xyz(parsed, depth_u16, camera_info)
        t_depth1 = time.perf_counter()

        t_pub0 = time.perf_counter()
        annotated = self._draw(frame, parsed)
        self._publish_annotated(annotated)
        self._publish_json(parsed)
        t_pub1 = time.perf_counter()

        if parsed.get('found') and isinstance(parsed.get('distance_m'), (int, float)):
            total_ms = (t_pub1 - t0) * 1000.0
            qwen_ms = (t_qwen1 - t_qwen0) * 1000.0
            parse_ms = (t_parse1 - t_parse0) * 1000.0
            depth_ms = (t_depth1 - t_depth0) * 1000.0
            pub_ms = (t_pub1 - t_pub0) * 1000.0
            self.get_logger().info(
                f'Frame {stamp}: distance={float(parsed["distance_m"]):.3f}m, '
                f'total={total_ms:.1f}ms (qwen={qwen_ms:.1f}ms parse={parse_ms:.1f}ms depth={depth_ms:.1f}ms pub={pub_ms:.1f}ms)',
            )

    def _call_qwen(
        self,
        frame: np.ndarray,
        stamp: str,
        *,
        extra_instruction: Optional[str] = None,
    ) -> Optional[str]:
        if not self._endpoint:
            self.get_logger().error('qwen_endpoint is empty.')
            return None
        ok, buffer = cv2.imencode('.jpg', frame)
        if not ok:
            self.get_logger().warning('Failed to encode frame to JPEG.')
            return None
        image_b64 = base64.b64encode(buffer).decode('utf-8')

        messages: list[dict[str, Any]] = [
            {'role': 'system', 'content': [{'type': 'text', 'text': self._system_prompt}]},
            {
                'role': 'user',
                'content': [
                    {'type': 'text', 'text': f'图像时间戳: {stamp}'},
                    {'type': 'image_url', 'image_url': {'url': f'data:image/jpeg;base64,{image_b64}'}},
                    *([{'type': 'text', 'text': extra_instruction}] if extra_instruction else []),
                ],
            },
        ]
        payload = {
            'model': self._model_name,
            'messages': messages,
            'max_tokens': int(self._max_tokens),
            'temperature': float(self._temperature),
            'top_p': float(self._top_p),
        }

        try:
            resp = requests.post(self._endpoint, json=payload, timeout=self._timeout)
            resp.raise_for_status()
            data = resp.json()
        except (requests.RequestException, json.JSONDecodeError) as exc:
            self.get_logger().error(f'Qwen request failed: {exc}')
            return None

        choices = data.get('choices')
        if isinstance(choices, list) and choices:
            message = choices[0].get('message', {})
            content = message.get('content')
            if isinstance(content, str):
                return content
            if isinstance(content, list):
                texts = [block.get('text', '') for block in content if isinstance(block, dict)]
                return ''.join(texts)
        return None

    def _parse_response(self, response: str, width: int, height: int) -> dict[str, Any]:
        text = (response or '').strip()
        if text == '没有要找的物体':
            return {'found': False, 'message': text}

        data = self._try_parse_json(text)
        if isinstance(data, dict):
            found_flag = data.get('found')
            if isinstance(found_flag, bool) and not found_flag:
                # Respect explicit "not found" from the model: do not attempt bbox parsing/retry.
                data['found'] = False
                return data

        if isinstance(data, dict):
            bbox_values = data.get('bbox_2d_xyxy') or data.get('bbox_2d')
            if isinstance(bbox_values, list) and len(bbox_values) >= 4:
                try:
                    xmin = float(bbox_values[0])
                    ymin = float(bbox_values[1])
                    xmax = float(bbox_values[2])
                    ymax = float(bbox_values[3])
                except (TypeError, ValueError):
                    pass
                else:
                    if xmin < xmax and ymin < ymax:
                        data['found'] = bool(data.get('found', True))
                        data['bbox_2d_xyxy'] = self._bbox_to_pixels([xmin, ymin, xmax, ymax], width, height)
                        return data

        bbox = self._try_parse_bbox_array(text)
        if bbox:
            return {'found': True, 'bbox_2d_xyxy': self._bbox_to_pixels(bbox, width, height)}

        return {'found': False, 'message': 'Failed to parse bbox from Qwen response.'}

    @staticmethod
    def _try_parse_json(text: str) -> Optional[dict[str, Any]]:
        try:
            parsed = json.loads(text)
            return parsed if isinstance(parsed, dict) else None
        except Exception:
            pass
        start = text.find('{')
        end = text.rfind('}')
        if start >= 0 and end > start:
            try:
                parsed = json.loads(text[start : end + 1])
                return parsed if isinstance(parsed, dict) else None
            except Exception:
                return None
        return None

    @staticmethod
    def _try_parse_bbox_array(text: str) -> Optional[list[float]]:
        s = (text or '').strip()
        m = re.search(r'\[\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\]', s)
        if not m:
            m = re.search(r'"bbox_2d_xyxy"\s*:\s*\[\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*,\s*(-?\d+)\s*\]', s)
        if not m:
            return None
        xmin, ymin, xmax, ymax = (float(m.group(1)), float(m.group(2)), float(m.group(3)), float(m.group(4)))
        if xmin >= xmax or ymin >= ymax:
            return None
        return [xmin, ymin, xmax, ymax]

    def _bbox_to_pixels(self, bbox: list[float], width: int, height: int) -> list[float]:
        mode = str(self.get_parameter('bbox_coord_mode').value).strip().lower()
        if mode not in {'auto', 'norm1000', 'pixel'}:
            mode = 'auto'
        xmin, ymin, xmax, ymax = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        coords = [xmin, ymin, xmax, ymax]
        max_coord = max(coords)
        min_coord = min(coords)
        use_norm1000 = False
        if mode == 'norm1000':
            use_norm1000 = True
        elif mode == 'pixel':
            use_norm1000 = False
        else:
            use_norm1000 = (0.0 <= min_coord) and (max_coord <= 1000.0)

        if use_norm1000 and width > 0 and height > 0:
            return [
                xmin / 1000.0 * float(width),
                ymin / 1000.0 * float(height),
                xmax / 1000.0 * float(width),
                ymax / 1000.0 * float(height),
            ]
        return [xmin, ymin, xmax, ymax]

    @staticmethod
    def _get_intrinsics(camera_info: CameraInfo, *, target_width: int, target_height: int) -> Optional[tuple[float, float, float, float]]:
        if camera_info is None:
            return None
        if len(camera_info.k) >= 9:
            fx, fy, cx, cy = float(camera_info.k[0]), float(camera_info.k[4]), float(camera_info.k[2]), float(camera_info.k[5])
        elif len(camera_info.p) >= 12:
            fx, fy, cx, cy = float(camera_info.p[0]), float(camera_info.p[5]), float(camera_info.p[2]), float(camera_info.p[6])
        else:
            return None

        w0 = int(getattr(camera_info, 'width', 0) or 0)
        h0 = int(getattr(camera_info, 'height', 0) or 0)
        if w0 > 0 and h0 > 0 and target_width > 0 and target_height > 0 and (w0 != target_width or h0 != target_height):
            sx = float(target_width) / float(w0)
            sy = float(target_height) / float(h0)
            fx *= sx
            cx *= sx
            fy *= sy
            cy *= sy
        return fx, fy, cx, cy

    def _attach_distance_and_xyz(self, data: dict[str, Any], depth_u16: np.ndarray, camera_info: Optional[CameraInfo]) -> None:
        bbox = data.get('bbox_2d_xyxy')
        if not (isinstance(bbox, list) and len(bbox) >= 4):
            return

        depth_h, depth_w = depth_u16.shape[:2]
        if depth_w <= 0 or depth_h <= 0:
            return

        xmin, ymin, xmax, ymax = (float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3]))
        xmin_i = int(max(0, min(depth_w - 1, math.floor(xmin))))
        ymin_i = int(max(0, min(depth_h - 1, math.floor(ymin))))
        xmax_i = int(max(0, min(depth_w, math.ceil(xmax))))
        ymax_i = int(max(0, min(depth_h, math.ceil(ymax))))
        if xmax_i <= xmin_i or ymax_i <= ymin_i:
            return

        u = int((xmin_i + xmax_i) / 2)
        v = int((ymin_i + ymax_i) / 2)

        depth_scale = float(self.get_parameter('depth_scale').value)
        if depth_scale <= 0:
            depth_scale = 0.001
        min_depth_m = float(self.get_parameter('min_depth_m').value)
        max_depth_m = float(self.get_parameter('max_depth_m').value)
        method = str(self.get_parameter('roi_method').value).strip().lower()

        z_m: Optional[float] = None
        if method == 'center':
            raw = int(depth_u16[v, u])
            if raw > 0:
                z = raw * depth_scale
                if min_depth_m <= z <= max_depth_m:
                    z_m = float(z)
        else:
            roi = depth_u16[ymin_i:ymax_i, xmin_i:xmax_i].reshape(-1)
            roi = roi[roi > 0]
            if roi.size > 0:
                z_all = roi.astype(np.float32) * float(depth_scale)
                z_all = z_all[(z_all >= min_depth_m) & (z_all <= max_depth_m)]
                if z_all.size > 0:
                    z_m = float(np.median(z_all))

        if z_m is None:
            return
        data['distance_m'] = float(z_m)

        intr = self._get_intrinsics(camera_info, target_width=depth_w, target_height=depth_h) if camera_info is not None else None
        if intr is None:
            return
        fx, fy, cx, cy = intr
        if fx <= 0 or fy <= 0:
            return

        x_m = (float(u) - float(cx)) / float(fx) * float(z_m)
        y_m = (float(v) - float(cy)) / float(fy) * float(z_m)
        data['xyz_m'] = [float(x_m), float(y_m), float(z_m)]
        if camera_info is not None and getattr(camera_info.header, 'frame_id', ''):
            data.setdefault('camera_frame', str(camera_info.header.frame_id))

    def _draw(self, frame: np.ndarray, data: dict[str, Any]) -> np.ndarray:
        annotated = frame.copy()
        h, w = annotated.shape[:2]
        bbox = data.get('bbox_2d_xyxy')
        if isinstance(bbox, list) and len(bbox) >= 4:
            xmin = int(np.clip(float(bbox[0]), 0, w - 1))
            ymin = int(np.clip(float(bbox[1]), 0, h - 1))
            xmax = int(np.clip(float(bbox[2]), 0, w - 1))
            ymax = int(np.clip(float(bbox[3]), 0, h - 1))
            if xmax > xmin and ymax > ymin:
                cv2.rectangle(annotated, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)
                lines: list[str] = ['target']
                if data.get('selection_reason'):
                    reason = str(data['selection_reason'])
                    lines.append(reason if len(reason) < 80 else reason[:77] + '...')
                if bool(self.get_parameter('annotate_distance').value):
                    dist_m = data.get('distance_m')
                    if isinstance(dist_m, (int, float)):
                        lines.append(f'distance={dist_m:.3f}m')
                if bool(self.get_parameter('annotate_xyz').value):
                    xyz = data.get('xyz_m')
                    if isinstance(xyz, list) and len(xyz) == 3 and all(isinstance(v, (int, float)) for v in xyz):
                        lines.append(f'xyz=({xyz[0]:.3f},{xyz[1]:.3f},{xyz[2]:.3f})m')
                base_y = max(20, ymin - 18 * len(lines) - 5)
                for i, line in enumerate(lines):
                    cv2.putText(
                        annotated,
                        line,
                        (max(0, xmin - 5), base_y + i * 18),
                        cv2.FONT_HERSHEY_SIMPLEX,
                        0.55,
                        (0, 255, 0) if i == 0 else (255, 255, 255),
                        2 if i == 0 else 1,
                        cv2.LINE_AA,
                    )
        return annotated

    def _publish_annotated(self, frame: np.ndarray) -> None:
        try:
            self._annotated_pub.publish(self._bridge.cv2_to_imgmsg(frame, encoding='bgr8'))
        except Exception as exc:
            self.get_logger().warning(f'Failed to publish annotated image: {exc}')

    def _publish_json(self, data: dict[str, Any]) -> None:
        msg = String()
        msg.data = json.dumps(data, ensure_ascii=False)
        self._output_pub.publish(msg)


def main(args: Optional[list[str]] = None) -> None:
    rclpy.init(args=args)
    node = ImageQwenBbx3D()
    try:
        rclpy.spin(node)
    finally:
        node.destroy_node()
        if rclpy.ok():
            rclpy.shutdown()


if __name__ == '__main__':
    main()
