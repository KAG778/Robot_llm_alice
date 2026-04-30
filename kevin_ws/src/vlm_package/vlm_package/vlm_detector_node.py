"""
VLM Detector Node - ROS2 node for vision-language model based object detection.

Subscribes to RGB and depth images, sends RGB to llama.cpp server for detection,
extracts depth from detected bounding box, and publishes visualization markers.
"""
import rclpy
from rclpy.node import Node
from rclpy.qos import QoSProfile, ReliabilityPolicy, HistoryPolicy
from sensor_msgs.msg import Image
from visualization_msgs.msg import Marker, MarkerArray
from vision_msgs.msg import Detection2D, Detection2DArray, ObjectHypothesisWithPose
from geometry_msgs.msg import Pose2D
from cv_bridge import CvBridge
import message_filters
import numpy as np

from vlm_package.utils.llama_client import LlamaClient
from vlm_package.utils.depth_processor import extract_depth_at_bbox
from std_msgs.msg import String
import cv2
import json
import time


class VLMDetectorNode(Node):
    """ROS2 node for VLM-based object detection with depth estimation."""

    def __init__(self):
        super().__init__('vlm_detector_node')

        # Declare parameters
        self.declare_parameter('llama_server_url', 'http://localhost:8080')
        self.declare_parameter('rgb_topic', '/camera/camera/color/image_raw')
        self.declare_parameter('depth_topic', '/camera/camera/aligned_depth_to_color/image_raw')
        self.declare_parameter('results_topic', '/vlm_detection/results')
        self.declare_parameter('marker_topic', '/vlm_detection/markers')
        self.declare_parameter('annotated_image_topic', '/vlm_detection/annotated_image')
        self.declare_parameter('model_output_topic', '/vlm_detection/model_output')
        self.declare_parameter('request_timeout', 5.0)
        self.declare_parameter('sync_queue_size', 10)
        self.declare_parameter('sync_slop', 0.1)
        self.declare_parameter('camera_optical_frame', 'camera_color_optical_frame')
        self.declare_parameter('detection_interval', 1.0)  # Detection interval in seconds

        # Get parameters
        server_url = self.get_parameter('llama_server_url').value
        rgb_topic = self.get_parameter('rgb_topic').value
        depth_topic = self.get_parameter('depth_topic').value
        results_topic = self.get_parameter('results_topic').value
        marker_topic = self.get_parameter('marker_topic').value
        annotated_image_topic = self.get_parameter('annotated_image_topic').value
        model_output_topic = self.get_parameter('model_output_topic').value
        timeout = self.get_parameter('request_timeout').value
        queue_size = self.get_parameter('sync_queue_size').value
        slop = self.get_parameter('sync_slop').value
        self.camera_frame = self.get_parameter('camera_optical_frame').value
        self.detection_interval = self.get_parameter('detection_interval').value

        # Initialize utilities
        self.bridge = CvBridge()
        self.llama_client = LlamaClient(server_url, timeout)
        self.last_detection_time = 0.0  # Track last detection time
        self.last_bbox = None  # Store last detection for continuous display
        self.last_depth = None

        # QoS profile for sensor data
        sensor_qos = QoSProfile(
            reliability=ReliabilityPolicy.BEST_EFFORT,
            history=HistoryPolicy.KEEP_LAST,
            depth=10
        )

        # Create synchronized subscribers
        rgb_sub = message_filters.Subscriber(
            self, Image, rgb_topic, qos_profile=sensor_qos
        )
        depth_sub = message_filters.Subscriber(
            self, Image, depth_topic, qos_profile=sensor_qos
        )

        # Time synchronizer
        self.ts = message_filters.ApproximateTimeSynchronizer(
            [rgb_sub, depth_sub],
            queue_size=queue_size,
            slop=slop
        )
        self.ts.registerCallback(self.synchronized_callback)

        # Publishers
        self.results_pub = self.create_publisher(
            Detection2DArray, results_topic, 10
        )
        self.marker_pub = self.create_publisher(
            MarkerArray, marker_topic, 10
        )
        self.annotated_image_pub = self.create_publisher(
            Image, annotated_image_topic, 10
        )
        self.model_output_pub = self.create_publisher(
            String, model_output_topic, 10
        )

        self.get_logger().info(f'VLM Detector Node initialized')
        self.get_logger().info(f'  RGB topic: {rgb_topic}')
        self.get_logger().info(f'  Depth topic: {depth_topic}')
        self.get_logger().info(f'  Annotated image topic: {annotated_image_topic}')
        self.get_logger().info(f'  Model output topic: {model_output_topic}')
        self.get_logger().info(f'  Server URL: {server_url}')
        self.get_logger().info(f'  Camera frame: {self.camera_frame}')
        self.get_logger().info(f'  Detection interval: {self.detection_interval}s')
        self.get_logger().info(f'Node is ready and will continuously detect objects')

    def synchronized_callback(self, rgb_msg, depth_msg):
        """
        Callback for synchronized RGB and depth images.

        Args:
            rgb_msg: sensor_msgs/Image (RGB)
            depth_msg: sensor_msgs/Image (Depth)
        """
        try:
            # Convert ROS images to OpenCV format
            rgb_image = self.bridge.imgmsg_to_cv2(rgb_msg, desired_encoding='bgr8')
            depth_image = self.bridge.imgmsg_to_cv2(depth_msg, desired_encoding='passthrough')

            # Get depth encoding for processing
            depth_encoding = depth_msg.encoding

            # Check if enough time has passed since last detection
            current_time = time.time()
            time_since_last = current_time - self.last_detection_time
            should_detect = time_since_last >= self.detection_interval

            if should_detect:
                self.get_logger().info(f'Performing detection (interval: {time_since_last:.2f}s)...')

                # Send RGB image to llama.cpp for detection
                detection_result = self.llama_client.detect_object(rgb_image)
                self.last_detection_time = current_time

                # Publish model output as JSON string
                if detection_result is not None:
                    model_output_msg = String()
                    model_output_msg.data = json.dumps(detection_result, ensure_ascii=False)
                    self.model_output_pub.publish(model_output_msg)

                if detection_result is None:
                    self.get_logger().warn('Detection request failed, keeping last result')
                    # Keep last detection, continue displaying
                elif not detection_result['found']:
                    self.get_logger().info('No object detected')
                    self.clear_markers(rgb_msg.header.stamp)
                    self.publish_empty_results(rgb_msg.header.stamp)
                    self.last_bbox = None
                    self.last_depth = None
                else:
                    # Extract detection info
                    bbox = detection_result['bbox']
                    product_conf = detection_result['product_confidence']
                    grasp_conf = detection_result['grasp_confidence']
                    reason = detection_result['selection_reason']

                    self.get_logger().info(f'Object detected: bbox={bbox}, conf={product_conf:.2f}')
                    self.get_logger().info(f'  Selection reason: {reason}')

                    # Extract depth at bbox center
                    depth_value = extract_depth_at_bbox(depth_image, bbox, depth_encoding)
                    if depth_value is None:
                        depth_value = 1.0  # Fallback
                        self.get_logger().warn(f'Using fallback depth: {depth_value}m')
                    else:
                        self.get_logger().info(f'Depth at bbox center: {depth_value:.3f}m')

                    # Store last detection
                    self.last_bbox = bbox
                    self.last_depth = depth_value

                    # Publish detection results
                    self.publish_detection_results(
                        rgb_msg.header.stamp, bbox, product_conf, grasp_conf, depth_value
                    )

                    # Publish visualization markers
                    self.publish_detection_markers(
                        rgb_msg.header.stamp, bbox, depth_value, product_conf, grasp_conf, reason
                    )
            else:
                # Skip detection, but log that we're still receiving frames
                if int(current_time * 10) % 10 == 0:  # Log every ~1 second
                    self.get_logger().info(
                        f'Receiving frames (next detection in {self.detection_interval - time_since_last:.1f}s)...',
                        throttle_duration_sec=1.0
                    )

            # Always publish annotated image with current or last detection
            self.publish_annotated_image(rgb_msg, rgb_image, self.last_bbox, self.last_depth)

        except Exception as e:
            self.get_logger().error(f'Error in synchronized callback: {e}')
            import traceback
            self.get_logger().error(traceback.format_exc())

    def publish_detection_results(self, timestamp, bbox, product_conf, grasp_conf, depth):
        """
        Publish detection results as Detection2DArray.

        Args:
            timestamp: ROS time
            bbox: [xmin, ymin, xmax, ymax]
            product_conf: product confidence
            grasp_conf: grasp confidence
            depth: depth in meters
        """
        xmin, ymin, xmax, ymax = bbox
        center_x = (xmin + xmax) / 2.0
        center_y = (ymin + ymax) / 2.0
        size_x = xmax - xmin
        size_y = ymax - ymin

        # Create Detection2D message
        detection = Detection2D()
        detection.header.stamp = timestamp
        detection.header.frame_id = self.camera_frame

        # Object hypothesis
        hypothesis = ObjectHypothesisWithPose()
        hypothesis.hypothesis.class_id = 'water_bottle'
        hypothesis.hypothesis.score = product_conf if product_conf else 0.0
        detection.results.append(hypothesis)

        # Bounding box
        detection.bbox.center = Pose2D()
        detection.bbox.center.x = center_x
        detection.bbox.center.y = center_y
        detection.bbox.size_x = size_x
        detection.bbox.size_y = size_y

        # Create Detection2DArray
        detection_array = Detection2DArray()
        detection_array.header.stamp = timestamp
        detection_array.header.frame_id = self.camera_frame
        detection_array.detections.append(detection)

        self.results_pub.publish(detection_array)

    def publish_empty_results(self, timestamp):
        """Publish empty detection results."""
        detection_array = Detection2DArray()
        detection_array.header.stamp = timestamp
        detection_array.header.frame_id = self.camera_frame
        self.results_pub.publish(detection_array)

    def publish_detection_markers(self, timestamp, bbox, depth, product_conf, grasp_conf, reason):
        """
        Publish visualization markers for rviz2.

        Args:
            timestamp: ROS time
            bbox: [xmin, ymin, xmax, ymax]
            depth: depth in meters
            product_conf: product confidence
            grasp_conf: grasp confidence
            reason: selection reason
        """
        marker_array = MarkerArray()

        # Camera intrinsics (approximate for visualization)
        # Assuming typical RealSense D435 parameters
        fx = 615.0  # focal length x
        fy = 615.0  # focal length y
        cx = 320.0  # principal point x
        cy = 240.0  # principal point y

        xmin, ymin, xmax, ymax = bbox
        center_x = (xmin + xmax) / 2.0
        center_y = (ymin + ymax) / 2.0

        # Convert 2D bbox center to 3D position
        x_3d = (center_x - cx) * depth / fx
        y_3d = (center_y - cy) * depth / fy
        z_3d = depth

        # Marker 1: Center sphere
        sphere_marker = Marker()
        sphere_marker.header.stamp = timestamp
        sphere_marker.header.frame_id = self.camera_frame
        sphere_marker.ns = 'detection_center'
        sphere_marker.id = 0
        sphere_marker.type = Marker.SPHERE
        sphere_marker.action = Marker.ADD
        sphere_marker.pose.position.x = z_3d
        sphere_marker.pose.position.y = -x_3d
        sphere_marker.pose.position.z = -y_3d
        sphere_marker.pose.orientation.w = 1.0
        sphere_marker.scale.x = 0.05
        sphere_marker.scale.y = 0.05
        sphere_marker.scale.z = 0.05
        sphere_marker.color.r = 0.0
        sphere_marker.color.g = 1.0
        sphere_marker.color.b = 0.0
        sphere_marker.color.a = 1.0
        marker_array.markers.append(sphere_marker)

        # Marker 2: Text label
        text_marker = Marker()
        text_marker.header.stamp = timestamp
        text_marker.header.frame_id = self.camera_frame
        text_marker.ns = 'detection_label'
        text_marker.id = 1
        text_marker.type = Marker.TEXT_VIEW_FACING
        text_marker.action = Marker.ADD
        text_marker.pose.position.x = z_3d
        text_marker.pose.position.y = -x_3d
        text_marker.pose.position.z = -y_3d + 0.1  # Above center
        text_marker.pose.orientation.w = 1.0
        text_marker.scale.z = 0.05  # Text height
        text_marker.color.r = 1.0
        text_marker.color.g = 1.0
        text_marker.color.b = 1.0
        text_marker.color.a = 1.0
        conf_str = f'{product_conf:.2f}' if product_conf else 'N/A'
        text_marker.text = f'矿泉水 | {depth:.2f}m | Conf: {conf_str}'
        marker_array.markers.append(text_marker)

        # Marker 3: Bounding box (LINE_STRIP)
        bbox_marker = Marker()
        bbox_marker.header.stamp = timestamp
        bbox_marker.header.frame_id = self.camera_frame
        bbox_marker.ns = 'detection_bbox'
        bbox_marker.id = 2
        bbox_marker.type = Marker.LINE_STRIP
        bbox_marker.action = Marker.ADD
        bbox_marker.pose.orientation.w = 1.0
        bbox_marker.scale.x = 0.005  # Line width

        # Calculate 3D corners of bbox
        corners_2d = [
            (xmin, ymin), (xmax, ymin), (xmax, ymax), (xmin, ymax), (xmin, ymin)
        ]
        for px, py in corners_2d:
            x = (px - cx) * depth / fx
            y = (py - cy) * depth / fy
            from geometry_msgs.msg import Point
            point = Point()
            point.x = z_3d
            point.y = -x
            point.z = -y
            bbox_marker.points.append(point)

        bbox_marker.color.r = 0.0
        bbox_marker.color.g = 1.0
        bbox_marker.color.b = 0.0
        bbox_marker.color.a = 1.0
        marker_array.markers.append(bbox_marker)

        self.marker_pub.publish(marker_array)

    def clear_markers(self, timestamp):
        """Clear all visualization markers."""
        marker_array = MarkerArray()

        for marker_id in range(3):
            marker = Marker()
            marker.header.stamp = timestamp
            marker.header.frame_id = self.camera_frame
            marker.id = marker_id
            marker.action = Marker.DELETE
            marker_array.markers.append(marker)

        self.marker_pub.publish(marker_array)

    def publish_annotated_image(self, rgb_msg, rgb_image, bbox, depth_value):
        """
        Publish RGB image with bounding box annotation.

        Args:
            rgb_msg: Original ROS Image message
            rgb_image: OpenCV image (BGR)
            bbox: [xmin, ymin, xmax, ymax] or None
            depth_value: Depth in meters or None
        """
        # Create a copy to draw on
        annotated_image = rgb_image.copy()

        if bbox is not None:
            xmin, ymin, xmax, ymax = bbox
            xmin, ymin, xmax, ymax = int(xmin), int(ymin), int(xmax), int(ymax)

            # Draw bounding box (green)
            cv2.rectangle(annotated_image, (xmin, ymin), (xmax, ymax), (0, 255, 0), 2)

            # Prepare label text
            if depth_value is not None:
                label = f'Water Bottle | {depth_value:.2f}m'
            else:
                label = 'Water Bottle'

            # Calculate text size and position
            font = cv2.FONT_HERSHEY_SIMPLEX
            font_scale = 0.6
            thickness = 2
            (text_width, text_height), baseline = cv2.getTextSize(
                label, font, font_scale, thickness
            )

            # Draw label background
            label_y = ymin - 10 if ymin - 10 > text_height else ymin + text_height + 10
            cv2.rectangle(
                annotated_image,
                (xmin, label_y - text_height - baseline),
                (xmin + text_width, label_y + baseline),
                (0, 255, 0),
                -1
            )

            # Draw label text (black)
            cv2.putText(
                annotated_image,
                label,
                (xmin, label_y),
                font,
                font_scale,
                (0, 0, 0),
                thickness
            )

        # Convert back to ROS message
        try:
            annotated_msg = self.bridge.cv2_to_imgmsg(annotated_image, encoding='bgr8')
            annotated_msg.header = rgb_msg.header
            self.annotated_image_pub.publish(annotated_msg)
        except Exception as e:
            self.get_logger().error(f'Error publishing annotated image: {e}')


def main(args=None):
    """Main entry point for the node."""
    rclpy.init(args=args)
    node = VLMDetectorNode()

    try:
        rclpy.spin(node)
    except KeyboardInterrupt:
        pass
    finally:
        node.destroy_node()
        rclpy.shutdown()


if __name__ == '__main__':
    main()
