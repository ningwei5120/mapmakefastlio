from glob import glob
from setuptools import setup

package_name = 'agt_map_exporters'

setup(name=package_name, version='0.1.0', packages=[package_name], data_files=[
    ('share/ament_index/resource_index/packages', ['resource/' + package_name]),
    ('share/' + package_name, ['package.xml']),
], install_requires=['setuptools'], maintainer='AGT Mapping Team',
    maintainer_email='xuanyang.robotics@gmail.com',
    description='Mapping export nodes: frontend map package exporter, readiness runtime '
                'and keyframe/status artifact export.',
    license='Apache-2.0', tests_require=['pytest'],
    entry_points={'console_scripts': [
        'frontend_map_exporter = agt_map_exporters.frontend_map_exporter:main',
        'frontend_map_export_client = agt_map_exporters.frontend_map_exporter:export_client_main',
        'mapping_wait_ready = agt_map_exporters.session_runtime:wait_ready_main',
        'mapping_export_verified = agt_map_exporters.session_runtime:export_main',
        'mapping_artifact_exporter = agt_map_exporters.artifact_exporter_node:main',
        'mapping_live_supervisor = pipeline.mapping.live_supervisor:supervisor_main',
    ]})
