"""Verified offline mapping launcher: bag -> FAST-LIVO2 LIO-only -> map_package."""
from launch import LaunchDescription
from launch.actions import DeclareLaunchArgument, OpaqueFunction

from pipeline.mapping.session_launch import launch_session


def generate_launch_description():
    arguments = [
        DeclareLaunchArgument('fastlio_config', default_value='',
                              description='Retired: use backend_profile for FAST-LIVO2'),
        DeclareLaunchArgument('bag_path', description='Read-only rosbag2 directory'),
        DeclareLaunchArgument('output_dir', description='New or empty run output directory'),
        DeclareLaunchArgument('lidar_topic', default_value='auto'),
        DeclareLaunchArgument('imu_topic', default_value='auto'),
        DeclareLaunchArgument('reference_mode', default_value='frontend',
                              description='verified frontend source package; legacy PGO/FAST-LIO2 '
                                          'modes are disabled'),
        DeclareLaunchArgument('backend_profile_source_sha256', default_value='',
                              description='Optional CLI-pinned hash of selected source profile; '
                                          'mismatch fails startup'),
        DeclareLaunchArgument('backend_profile', default_value='',
                              description='Optional mounted complete FAST-LIVO2 profile with native '
                                          'config hash and frames'),
        DeclareLaunchArgument('mapping_backend', default_value='',
                              description='backend profile; defaults to fast_livo2_lio'),
        DeclareLaunchArgument('playback_rate', default_value='1.0'),
        DeclareLaunchArgument('start_rviz', default_value='true'),
        DeclareLaunchArgument('start_paused', default_value='false'),
        DeclareLaunchArgument('auto_export', default_value='true'),
        DeclareLaunchArgument('lidar_mask', default_value='',
                              description='Occluder mask az_min,az_max,el_min,el_max,r_min,r_max '
                                          'in deg/m; only the LIO input is filtered'),
        DeclareLaunchArgument('pgo_enabled', default_value='false',
                              description='Run the pinned external PGO backend and export its '
                                          'optimized keyframes'),
        DeclareLaunchArgument('pgo_config', default_value='',
                              description='External PGO YAML; defaults to the agt_pgo_backend '
                                          'MID360 profile'),
        DeclareLaunchArgument('keep_open', default_value='false'),
        DeclareLaunchArgument('startup_timeout', default_value='45.0'),
        DeclareLaunchArgument('export_timeout', default_value='180.0'),
        DeclareLaunchArgument('drain_seconds', default_value='3.0'),
    ]
    return LaunchDescription(arguments + [OpaqueFunction(function=launch_session)])
