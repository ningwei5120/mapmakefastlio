"""可视化辅助：传感器外参静态 TF（body→lidar）。

用于让 `lidar_frame`（如 lidar_link）下的点云（/cloud_registered_lidar）能在
RViz 中从建图世界帧（camera_init）正确变换显示；FAST-LIVO2 只广播
world→body 的动态 TF，不广播 body→lidar，因此由 launch 补一个
tf2_ros static_transform_publisher。
"""


def sensor_extrinsic_tf_arguments(sensor):
    """返回 static_transform_publisher 的参数列表（body_frame → lidar_frame）。"""
    translation = [float(value) for value in sensor['T_body_lidar_translation_m']]
    quaternion = [float(value) for value in sensor['T_body_lidar_quaternion_xyzw']]
    if len(translation) != 3 or len(quaternion) != 4:
        raise ValueError('sensor extrinsic must be 3D translation + xyzw quaternion')
    return ['--x', f'{translation[0]:g}', '--y', f'{translation[1]:g}',
            '--z', f'{translation[2]:g}',
            '--qx', f'{quaternion[0]:g}', '--qy', f'{quaternion[1]:g}',
            '--qz', f'{quaternion[2]:g}', '--qw', f'{quaternion[3]:g}',
            '--frame-id', str(sensor['body_frame']),
            '--child-frame-id', str(sensor['lidar_frame'])]


def sensor_extrinsic_tf_node(sensor, *, use_sim_time=None):
    """构造 launch_ros 静态 TF 节点（延迟导入，纯 Python 测试不需要 ROS）。"""
    from launch_ros.actions import Node

    parameters = [{'use_sim_time': True}] if use_sim_time else None
    return Node(package='tf2_ros', executable='static_transform_publisher',
                name='mapping_sensor_extrinsic', output='screen',
                arguments=sensor_extrinsic_tf_arguments(sensor),
                parameters=parameters)
