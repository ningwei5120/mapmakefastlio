"""在线 MID360 建图入口（ROS2 launch）。

用法（通常经 scripts/run_mapping.sh --live 或建图控制台调用）：
  ros2 launch agt_map_mapping mapping_live_mid360.launch.py \
    livox_config:=/path/MID360_config.json output_dir:=/path/run \
    backend_profile:=/path/profile.yaml [robot:=bunker_v1|yhs_v1] ...
结束采集：ros2 service call /mapping/session/finish std_srvs/srv/Trigger "{}"
（或 touch <output>/STOP_MAPPING；--duration 秒后自动结束）。
"""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction

from pipeline.mapping.live_launch import launch_live_session


def generate_launch_description():
    arguments = [
        DeclareLaunchArgument('fastlio_config', default_value='',
                              description='Retired: use backend_profile for FAST-LIVO2'),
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
                              description='Abort (no export) when IMU is silent this long; '
                                          '0 disables'),
        DeclareLaunchArgument('record_topics', default_value='',
                              description='Comma-separated extra topics recorded into '
                                          '<output>/raw_bag'),
        DeclareLaunchArgument('lidar_mask', default_value='',
                              description='Occluder mask az_min,az_max,el_min,el_max,'
                                          'r_min,r_max (deg/m)'),
        DeclareLaunchArgument('reference_mode', default_value='frontend'),
        DeclareLaunchArgument('mapping_backend', default_value='',
                              description='backend profile; defaults to fast_livo2_lio'),
        DeclareLaunchArgument('backend_profile', default_value=''),
        DeclareLaunchArgument('backend_profile_source_sha256', default_value=''),
        DeclareLaunchArgument('start_rviz', default_value='true'),
        DeclareLaunchArgument('keep_open', default_value='false'),
        DeclareLaunchArgument('pgo_enabled', default_value='false'),
        DeclareLaunchArgument('pgo_config', default_value=''),
        DeclareLaunchArgument('startup_timeout', default_value='45.0'),
        DeclareLaunchArgument('export_timeout', default_value='180.0'),
        DeclareLaunchArgument('drain_seconds', default_value='3.0'),
    ]
    return LaunchDescription(arguments + [OpaqueFunction(function=launch_live_session)])
