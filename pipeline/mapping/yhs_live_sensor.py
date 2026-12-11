"""YHS/单 MID360 传感器节点（源 yhs_live_sensor.py，commit 5f5b815）。

只负责 Livox 驱动；不启动底盘、不发布机器人 TF。bunker_v1 与 yhs_v1
在本项目中都走这个传感器所有者路径（整机底盘驱动不在本项目范围）。
"""


def sensor_parameters(source, frame_id):
    """Same CustomMsg mode as mapping_custom; source was statically validated."""
    return {
        'xfer_format': 1,
        'multi_topic': 0,
        'data_src': 0,
        'publish_freq': float(source.publish_freq),
        'output_data_type': 0,
        'frame_id': str(frame_id),
        'lvx_file_path': '',
        'user_config_path': str(source.path),
        'cmdline_input_bd_code': 'livox0000000001',
    }


def make_sensor_node(source, frame_id):
    """只在真正启动受监督的实时会话时加载 launch 类型。"""
    from launch_ros.actions import Node
    from launch_ros.parameter_descriptions import ParameterValue

    params = sensor_parameters(source, frame_id)
    params['frame_id'] = ParameterValue(params['frame_id'], value_type=str)
    params['user_config_path'] = ParameterValue(params['user_config_path'], value_type=str)
    return Node(package='livox_ros_driver2', executable='livox_ros_driver2_node',
                name='livox_lidar_publisher', output='screen', parameters=[params])
