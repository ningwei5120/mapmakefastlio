"""仅录制数据集入口（ROS2 launch）。

用法（通常经 scripts/run_mapping.sh --live --record-only 或建图控制台调用）：
  ros2 launch agt_map_mapping mapping_record_only.launch.py \
    livox_config:=/path/MID360_config.json output_dir:=/path/run [robot:=bunker_v1|yhs_v1]
只录制 /livox/lidar 与 /livox/imu（可加 record_topics）到 <output>/raw_bag，
不启动 FAST-LIVO2 建图、不导出 map_package。
结束采集：ros2 service call /mapping/session/finish std_srvs/srv/Trigger "{}"
（或 touch <output>/STOP_MAPPING；--duration 秒后自动结束）。
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction

from pipeline.mapping.record_launch import launch_record_session


def generate_launch_description():
    arguments = [
        DeclareLaunchArgument('livox_config', description='livox_ros_driver2 MID360 JSON'),
        DeclareLaunchArgument('output_dir', description='New or empty run output directory'),
        DeclareLaunchArgument('robot', default_value='bunker_v1',
                              description='sensor owner label (bunker_v1|yhs_v1); '
                                          'both use the single MID360 driver path'),
        DeclareLaunchArgument('lidar_topic', default_value='/livox/lidar'),
        DeclareLaunchArgument('imu_topic', default_value='/livox/imu'),
        DeclareLaunchArgument('publish_freq', default_value='10.0'),
        DeclareLaunchArgument('frame_id', default_value='livox_frame'),
        DeclareLaunchArgument('duration_seconds', default_value='0.0',
                              description='Stop automatically after N seconds (0 = manual)'),
        DeclareLaunchArgument('sensor_stall_seconds', default_value='5.0',
                              description='Abort when IMU is silent this long; 0 disables'),
        DeclareLaunchArgument('record_topics', default_value='',
                              description='Comma-separated extra topics recorded into '
                                          '<output>/raw_bag'),
        DeclareLaunchArgument('keep_open', default_value='false'),
    ]
    return LaunchDescription(arguments + [OpaqueFunction(function=launch_record_session)])
