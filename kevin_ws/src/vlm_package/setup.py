from setuptools import find_packages, setup
import os
from glob import glob

package_name = 'vlm_package'

setup(
    name=package_name,
    version='0.0.0',
    packages=find_packages(exclude=['test']),
    data_files=[
        ('share/ament_index/resource_index/packages',
            ['resource/' + package_name]),
        ('share/' + package_name, ['package.xml']),
        (os.path.join('share', package_name, 'launch'), glob('launch/*.launch.py')),
    ],
    install_requires=['setuptools'],
    zip_safe=True,
    maintainer='thor',
    maintainer_email='thor@todo.todo',
    description='TODO: Package description',
    license='Apache-2.0',
    extras_require={
        'test': [
            'pytest',
        ],
    },
    entry_points={
        'console_scripts': [
            'vlm_detector = vlm_package.vlm_detector_node:main',
            'image_qwen_bbx3d = vlm_package.image_qwen_bbx3d:main',
        ],
    },
)
