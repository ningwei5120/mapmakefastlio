"""RViz 可视化契约单测：帧名对齐、静态 TF、RViz 配置与 RViz 启动命令。"""
import hashlib
import json
import os
from pathlib import Path

import pytest
import yaml

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

from pipeline.mapping.frame_tf import sensor_extrinsic_tf_arguments

REPO = Path(__file__).resolve().parents[2]


@pytest.fixture(scope='session')
def qapp():
    pytest.importorskip('PyQt5.QtWidgets')
    from PyQt5.QtWidgets import QApplication
    return QApplication.instance() or QApplication([])
RVIZ_CONFIG = REPO / 'pipeline' / 'mapping' / 'rviz' / 'mapping_v0.rviz'

SENSOR = {
    'body_frame': 'livox_imu',
    'lidar_frame': 'lidar_link',
    'T_body_lidar_translation_m': [0.011, 0.02329, -0.04412],
    'T_body_lidar_quaternion_xyzw': [0.0, 0.0, 0.0, 1.0],
}


def _rz_displays():
    document = yaml.safe_load(RVIZ_CONFIG.read_text(encoding='utf-8'))
    manager = document['Visualization Manager']
    return manager, manager['Displays']


def test_static_tf_arguments_match_profile_extrinsic():
    args = sensor_extrinsic_tf_arguments(SENSOR)
    assert args[0:2] == ['--x', '0.011']
    assert '--frame-id' in args and 'livox_imu' in args
    assert '--child-frame-id' in args and 'lidar_link' in args
    assert args.count('--qw') == 1


def test_rviz_fixed_frame_matches_fast_livo2_world_frame():
    manager, displays = _rz_displays()
    assert manager['Global Options']['Fixed Frame'] == 'camera_init'
    # 配置里出现的所有 TF 都必须能被 FAST-LIVO2（camera_init->livox_imu）
    # 加上静态外参（livox_imu->lidar_link）覆盖。
    assert any(d.get('Class') == 'rviz_default_plugins/TF' for d in displays)


def test_rviz_displays_cover_all_session_topics():
    _, displays = _rz_displays()
    topics = {d['Topic']['Value'] for d in displays if 'Topic' in d}
    required = {
        '/cloud_registered',          # FAST-LIVO2 世界系点云
        '/cloud_registered_lidar',    # FAST-LIVO2 雷达系点云
        '/mapping/frontend/cloud',    # 归一化点云
        '/mapping/frontend/path',     # 归一化轨迹
        '/mapping/frontend/odometry', # 归一化里程计
        '/path',                      # FAST-LIVO2 原生轨迹
        '/aft_mapped_to_init',        # FAST-LIVO2 原生里程计
    }
    assert required <= topics, f'missing topics: {required - topics}'


def test_rviz_qos_compatible_with_adapter_publishers():
    _, displays = _rz_displays()
    for display in displays:
        topic = display.get('Topic')
        if topic:
            # 适配器与 FAST-LIVO2 都用 reliable 发布；Reliable 订阅同时兼容
            # reliable 与 best_effort 发布者。
            assert topic['Reliability Policy'] == 'Reliable', display['Name']


def test_native_snapshot_syncs_frames_with_profile(tmp_path):
    from pipeline.mapping.snapshot import prepare_backend_snapshot
    native = {
        '/**': {'ros__parameters': {
            'common': {'img_en': 0, 'lidar_en': 1,
                       'lid_topic': '/livox/lidar', 'imu_topic': '/livox/imu'},
            'extrin_calib': {
                'extrinsic_T': [0.011, 0.02329, -0.04412],
                'extrinsic_R': [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
            },
            'imu': {'imu_en': True},
            'frames': {'world_frame': 'odom', 'body_frame': 'livox_frame',
                       'lidar_frame': 'lidar_link'},
        }},
    }
    config = tmp_path / 'native.yaml'
    config.write_text(yaml.safe_dump(native), encoding='utf-8')
    executable = tmp_path / 'fake_backend'
    executable.write_text('#!/bin/sh\n', encoding='utf-8')
    executable.chmod(0o755)
    profile = {
        'backend': {'id': 'fast_livo2_lio', 'implementation': 'fast_livo2',
                    'project': 'FAST-LIVO2', 'mode': 'lio_only', 'source_commit': 'test',
                    'source_path': str(tmp_path), 'config_path': str(config),
                    'config_sha256': hashlib.sha256(config.read_bytes()).hexdigest(),
                    'required_executables': [str(executable)], 'input_format': {
                        'lidar': 'livox_ros_driver2/msg/CustomMsg',
                        'lidar_time_field': 'points.offset_time',
                        'lidar_time_unit': 'nanoseconds_relative_to_header',
                        'imu': 'sensor_msgs/msg/Imu',
                        'imu_acceleration_unit': 'g_native_benchmark_input',
                        'deskew': 'per_point_time'},
                    'loop_closure': False, 'gps_factor': False,
                    'external_global_correction': False,
                    'output_odom_topic': '/aft_mapped_to_init',
                    'output_cloud_topic': '/cloud_registered_lidar',
                    'output_path_topic': '/path', 'output_cloud_frame_mode': 'lidar'},
        'sensor': {'lidar_topic': '/livox/lidar', 'imu_topic': '/livox/imu',
                   'lidar_frame': 'lidar_link', 'imu_frame': 'livox_imu',
                   'body_frame': 'livox_imu', 'imu_acceleration_unit': 'g',
                   'T_body_lidar_translation_m': [0.011, 0.02329, -0.04412],
                   'T_body_lidar_quaternion_xyzw': [0.0, 0.0, 0.0, 1.0]},
        'mapping': {'map_frame': 'camera_init', 'keyframe_distance_m': 0.5,
                    'keyframe_rotation_deg': 10.0},
    }
    output = tmp_path / 'run'
    output.mkdir()
    snapshot = prepare_backend_snapshot(profile, output, lidar_topic='/livox/lidar',
                                        imu_topic='/livox/imu', use_sim_time=False)
    document = yaml.safe_load(snapshot.config_bytes)
    frames = document['/**']['ros__parameters']['frames']
    assert frames == {'world_frame': 'camera_init', 'body_frame': 'livox_imu',
                      'lidar_frame': 'lidar_link'}


def test_console_rviz_command_uses_sim_time_only_for_bag(qapp):
    from apps.console.agt_map_console.app import Console
    window = Console()
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('live'))
    assert 'use_sim_time' not in window._rviz_command()
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('bag'))
    assert ' -p use_sim_time:=true' in window._rviz_command()
    # 仅录制/离线优化不是 bag 时间轴，不得注入 sim time。
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('record'))
    assert 'use_sim_time' not in window._rviz_command()
    window.close()


def test_console_rviz_command_runs_rviz2_directly(qapp):
    from apps.console.agt_map_console.app import Console
    window = Console()
    command = window._rviz_command()
    # 不能经过 `ros2 run` Python 包装层，否则关闭时会留下孤儿 rviz2 窗口。
    assert 'exec rviz2 -d' in command
    assert 'ros2 run rviz2' not in command
    window.close()


def test_console_defaults_to_locally_owned_livox_config(qapp, monkeypatch):
    import apps.console.agt_map_console.app as app_module
    from apps.console.agt_map_console.app import Console
    from pipeline.mapping.livox_probe import parse_livox_config
    # 用确定性的“本机网卡”判定，避免依赖测试机当前雷达网卡是否在线。
    owned = '192.168.1.50'
    monkeypatch.setattr(app_module, 'host_ip_owned', lambda ip: ip == owned)
    window = Console()
    selected = window.livox_edit.text()
    assert selected.endswith('MID360s_lab_config.json')
    assert parse_livox_config(selected)['host_ip'] == owned
    window.close()
