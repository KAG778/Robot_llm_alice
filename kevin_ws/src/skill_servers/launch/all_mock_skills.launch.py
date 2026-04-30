"""Launch file to start all mock skill servers (Nav, Talk, Grasp, Localize)"""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    """Generate launch description with all mock skill servers"""

    return LaunchDescription([
        # Mock Navigation Skill Server
        Node(
            package='skill_servers',
            executable='mock_nav_server',
            name='mock_nav_skill_server',
            output='screen',
            parameters=[],
            arguments=['--ros-args', '--log-level', 'info']
        ),

        # Mock Talk Skill Server
        Node(
            package='skill_servers',
            executable='mock_talk_server',
            name='mock_talk_skill_server',
            output='screen',
            parameters=[],
            arguments=['--ros-args', '--log-level', 'info']
        ),

        # Mock Grasp Skill Server
        Node(
            package='skill_servers',
            executable='mock_grasp_server',
            name='mock_grasp_skill_server',
            output='screen',
            parameters=[],
            arguments=['--ros-args', '--log-level', 'info']
        ),

        # Mock Localize Skill Server
        Node(
            package='skill_servers',
            executable='mock_localize_server',
            name='mock_localize_skill_server',
            output='screen',
            parameters=[],
            arguments=['--ros-args', '--log-level', 'info']
        ),
    ])
