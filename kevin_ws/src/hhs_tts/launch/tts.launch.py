from launch import LaunchDescription
from launch_ros.actions import Node
from ament_index_python.packages import get_package_share_directory
import os

def generate_launch_description():
    
    # 获取 hhs_tts 包的安装路径
    package_share_directory = get_package_share_directory('hhs_tts')
    # 拼接 audio_files 路径
    audio_files_path = os.path.join(package_share_directory, 'audio_files')
    return LaunchDescription([
        Node(
            package='hhs_tts',
            executable='tts_node',
            name='tts_node',
            output='screen',
            parameters=[
                {"audio_files_path": audio_files_path},
                {"default_volume": 80}
            ],
            remappings=[
                # You can add remappings here if needed
            ]
        ),
    ])