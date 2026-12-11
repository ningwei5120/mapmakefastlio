"""map_package 读写与校验契约（纯 Python，无 ROS）。

从源仓库 `artifacts/agt_mapping_artifacts`（commit 5f5b815）抽取：
- `frontend_package.py` 的写盘器/校验逻辑（verified source map package）
- `artifact_writer.py` 的 `ArtifactWriter` / `write_checksums`

与原实现的差异（均为规格书 §4.1/§9.3 要求）：
- 重投影容差改为尺度相关：`tol = max(5e-6, 4·ulp_f32(max|coord|))`；
- 纯 Python/numpy，不依赖 ROS；
- `verify_map_package` 返回结构化 report（缺文件/校验和不符/位姿语法错均有明确信息）。
"""
from __future__ import annotations

import hashlib
import math
import shutil
from pathlib import Path
from typing import Any, Iterable

import numpy as np
import yaml


BACKEND_IDS = {
    'lio_sam_noloop', 'point_lio', 'fast_livo2_lio',
    'fast_lio2_legacy', 'lio_sam_loop_experimental',
}
BASE_TOLERANCE_M = 5e-6
REQUIRED_ENTRIES = ('map.pcd', 'poses.txt', 'poses_timed.txt', 'patches',
                    'calibration.yaml', 'metadata.yaml', 'manifest.yaml', 'checksums.sha256')


class PackageError(ValueError):
    """Invalid or unverifiable map package."""


def sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def write_checksums(root: Path) -> dict[str, str]:
    """写 checksums.sha256（排除自身与嵌套 optimization/ 子包，避免自校验循环）。"""
    root = Path(root)
    checksums = {}
    for path in sorted(root.rglob('*')):
        if not path.is_file() or path.name == 'checksums.sha256':
            continue
        relative = path.relative_to(root).as_posix()
        if relative.startswith('optimization/'):
            continue
        checksums[relative] = sha256(path)
    (root / 'checksums.sha256').write_text(
        ''.join(f'{digest}  {name}\n' for name, digest in checksums.items()), encoding='utf-8')
    return checksums


def reprojection_tolerance(max_abs_coord: float) -> float:
    """拿尺度相关容差：max(5e-6, 4·ulp_f32(max|coord|))，见规格书 §9.3。"""
    value = float(max_abs_coord)
    if not math.isfinite(value):
        return BASE_TOLERANCE_M
    return max(BASE_TOLERANCE_M, 4.0 * float(np.spacing(np.float32(abs(value)))))


def rotation_from_xyzw(quaternion: Iterable[float]) -> np.ndarray:
    x, y, z, w = (float(value) for value in quaternion)
    norm = math.sqrt(x*x + y*y + z*z + w*w)
    if not math.isfinite(norm) or norm < 1e-9:
        raise PackageError('invalid zero/nonfinite quaternion')
    x, y, z, w = x/norm, y/norm, z/norm, w/norm
    return np.asarray([
        [1 - 2*(y*y + z*z), 2*(x*y - z*w), 2*(x*z + y*w)],
        [2*(x*y + z*w), 1 - 2*(x*x + z*z), 2*(y*z - x*w)],
        [2*(x*z - y*w), 2*(y*z + x*w), 1 - 2*(x*x + y*y)],
    ], dtype='f8')


def write_pcd(path: Path, points: np.ndarray) -> None:
    points = np.asarray(points, dtype='<f4')
    if points.ndim != 2 or points.shape[1] != 4 or not len(points):
        raise PackageError(f'PCD requires nonempty Nx4 XYZI data: {path}')
    if not np.isfinite(points).all():
        raise PackageError(f'PCD contains nonfinite points: {path}')
    path.parent.mkdir(parents=True, exist_ok=True)
    header = (
        '# .PCD v0.7 - Point Cloud Data file format\nVERSION 0.7\n'
        'FIELDS x y z intensity\nSIZE 4 4 4 4\nTYPE F F F F\nCOUNT 1 1 1 1\n'
        f'WIDTH {len(points)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n'
        f'POINTS {len(points)}\nDATA binary\n'
    ).encode('ascii')
    with Path(path).open('xb') as stream:
        stream.write(header)
        np.ascontiguousarray(points).tofile(stream)


def read_pcd(path: Path) -> np.ndarray:
    fields = None
    count = None
    with Path(path).open('rb') as stream:
        for _ in range(64):
            line = stream.readline(4096)
            if not line:
                raise PackageError(f'incomplete PCD header: {path}')
            tokens = line.decode('ascii', errors='replace').strip().split()
            if not tokens or tokens[0].startswith('#'):
                continue
            if tokens[0] == 'FIELDS':
                fields = tokens[1:]
            elif tokens[0] == 'POINTS':
                count = int(tokens[1])
            elif tokens[0] == 'DATA':
                if tokens[1:] != ['binary'] or fields != ['x', 'y', 'z', 'intensity'] or count is None:
                    raise PackageError(f'unsupported PCD layout: {path}')
                payload = stream.read()
                if len(payload) != count * 16 or count < 1:
                    raise PackageError(f'PCD payload does not match its header: {path}')
                points = np.frombuffer(payload, dtype='<f4').reshape(count, 4)
                if not np.isfinite(points).all():
                    raise PackageError(f'PCD contains nonfinite values: {path}')
                return points
    raise PackageError(f'PCD DATA record missing: {path}')


def _hash_files(root: Path, *, exclude: set[str]) -> dict[str, str]:
    return {
        item.relative_to(root).as_posix(): sha256(item)
        for item in sorted(Path(root).rglob('*'))
        if item.is_file() and item.relative_to(root).as_posix() not in exclude
    }


def _pose_line(name: str, record: dict[str, Any], timed: bool) -> str:
    position = [float(v) for v in record['position']]
    qx, qy, qz, qw = [float(v) for v in record['quaternion_xyzw']]
    prefix = name + ' '
    if timed:
        prefix += f"{int(record['stamp_sec'])}.{int(record['stamp_nanosec']):09d} "
    return prefix + ' '.join(f'{v:.12g}' for v in (*position, qw, qx, qy, qz)) + '\n'


def write_map_package(package_root: str | Path, records: list[dict[str, Any]],
                      provenance: dict[str, Any]) -> dict[str, Any]:
    """用同一组 （云, 位姿） 对写出 patches/poses/map.pcd（T_map_body，patch 为 body 系裁剪云）。"""
    root = Path(package_root)
    backend = provenance.get('mapping_backend')
    if not isinstance(backend, dict) or backend.get('id') not in BACKEND_IDS:
        raise PackageError('mapping_backend.id is missing or unsupported')
    required = ('project', 'mode', 'source_commit', 'config_sha256', 'loop_closure',
                'gps_factor', 'external_global_correction')
    if any(key not in backend for key in required):
        raise PackageError('mapping_backend provenance is incomplete')
    for key in ('loop_closure', 'gps_factor', 'external_global_correction'):
        if not isinstance(backend[key], bool):
            raise PackageError(f'mapping_backend.{key} must be an explicit boolean')
    if not isinstance(backend['source_commit'], str) or not backend['source_commit']:
        raise PackageError('mapping_backend.source_commit must be recorded')
    if (not isinstance(backend['config_sha256'], str) or len(backend['config_sha256']) != 64
            or any(c not in '0123456789abcdef' for c in backend['config_sha256'].lower())):
        raise PackageError('mapping_backend.config_sha256 must be a SHA-256 digest')
    if backend['mode'] == 'no_loop' and (backend['loop_closure'] or backend['gps_factor']):
        raise PackageError('no-loop package provenance may not enable loop closure or GPS')
    if provenance.get('reference', {}).get('absolute_ground_truth') is not False:
        raise PackageError('frontend trajectory may not be labelled as absolute ground truth')
    if root.exists() and any(root.iterdir()):
        raise FileExistsError(f'refusing to overwrite map package: {root}')
    if len(records) < 7:
        raise PackageError(f'map package needs at least seven paired keyframes, got {len(records)}')

    root.mkdir(parents=True, exist_ok=True)
    patches = root / 'patches'
    patches.mkdir(exist_ok=True)
    poses, timed_poses, world_clouds = [], [], []
    previous_stamp = -math.inf
    point_count = 0
    for index, record in enumerate(records):
        stamp = int(record['stamp_sec']) + int(record['stamp_nanosec']) * 1e-9
        if stamp <= previous_stamp:
            raise PackageError('frontend keyframe timestamps must be strictly increasing')
        previous_stamp = stamp
        points = np.asarray(record['points_xyzi'], dtype='<f4')
        if points.ndim != 2 or points.shape[1] != 4 or not len(points) or not np.isfinite(points).all():
            raise PackageError(f'keyframe {index} cloud is empty or invalid')
        name = f'{index}.pcd'
        write_pcd(patches / name, points)
        rotation = rotation_from_xyzw(record['quaternion_xyzw'])
        position = np.asarray(record['position'], dtype='f8')
        if position.shape != (3,) or not np.isfinite(position).all():
            raise PackageError(f'keyframe {index} pose position is invalid')
        world = points.copy()
        world[:, :3] = (points[:, :3].astype('f8') @ rotation.T + position).astype('<f4')
        world_clouds.append(world)
        point_count += len(points)
        poses.append(_pose_line(name, record, timed=False))
        timed_poses.append(_pose_line(name, record, timed=True))

    write_pcd(root / 'map.pcd', np.concatenate(world_clouds, axis=0))
    (root / 'poses.txt').write_text(''.join(poses), encoding='ascii')
    (root / 'poses_timed.txt').write_text(''.join(timed_poses), encoding='ascii')
    frames = provenance.get('frames', {})
    source = provenance.get('source', {})
    metadata = {
        'format_version': 1,
        'artifact_kind': 'frontend_mapping_map_package',
        'reference_type': 'FRONTEND_SAME_SESSION_REFERENCE',
        'mapping_backend': backend,
        'source': source,
        'frames': frames,
        'reference': provenance.get('reference', {'same_session': True,
                                                  'absolute_ground_truth': False}),
        'pose_semantics': 'T_map_body',
        'patches_frame': 'body',
        'keyframe_count': len(records),
        'map_point_count': point_count,
        'outputs': {
            'map': 'map.pcd', 'poses': 'poses.txt', 'poses_timed': 'poses_timed.txt',
            'patches_dir': 'patches', 'calibration': 'calibration.yaml',
        },
    }
    calibration = provenance.get('calibration', {'status': 'source backend extrinsic'})
    (root / 'calibration.yaml').write_text(yaml.safe_dump(calibration, sort_keys=True), encoding='utf-8')
    (root / 'metadata.yaml').write_text(yaml.safe_dump(metadata, sort_keys=True), encoding='utf-8')
    payload = _hash_files(root, exclude={'manifest.yaml', 'checksums.sha256'})
    manifest = {
        'schema_version': 1,
        'package_kind': 'mapping_source',
        'mapping_backend': backend,
        'reference': metadata['reference'],
        'source': source,
        'files': payload,
    }
    (root / 'manifest.yaml').write_text(yaml.safe_dump(manifest, sort_keys=True), encoding='utf-8')
    checksums = _hash_files(root, exclude={'checksums.sha256'})
    (root / 'checksums.sha256').write_text(
        ''.join(f'{digest}  {name}\n' for name, digest in checksums.items()), encoding='ascii')
    return verify_map_package(root)


def verify_map_package(package_root: str | Path) -> dict[str, Any]:
    """校验 map_package：文件齐全、校验和、位姿语法、map=patch+pose 重投影一致。"""
    source_root = Path(package_root)
    if not source_root.is_dir():
        raise PackageError(f'map package directory missing: {source_root}')
    if source_root.is_symlink():
        raise PackageError('map package root may not be a symbolic link')
    root = source_root.resolve(strict=True)
    missing = [name for name in REQUIRED_ENTRIES if not (root / name).exists()]
    if missing:
        raise PackageError(f'map package is missing required entries: {missing}')
    try:
        metadata = yaml.safe_load((root / 'metadata.yaml').read_text(encoding='utf-8'))
        manifest = yaml.safe_load((root / 'manifest.yaml').read_text(encoding='utf-8'))
    except yaml.YAMLError as exc:
        raise PackageError(f'metadata/manifest YAML invalid: {exc}') from exc
    if not isinstance(metadata, dict) or not isinstance(manifest, dict):
        raise PackageError('metadata and manifest must be YAML mappings')
    backend = metadata.get('mapping_backend')
    if not isinstance(backend, dict) or backend.get('id') not in BACKEND_IDS:
        raise PackageError('metadata has no supported mapping_backend identity')
    if manifest.get('mapping_backend') != backend:
        raise PackageError('manifest and metadata backend identities differ')
    reference = metadata.get('reference', {})
    if (reference.get('same_session') is not True or
            reference.get('absolute_ground_truth') is not False or
            manifest.get('reference') != reference):
        raise PackageError('reference metadata must be same-session and non-ground-truth')

    indexed: dict[str, str] = {}
    for line in (root / 'checksums.sha256').read_text(encoding='ascii').splitlines():
        pair = line.split('  ', 1)
        if len(pair) != 2 or len(pair[0]) != 64:
            raise PackageError(f'malformed checksum row: {line!r}')
        digest, name = pair
        path = Path(name)
        if path.is_absolute() or '..' in path.parts or name in indexed:
            raise PackageError(f'unsafe or repeated checksum path: {name}')
        target = root / path
        if target.is_symlink() or not target.is_file() or sha256(target) != digest:
            raise PackageError(f'checksum mismatch or missing file: {name}')
        indexed[name] = digest
    actual = {name: digest for name, digest in
              _hash_files(root, exclude={'checksums.sha256'}).items()
              if not name.startswith('optimization/')}
    if set(indexed) != set(actual):
        raise PackageError('checksum file does not cover the package exactly once')
    files = manifest.get('files', {})
    if set(files) != set(actual) - {'manifest.yaml'}:
        raise PackageError('manifest file list does not cover package payload exactly once')
    if any(indexed.get(name) != digest for name, digest in files.items()):
        raise PackageError('manifest payload checksum mismatch')

    timed = (root / 'poses_timed.txt').read_text(encoding='ascii').splitlines()
    plain = (root / 'poses.txt').read_text(encoding='ascii').splitlines()
    if len(timed) < 7 or len(timed) != len(plain) or len(timed) != metadata.get('keyframe_count'):
        raise PackageError('map package has invalid pose/keyframe count')
    map_points = read_pcd(root / 'map.pcd')
    tolerance = reprojection_tolerance(float(np.abs(map_points[:, :3]).max()))
    cursor = 0
    prev_stamp = -math.inf
    names: set[str] = set()
    for index, (timed_line, plain_line) in enumerate(zip(timed, plain)):
        tokens = timed_line.split()
        old = plain_line.split()
        if len(tokens) != 9 or len(old) != 8 or tokens[0] != old[0]:
            raise PackageError(f'pose format mismatch at keyframe {index}')
        patch_name = tokens[0]
        if Path(patch_name).name != patch_name or not patch_name.endswith('.pcd') or patch_name in names:
            raise PackageError(f'unsafe or duplicate patch reference: {patch_name}')
        names.add(patch_name)
        try:
            values = np.asarray([float(value) for value in tokens[1:]], dtype='f8')
        except ValueError as exc:
            raise PackageError(f'malformed pose value at keyframe {index}: {timed_line!r}') from exc
        if not np.isfinite(values).all():
            raise PackageError(f'nonfinite pose at keyframe {index}')
        stamp = values[0]
        if stamp <= prev_stamp:
            raise PackageError('pose timestamps are not strictly increasing')
        prev_stamp = stamp
        if not np.allclose(np.asarray([float(v) for v in old[1:]], dtype='f8'),
                           values[1:], rtol=0.0, atol=1e-10):
            raise PackageError(f'poses.txt and poses_timed.txt differ at keyframe {index}')
        patch_path = root / 'patches' / patch_name
        if patch_path.is_symlink() or not patch_path.is_file():
            raise PackageError(f'missing/unsafe patch: {patch_name}')
        patch = read_pcd(patch_path)
        qw, qx, qy, qz = values[4:8]
        quat_norm = float(np.linalg.norm([qx, qy, qz, qw]))
        if abs(quat_norm - 1.0) > 1e-3:
            raise PackageError(f'invalid quaternion at keyframe {index}')
        expected = patch[:, :3].astype('f8') @ rotation_from_xyzw([qx, qy, qz, qw]).T + values[1:4]
        next_cursor = cursor + len(patch)
        if next_cursor > len(map_points):
            raise PackageError('map has fewer points than its patches')
        if not np.allclose(map_points[cursor:next_cursor, :3], expected.astype('<f4'),
                           rtol=0.0, atol=tolerance):
            raise PackageError(f'map/patch/pose geometry differs by more than {tolerance:.2e} m '
                               f'at keyframe {index}')
        if not np.array_equal(map_points[cursor:next_cursor, 3], patch[:, 3]):
            raise PackageError(f'map/patch intensity differs at keyframe {index}')
        cursor = next_cursor
    if cursor != len(map_points) or len(map_points) != metadata.get('map_point_count'):
        raise PackageError('map point count differs from patched pose sequence')
    if {path.name for path in (root / 'patches').iterdir()} != names:
        raise PackageError('patch directory and pose references differ')
    return {'status': 'PASS', 'backend_id': backend['id'], 'keyframes': len(timed),
            'map_points': cursor, 'map_frame': metadata.get('frames', {}).get('map'),
            'tolerance_m': tolerance}


EMPTY_PCD = """# .PCD v0.7 - Point Cloud Data file format
VERSION 0.7
FIELDS x y z intensity
SIZE 4 4 4 4
TYPE F F F F
COUNT 1 1 1 1
WIDTH 0
HEIGHT 1
VIEWPOINT 0 0 0 1 0 0 0
POINTS 0
DATA ascii
"""


class ArtifactWriter:
    """Mapping Artifact v0.1 写盘器（无 ROS 依赖；与源仓库写盘格式一致）。"""

    def __init__(self, output_dir: str | Path):
        self.root = Path(output_dir) / 'map_package'

    def write(self, keyframes: Iterable[dict[str, Any]], map_pose: dict[str, Any] | None,
              backend_status: str, calibration: dict[str, Any] | None = None) -> Path:
        if self.root.exists() and any(self.root.iterdir()):
            raise FileExistsError(f'artifact destination is not empty: {self.root}')
        patches = self.root / 'patches'
        patches.mkdir(parents=True, exist_ok=True)
        records = list(keyframes)
        (self.root / 'map.pcd').write_text(EMPTY_PCD, encoding='utf-8')
        pose_lines, timed_lines = [], []
        for index, record in enumerate(records):
            name = f'{index}.pcd'
            (patches / name).write_text(EMPTY_PCD, encoding='utf-8')
            p = record['position']
            q = record['orientation']
            stamp = record['stamp']
            pose_lines.append(f"{name} {p['x']} {p['y']} {p['z']} {q['w']} {q['x']} {q['y']} {q['z']}\n")
            timed_lines.append(
                f"{name} {stamp['sec']}.{stamp['nanosec']:09d} {p['x']} {p['y']} {p['z']} "
                f"{q['w']} {q['x']} {q['y']} {q['z']}\n")
        (self.root / 'poses.txt').write_text(''.join(pose_lines), encoding='utf-8')
        (self.root / 'poses_timed.txt').write_text(''.join(timed_lines), encoding='utf-8')
        calibration_data = calibration or {'format_version': 1, 'calibration_status': 'unavailable'}
        (self.root / 'calibration.yaml').write_text(yaml.safe_dump(calibration_data, sort_keys=True), encoding='utf-8')
        metadata = {
            'format_version': 1,
            'artifact_kind': 'mapping_artifact',
            'backend_status': {'state': backend_status, 'optimized': False},
            'pose_semantics': {'frontend_pose': 'T_local_mapping_body; input odometry before optimization'},
            'exported_map_pose': map_pose,
            'dense_map': {'available': False, 'reason': 'backend contract does not provide fused clouds'},
            'patches': {'available': False, 'reason': 'backend contract does not provide keyframe clouds'},
            'keyframe_count': len(records),
            'outputs': {'map': 'map.pcd', 'patches_dir': 'patches', 'poses': 'poses.txt',
                        'poses_timed': 'poses_timed.txt', 'calibration': 'calibration.yaml'},
        }
        (self.root / 'metadata.yaml').write_text(yaml.safe_dump(metadata, sort_keys=True), encoding='utf-8')
        checksums = write_checksums(self.root)
        manifest = {'format_version': 1, 'artifact_root': 'map_package', 'checksums': checksums}
        (self.root / 'manifest.yaml').write_text(yaml.safe_dump(manifest, sort_keys=True), encoding='utf-8')
        write_checksums(self.root)
        return self.root

    def write_optimized_pgo(self, source: str | Path,
                            calibration: dict[str, Any] | None = None) -> Path:
        source = Path(source)
        if self.root.exists() and any(self.root.iterdir()):
            raise FileExistsError(f'artifact destination is not empty: {self.root}')
        self.root.mkdir(parents=True, exist_ok=True)
        for name in ('map.pcd', 'poses.txt', 'poses_timed.txt'):
            shutil.copy2(source / name, self.root / name)
        shutil.copytree(source / 'patches', self.root / 'patches')
        calibration_data = calibration or {'format_version': 1, 'calibration_status': 'unavailable'}
        (self.root / 'calibration.yaml').write_text(yaml.safe_dump(calibration_data, sort_keys=True), encoding='utf-8')
        metadata = {'format_version': 1, 'artifact_kind': 'mapping_artifact',
                    'backend': 'PGO', 'backend_status': {'optimized': True},
                    'pose_semantics': {'optimized_map_pose': 'T_map_mapping_body; external PGO optimized output'},
                    'dense_map': {'available': True, 'source': str(source)}}
        (self.root / 'metadata.yaml').write_text(yaml.safe_dump(metadata, sort_keys=True), encoding='utf-8')
        checksums = write_checksums(self.root)
        (self.root / 'manifest.yaml').write_text(
            yaml.safe_dump({'format_version': 1, 'checksums': checksums}, sort_keys=True), encoding='utf-8')
        write_checksums(self.root)
        return self.root
