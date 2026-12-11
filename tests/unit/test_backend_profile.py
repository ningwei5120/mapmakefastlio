"""backend profile 相对路径解析与 provenance 校验（规格书 §8.2/§9.2）。"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest
import yaml

from contracts.backend_profile import ProfileError, resolve_backend

NATIVE = {
    '/**': {
        'ros__parameters': {
            'common': {'img_en': 0, 'lidar_en': 1, 'lid_topic': '/livox/lidar',
                       'imu_topic': '/livox/imu'},
            'extrin_calib': {
                'extrinsic_T': [0.011, 0.02329, -0.04412],
                'extrinsic_R': [1.0, 0.0, 0.0, 0.0, 1.0, 0.0, 0.0, 0.0, 1.0],
            },
            'imu': {'imu_en': True},
        }
    }
}


def _write(path: Path, data) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(data, bytes):
        path.write_bytes(data)
    else:
        path.write_text(yaml.safe_dump(data), encoding='utf-8')
    return path


def _profile_tree(tmp_path: Path) -> tuple[Path, Path]:
    """构造 profile + 相对依赖；返回 (profile_path, repo_like_root)。"""
    root = tmp_path / 'proj'
    source = root / 'external' / 'fastlivo2' / 'src'
    source.mkdir(parents=True)
    source_file = _write(source / 'main.cpp', b'int main(){return 0;}\n')
    config = _write(root / 'external' / 'fastlivo2' / 'config' / 'native.yaml', NATIVE)
    executable = _write(root / 'external' / 'fastlivo2' / 'bin' / 'fastlivo_mapping', b'#!/bin/sh\n')
    os.chmod(executable, 0o755)
    profile = {
        'backend': {
            'id': 'fast_livo2_lio', 'implementation': 'fast_livo2', 'project': 'FAST-LIVO2',
            'mode': 'lio_only', 'source_commit': '1e96f08',
            'source_path': '../../external/fastlivo2/src',
            'config_path': '../../external/fastlivo2/config/native.yaml',
            'config_sha256': hashlib.sha256(config.read_bytes()).hexdigest(),
            'required_executables': ['../../external/fastlivo2/bin/fastlivo_mapping'],
            'input_format': {
                'lidar': 'livox_ros_driver2/msg/CustomMsg',
                'lidar_time_field': 'points.offset_time',
                'lidar_time_unit': 'nanoseconds_relative_to_header',
                'imu': 'sensor_msgs/msg/Imu',
                'imu_acceleration_unit': 'g_native_benchmark_input',
                'deskew': 'per_point_time',
            },
            'loop_closure': False, 'gps_factor': False,
            'external_global_correction': False,
            'output_odom_topic': '/aft_mapped_to_init',
            'output_cloud_topic': '/cloud_registered_lidar',
            'output_path_topic': '/path', 'output_cloud_frame_mode': 'lidar',
            'source_files_sha256': {
                '../../external/fastlivo2/src/main.cpp':
                    hashlib.sha256(source_file.read_bytes()).hexdigest(),
            },
        },
        'sensor': {
            'lidar_topic': '/agt/sensors/lidar/custom', 'imu_topic': '/agt/sensors/imu/data',
            'lidar_frame': 'lidar_link', 'imu_frame': 'livox_imu', 'body_frame': 'livox_imu',
            'imu_acceleration_unit': 'g',
            'T_body_lidar_translation_m': [0.011, 0.02329, -0.04412],
            'T_body_lidar_quaternion_xyzw': [0.0, 0.0, 0.0, 1.0],
        },
        'mapping': {'map_frame': 'camera_init', 'keyframe_distance_m': 0.5,
                    'keyframe_rotation_deg': 10.0},
    }
    profile_path = _write(root / 'configs' / 'backends' / 'fast_livo2_lio.yaml', profile)
    return profile_path, root


def test_relative_paths_resolve_against_profile_dir(tmp_path):
    profile_path, root = _profile_tree(tmp_path)
    profile = resolve_backend(profile_path=profile_path)
    backend = profile['backend']
    assert Path(backend['source_path']) == (root / 'external/fastlivo2/src').resolve()
    assert Path(backend['config_path']) == (root / 'external/fastlivo2/config/native.yaml').resolve()
    assert Path(backend['required_executables'][0]).is_file()
    assert backend['profile_origin_path'] == str(profile_path.resolve())


def test_source_files_sha256_fallback_passes_without_git(tmp_path):
    profile_path, _ = _profile_tree(tmp_path)
    profile = resolve_backend(profile_path=profile_path, check_sources=True)
    assert profile['backend']['id'] == 'fast_livo2_lio'


def test_config_hash_mismatch_rejected(tmp_path):
    profile_path, _ = _profile_tree(tmp_path)
    document = yaml.safe_load(profile_path.read_text())
    document['backend']['config_sha256'] = '0' * 64
    profile_path.write_text(yaml.safe_dump(document))
    with pytest.raises(ProfileError, match='config_sha256'):
        resolve_backend(profile_path=profile_path)


def test_loop_closure_enabled_rejected(tmp_path):
    profile_path, _ = _profile_tree(tmp_path)
    document = yaml.safe_load(profile_path.read_text())
    document['backend']['loop_closure'] = True
    profile_path.write_text(yaml.safe_dump(document))
    with pytest.raises(ProfileError, match='LIO-only'):
        resolve_backend(profile_path=profile_path)


def test_source_file_hash_mismatch_rejected(tmp_path):
    profile_path, root = _profile_tree(tmp_path)
    (root / 'external/fastlivo2/src/main.cpp').write_text('tampered\n')
    with pytest.raises(ProfileError, match='source file hash mismatch'):
        resolve_backend(profile_path=profile_path)


def test_native_config_theory_mismatch_rejected(tmp_path):
    profile_path, root = _profile_tree(tmp_path)
    config = root / 'external/fastlivo2/config/native.yaml'
    document = yaml.safe_load(config.read_text())
    document['/**']['ros__parameters']['common']['img_en'] = 1
    config.write_text(yaml.safe_dump(document))
    profile = yaml.safe_load(profile_path.read_text())
    profile['backend']['config_sha256'] = hashlib.sha256(config.read_bytes()).hexdigest()
    profile_path.write_text(yaml.safe_dump(profile))
    with pytest.raises(ProfileError, match='img_en'):
        resolve_backend(profile_path=profile_path)


def test_repository_profile_resolves(tmp_path):
    """本仓库 configs/backends/fast_livo2_lio.yaml 在外部依赖就位时必须通过。"""
    repo = Path(__file__).resolve().parents[2]
    profile_path = repo / 'configs' / 'backends' / 'fast_livo2_lio.yaml'
    if not (repo / 'external' / 'fastlivo2' / 'src').exists():
        pytest.skip('external/fastlivo2 overlay missing on this machine')
    profile = resolve_backend(profile_path=profile_path)
    assert profile['backend']['id'] == 'fast_livo2_lio'
