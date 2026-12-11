from glob import glob
from setuptools import setup

package_name = 'agt_map_mapping'

setup(name=package_name, version='0.1.0', packages=[package_name], data_files=[
    ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
    ('share/' + package_name, ['package.xml']),
    ('share/' + package_name + '/launch', glob('launch/*.launch.py')),
    ('share/' + package_name + '/rviz', glob('rviz/*.rviz')),
], install_requires=['setuptools'], maintainer='AGT Mapping Team',
    maintainer_email='xuanyang.robotics@gmail.com',
    description='Verified offline mapping launch composition (bag -> FAST-LIVO2 LIO-only -> '
                'map_package).', license='Apache-2.0', tests_require=['pytest'],
    entry_points={'console_scripts': []})
