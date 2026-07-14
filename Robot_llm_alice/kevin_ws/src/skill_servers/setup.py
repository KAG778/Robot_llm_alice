from setuptools import find_packages, setup
import os
from glob import glob

package_name = 'skill_servers'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
        (os.path.join('share', package_name), ['.env']),
        (os.path.join('share', package_name), glob('*.pcm')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='thor',
    maintainer_email='thor@todo.todo',
    description='Skill server nodes',
    license='TODO: License declaration',
    entry_points={
        'console_scripts': [
            'nav_server = skill_servers.nav_server:main',
            'talk_server = skill_servers.talk_server:main',
            'mock_nav_server = skill_servers.mock_nav_server:main',
            'mock_talk_server = skill_servers.mock_talk_server:main',
            'mock_grasp_server = skill_servers.mock_grasp_server:main',
            'mock_localize_server = skill_servers.mock_localize_server:main',
            'asr_bridge = skill_servers.asr_bridge_node:main',
        ],
    },
)
