"""FAST-LIVO2 原生配置校验（规格书 §4.2）。

从源仓库 `bringup/agt_mapping_bringup/backend_snapshot.py`（commit 5f5b815）的
`validate_native_config` 原样抽取，异常类型改为 `ProfileError`。
"""
from __future__ import annotations

import numpy as np
import yaml

from .backend_profile import ProfileError


def _vector(value, size, name):
    if not isinstance(value, list) or any(
            isinstance(item, bool) or not isinstance(item, (int, float)) for item in value):
        raise ProfileError(f'{name} must be a numeric YAML array')
    try:
        vector = np.asarray(value, dtype=float)
    except (TypeError, ValueError) as exc:
        raise ProfileError(f'{name} must be a finite numeric vector') from exc
    if vector.shape != (size,) or not np.isfinite(vector).all():
        raise ProfileError(f'{name} must have {size} finite values')
    return vector


def validate_native_config(data: bytes, profile: dict):
    """检查原生节点与实际消费的字节和 profile 一致（顶层仅 /** 作用域）。"""
    try:
        document = yaml.safe_load(data)
        if not isinstance(document, dict) or set(document) != {'/**'}:
            raise ValueError(
                'only the /** ROS parameter scope is supported; '
                'node-specific overrides are ambiguous')
        parameters = document['/**']['ros__parameters']
        common = parameters['common']
        imu = parameters['imu']
        extrinsic = parameters['extrin_calib']
        if not all(isinstance(v, dict) for v in (parameters, common, imu, extrinsic)):
            raise ValueError('parameter groups must be mappings')
        if any('.' in key for key in parameters):
            raise ValueError('flat dotted parameter overrides are ambiguous; use nested groups')
    except (KeyError, TypeError, ValueError, yaml.YAMLError) as exc:
        raise ProfileError(f'cannot inspect FAST-LIVO2 LIO-only config: {exc}') from exc
    if (type(common.get('img_en')) is not int or common['img_en'] != 0
            or type(common.get('lidar_en')) is not int or common['lidar_en'] != 1
            or imu.get('imu_en') is not True):
        raise ProfileError(
            'FAST-LIVO2 requires common.img_en=0, common.lidar_en=1 and imu.imu_en=true')
    sensor = profile['sensor']
    backend = profile['backend']
    expected_outputs = {
        'output_odom_topic': '/aft_mapped_to_init',
        'output_cloud_topic': '/cloud_registered_lidar',
        'output_path_topic': '/path',
        'output_cloud_frame_mode': 'lidar',
    }
    for key, value in expected_outputs.items():
        if backend.get(key) != value:
            raise ProfileError(
                f'FAST-LIVO2 backend.{key} must be {value!r} per the native output contract')
    if profile['mapping']['map_frame'] != 'camera_init':
        raise ProfileError(
            'FAST-LIVO2 native map frame is camera_init; frame remapping is not implemented')
    if sensor['body_frame'] != sensor['imu_frame']:
        raise ProfileError(
            'FAST-LIVO2 body_frame must be the IMU frame; a chassis transform is not inferred')
    if sensor.get('imu_acceleration_unit') != 'g':
        raise ProfileError('this FAST-LIVO2 input contract requires native IMU acceleration in g')
    input_format = backend['input_format']
    if not isinstance(input_format, dict) \
            or input_format.get('imu_acceleration_unit') != 'g_native_benchmark_input':
        raise ProfileError(
            'FAST-LIVO2 backend.input_format.imu_acceleration_unit must remain '
            'g_native_benchmark_input')
    translation = _vector(extrinsic.get('extrinsic_T'), 3, 'extrin_calib.extrinsic_T (metres)')
    rotation = _vector(extrinsic.get('extrinsic_R'), 9, 'extrin_calib.extrinsic_R').reshape(3, 3)
    if not np.allclose(rotation.T @ rotation, np.eye(3), atol=1e-6, rtol=0) \
            or not np.isclose(np.linalg.det(rotation), 1.0, atol=1e-6, rtol=0):
        raise ProfileError('native extrinsic_R must be a proper rotation matrix')
    expected_t = _vector(sensor.get('T_body_lidar_translation_m'), 3,
                         'sensor.T_body_lidar_translation_m')
    q = _vector(sensor.get('T_body_lidar_quaternion_xyzw'), 4,
                'sensor.T_body_lidar_quaternion_xyzw')
    if not np.isclose(np.linalg.norm(q), 1.0, atol=1e-6, rtol=0):
        raise ProfileError('sensor.T_body_lidar_quaternion_xyzw must have unit norm')
    x, y, z, w = q
    expected_r = np.array([
        [1-2*(y*y+z*z), 2*(x*y-z*w), 2*(x*z+y*w)],
        [2*(x*y+z*w), 1-2*(x*x+z*z), 2*(y*z-x*w)],
        [2*(x*z-y*w), 2*(y*z+x*w), 1-2*(x*x+y*y)],
    ])
    if not np.allclose(translation, expected_t, atol=1e-9, rtol=0) or not np.allclose(
            rotation, expected_r, atol=1e-6, rtol=0):
        raise ProfileError(
            'native extrin_calib.extrinsic_T/R disagree with profile sensor.T_body_lidar '
            '(metres, lidar-to-IMU)')
    return document
