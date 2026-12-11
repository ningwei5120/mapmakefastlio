from setuptools import setup

package_name = 'agt_map_console'

setup(name=package_name, version='0.1.0', packages=[package_name], data_files=[
    ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
    ('share/' + package_name, ['package.xml']),
], install_requires=['setuptools'], maintainer='AGT Mapping Team',
    maintainer_email='xuanyang.robotics@gmail.com',
    description='Operator console (PyQt5) for verified rosbag2 mapping sessions.',
    license='Apache-2.0', tests_require=['pytest'],
    entry_points={'console_scripts': ['mapping_console = agt_map_console.app:main']})
