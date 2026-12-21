"""启动配置冻结/快照（规格书 §4.3 config / 源 backend_snapshot.py，commit 5f5b815）。

会话 provenance 写入 source-package calibration：原生平移为米，旋转为行主序
T_imu_lidar；所支持的 body 为 IMU 系而非底盘系。
"""
from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import hashlib
from pathlib import Path

import yaml

from contracts.backend_profile import ProfileError, validate_profile
from contracts.native_config import validate_native_config


def digest(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


@dataclass(frozen=True)
class BackendSnapshot:
    profile_path: Path
    config_path: Path
    profile_bytes: bytes
    config_bytes: bytes

    @property
    def profile(self):
        return yaml.safe_load(self.profile_bytes)

    @property
    def profile_sha256(self):
        return digest(self.profile_bytes)

    def write(self):
        self.profile_path.parent.mkdir(exist_ok=False)
        for path, data in ((self.config_path, self.config_bytes),
                           (self.profile_path, self.profile_bytes)):
            with path.open('xb') as stream:
                stream.write(data)
            path.chmod(0o444)

    def verify_files(self):
        for path, expected in ((self.profile_path, self.profile_bytes),
                               (self.config_path, self.config_bytes)):
            if path.is_symlink() or path.read_bytes() != expected:
                raise ProfileError(f'startup backend snapshot changed: {path}')

    def calibration_provenance(self):
        self.verify_files()
        sensor = self.profile['sensor']
        return {
            'status': 'explicit profile extrinsic; no measurement accuracy inferred',
            'T_body_lidar_translation_m': sensor['T_body_lidar_translation_m'],
            'T_body_lidar_quaternion_xyzw': sensor['T_body_lidar_quaternion_xyzw'],
            'native_config_snapshot': {'sha256': digest(self.config_bytes),
                                       'yaml': self.config_bytes.decode('utf-8')},
            'backend_profile_snapshot': {'sha256': self.profile_sha256,
                                         'yaml': self.profile_bytes.decode('utf-8')},
        }


def prepare_backend_snapshot(profile, output, *, lidar_topic, imu_topic, use_sim_time):
    """内存中准备；会话输出已保留后再写盘。"""
    profile = deepcopy(profile)
    validate_profile(profile, 'fast_livo2_lio')
    backend, sensor = profile['backend'], profile['sensor']
    source_path = Path(backend['config_path']).expanduser().resolve()
    original = source_path.read_bytes()
    if digest(original) != backend.get('config_sha256'):
        raise ProfileError(f'backend config changed before startup: {source_path}')
    document = validate_native_config(original, profile)
    parameters = document['/**']['ros__parameters']
    parameters['common']['lid_topic'] = lidar_topic
    parameters['common']['imu_topic'] = imu_topic
    parameters['use_sim_time'] = bool(use_sim_time)
    # 原生 frames 与 profile 保持一致：FAST-LIVO2 用它们广播 TF（world→body）
    # 并给 odom/点云打 frame_id；不一致会让 RViz 找不到 body/lidar 帧。
    frames = parameters.setdefault('frames', {})
    if not isinstance(frames, dict):
        raise ProfileError('native config frames section must be a mapping')
    frames['world_frame'] = str(profile['mapping']['map_frame'])
    frames['body_frame'] = str(sensor['body_frame'])
    frames['lidar_frame'] = str(sensor['lidar_frame'])
    # ROS 参数数组与适配器标量均为 double；统一数值拼写，不变换几何。
    for key in ('extrinsic_T', 'extrinsic_R'):
        parameters['extrin_calib'][key] = [float(value) for value in parameters['extrin_calib'][key]]
    for key in ('T_body_lidar_translation_m', 'T_body_lidar_quaternion_xyzw'):
        sensor[key] = [float(value) for value in sensor[key]]
    config_bytes = yaml.safe_dump(document, sort_keys=True).encode('utf-8')
    destination = Path(output).resolve() / 'backend_snapshot'
    config_path, profile_path = destination / 'native.yaml', destination / 'profile.yaml'
    backend.update(config_origin_path=str(source_path), config_origin_sha256=digest(original),
                   config_path=str(config_path), config_sha256=digest(config_bytes),
                   startup_config_frozen=True)
    sensor.update(lidar_topic=lidar_topic, imu_topic=imu_topic, backend_imu_topic=imu_topic)
    profile_bytes = yaml.safe_dump(profile, sort_keys=True).encode('utf-8')
    return BackendSnapshot(profile_path, config_path, profile_bytes, config_bytes)


def load_backend_snapshot(profile_path, expected_profile_sha256):
    """导出器要求 launch 钉死的 digest；绝不重新读取挂载输入。"""
    profile_path = Path(profile_path).resolve()
    profile_bytes = profile_path.read_bytes()
    if not expected_profile_sha256 or digest(profile_bytes) != expected_profile_sha256:
        raise ProfileError('startup profile snapshot hash mismatch')
    profile = yaml.safe_load(profile_bytes)
    validate_profile(profile, 'fast_livo2_lio')
    backend = profile['backend']
    config_path = Path(backend['config_path'])
    if backend.get('startup_config_frozen') is not True \
            or config_path != profile_path.parent / 'native.yaml':
        raise ProfileError('export requires the startup-frozen native config beside its profile')
    config_bytes = config_path.read_bytes()
    if digest(config_bytes) != backend['config_sha256']:
        raise ProfileError('startup native config snapshot hash mismatch')
    document = validate_native_config(config_bytes, profile)
    common = document['/**']['ros__parameters']['common']
    if (common['lid_topic'], common['imu_topic']) != (
            profile['sensor']['lidar_topic'], profile['sensor']['imu_topic']):
        raise ProfileError('snapshot native input topics disagree with profile')
    snapshot = BackendSnapshot(profile_path, config_path, profile_bytes, config_bytes)
    snapshot.verify_files()
    return snapshot
