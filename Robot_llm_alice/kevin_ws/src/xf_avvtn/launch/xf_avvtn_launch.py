#!/usr/bin/env python3
"""Launch file for xf_avvtn node."""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    """Generate launch description for xf_avvtn."""
    return LaunchDescription([
        Node(
            package='xf_avvtn',
            executable='xf_avvtn_node',
            name='xf_avvtn_node',
            output='screen',
            parameters=[
                # Add parameters here if needed
            ]
        )
    ])
