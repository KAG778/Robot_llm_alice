"""
Launch file for VLM detector node.
"""
from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    """Generate launch description for VLM detector node."""

    vlm_detector_node = Node(
        package='vlm_package',
        executable='vlm_detector',
        name='vlm_detector_node',
        output='screen',
        parameters=[{
            'llama_server_url': 'http://localhost:8080',
            'rgb_topic': '/camera/camera/color/image_raw',
            'depth_topic': '/camera/camera/depth/image_rect_raw',
            'results_topic': '/vlm_detection/results',
            'marker_topic': '/vlm_detection/markers',
            'request_timeout': 5.0,
            'sync_queue_size': 10,
            'sync_slop': 0.1,
            'camera_optical_frame': 'camera_color_optical_frame'
        }]
    )

    return LaunchDescription([
        vlm_detector_node
    ])
