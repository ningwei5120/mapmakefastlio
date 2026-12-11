"""合成 map_package 构造器（规格书 §8.3）：130 关键帧、房间四壁+地面、圆形轨迹。

patch 为 body(雷达)系裁剪点云，poses.txt 为 8 token；map.pcd 由写盘器按同一
pose 拼接（float32），重投影一致性由 contracts.verify_map_package 保证。
"""
from __future__ import annotations

import math
from pathlib import Path

import numpy as np

from contracts.map_package import verify_map_package, write_map_package


def _yaw_quaternion_xyzw(yaw: float) -> list[float]:
    return [0.0, 0.0, math.sin(yaw / 2.0), math.cos(yaw / 2.0)]


def room_world_points() -> np.ndarray:
    """10 m x 10 m 房间：四面墙 + 地面（XYZI，intensity 固定 100）。"""
    rng = np.random.default_rng(7)
    half = 5.0
    n_per_wall = 6000
    walls = []
    for fixed_axis, sign in ((0, 1.0), (0, -1.0), (1, 1.0), (1, -1.0)):
        grid = rng.uniform(-half, half, size=(n_per_wall, 3))
        grid[:, fixed_axis] = sign * half
        grid[:, 2] = rng.uniform(0.0, 3.0, size=n_per_wall)
        walls.append(grid)
    floor = rng.uniform(-half, half, size=(n_per_wall, 3))
    floor[:, 2] = 0.0
    walls.append(floor)
    points = np.concatenate(walls, axis=0)
    intensity = np.full((len(points), 1), 100.0)
    return np.concatenate([points, intensity], axis=1).astype('<f4')


def build_synthetic_package(root: str | Path, keyframes: int = 130,
                            radius: float = 3.0) -> Path:
    """圆形轨迹 + 逐帧 body 系裁剪；返回写入并自校验后的 map_package 路径。"""
    root = Path(root)
    package = root / 'map_package'
    world = room_world_points()
    records = []
    for index in range(keyframes):
        angle = 2.0 * math.pi * index / keyframes
        position = np.asarray([radius * math.cos(angle), radius * math.sin(angle), 1.0])
        quaternion = _yaw_quaternion_xyzw(angle)
        x, y, z, w = quaternion
        rotation = np.asarray([
            [1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
            [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
            [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)],
        ])
        local = (world[:, :3].astype('f8') - position) @ rotation
        keep = (np.abs(local).max(axis=1) < 7.0)
        patch = world[keep].copy()
        patch[:, :3] = local[keep].astype('<f4')
        stamp_sec = 1790000000 + index // 10
        stamp_nanosec = (index % 10) * 100_000_000
        records.append({
            'stamp_sec': stamp_sec,
            'stamp_nanosec': stamp_nanosec,
            'position': position,
            'quaternion_xyzw': quaternion,
            'points_xyzi': patch,
        })
    provenance = {
        'mapping_backend': {
            'id': 'fast_livo2_lio',
            'implementation': 'fast_livo2',
            'project': 'FAST-LIVO2',
            'mode': 'lio_only',
            'source_commit': '5f5b815',
            'config_sha256': '0' * 64,
            'loop_closure': False,
            'gps_factor': False,
            'external_global_correction': False,
        },
        'source': {'synthetic': True},
        'frames': {'map': 'camera_init', 'body': 'livox_imu',
                   'lidar': 'lidar_link', 'imu': 'livox_imu'},
        'calibration': {'calibration_status': 'unavailable'},
        'reference': {'same_session': True, 'absolute_ground_truth': False,
                      'source': 'synthetic_test_fixture'},
    }
    write_map_package(package, records, provenance)
    verify_map_package(package)
    return package


if __name__ == '__main__':
    import sys
    target = build_synthetic_package(sys.argv[1] if len(sys.argv) > 1 else '/tmp/synth')
    print(f'synthetic map_package written: {target}')
