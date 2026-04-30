"""Launch talk_server (WebSocket TTS) + hhs_tts (PCM audio playback)"""

from launch import LaunchDescription
from launch_ros.actions import Node


def generate_launch_description():
    return LaunchDescription([
        # TTS 音频播放节点（接收 PCM 流 → 扬声器输出）
        Node(
            package='hhs_tts',
            executable='tts_node',
            name='tts_node',
            output='screen',
            parameters=[{
                'audio_files_path': '/home/thor/KEVIN_WS/src/hhs_tts/audio_files',
            }]
        ),

        # Talk Skill Server（接收 Brain WebSocket 文本 → 火山 TTS → /tts/audio_stream）
        Node(
            package='skill_servers',
            executable='talk_server',
            name='talk_skill_server',
            output='screen',
            parameters=[{
                'ws_port': 9001,
            }]
        ),
    ])
