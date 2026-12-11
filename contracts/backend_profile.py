"""backend profile 契约（规格书 §4.2）。

从源仓库 `bringup/agt_mapping_bringup/backend_registry.py`（commit 5f5b815）重构：
- 所有依赖路径（source_path/config_path/setup_path/required_executables/
  source_files_sha256）一律相对 profile 文件所在目录解析；
- 无 git 历史时允许 `source_files_sha256` 兜底（保留源行为）；
- 校验器逐项检查，报错信息含字段名。
"""
from __future__ import annotations

import hashlib
import os
from pathlib import Path
from typing import Any

import yaml


BACKEND_IDS = frozenset({
    'lio_sam_noloop',
    'point_lio',
    'fast_livo2_lio',
    'fast_lio2_legacy',
    'lio_sam_loop_experimental',
})
DEFAULT_BACKEND_ID = 'fast_livo2_lio'
REPO_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_PROFILE_DIR = REPO_ROOT / 'configs' / 'backends'

RELATIVE_PATH_FIELDS = ('source_path', 'config_path', 'setup_path')


class ProfileError(ValueError):
    """backend profile 缺失/不合法/provenance 不符。"""


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(block)
    return digest.hexdigest()


def load_profile_document(path: str | Path) -> tuple[dict[str, Any], bytes, Path]:
    path = Path(path).expanduser().resolve()
    try:
        raw = path.read_bytes()
    except OSError as exc:
        raise ProfileError(f'cannot read backend profile {path}: {exc}') from exc
    try:
        document = yaml.safe_load(raw)
    except yaml.YAMLError as exc:
        raise ProfileError(f'backend profile is not valid YAML: {path}: {exc}') from exc
    if not isinstance(document, dict):
        raise ProfileError(f'backend profile must be a mapping: {path}')
    return document, raw, path


def validate_profile(profile: dict[str, Any], expected_id: str) -> dict[str, Any]:
    """逐字段校验 profile 结构；不解析任何路径（见 verify_profile_provenance）。"""
    backend = profile.get('backend')
    sensor = profile.get('sensor')
    mapping = profile.get('mapping')
    if not all(isinstance(value, dict) for value in (backend, sensor, mapping)):
        raise ProfileError('profile requires backend, sensor, and mapping mappings')
    if expected_id not in BACKEND_IDS:
        raise ProfileError(f'backend.unsupported: {expected_id}')
    if backend.get('id') != expected_id:
        raise ProfileError(
            f'profile identity mismatch: expected {expected_id}, got {backend.get("id")!r}')
    required_backend = (
        'implementation', 'project', 'mode', 'source_commit', 'input_format',
        'loop_closure', 'gps_factor', 'external_global_correction',
        'output_odom_topic', 'output_cloud_topic', 'output_path_topic',
        'output_cloud_frame_mode', 'source_path', 'config_path', 'config_sha256',
        'required_executables',
    )
    missing = [key for key in required_backend if key not in backend]
    if missing:
        raise ProfileError(f'{expected_id} profile missing backend fields: {missing}')
    input_format = backend['input_format']
    if not isinstance(input_format, dict):
        raise ProfileError('backend.input_format must be a mapping')
    for key in ('lidar', 'lidar_time_field', 'lidar_time_unit', 'imu',
                'imu_acceleration_unit', 'deskew'):
        if not input_format.get(key):
            raise ProfileError(f'backend.input_format missing field: {key}')
    for key in ('lidar_topic', 'imu_topic', 'lidar_frame', 'imu_frame', 'body_frame',
                'T_body_lidar_translation_m', 'T_body_lidar_quaternion_xyzw',
                'imu_acceleration_unit'):
        if key not in sensor or sensor.get(key) in (None, ''):
            raise ProfileError(f'{expected_id} profile missing sensor.{key}')
    for key in ('map_frame', 'keyframe_distance_m', 'keyframe_rotation_deg'):
        if mapping.get(key) in (None, ''):
            raise ProfileError(f'{expected_id} profile missing mapping.{key}')
    for key in ('loop_closure', 'gps_factor', 'external_global_correction'):
        if not isinstance(backend.get(key), bool):
            raise ProfileError(f'backend.{key} must be an explicit boolean')
    mode = backend['mode']
    if mode == 'no_loop' and (backend['loop_closure'] or backend['gps_factor']
                              or backend['external_global_correction']):
        raise ProfileError('no-loop profile enables loop, GPS, or global correction')
    if expected_id == 'lio_sam_noloop' and mode != 'no_loop':
        raise ProfileError('lio_sam_noloop cannot select a loop-enabled mode')
    if expected_id == 'fast_livo2_lio':
        if mode != 'lio_only' or backend['loop_closure'] or backend['gps_factor'] \
                or backend['external_global_correction']:
            raise ProfileError(
                'fast_livo2_lio must be LIO-only with loop, GPS, and external correction disabled '
                '(backend.mode/loop_closure/gps_factor/external_global_correction)')
    if expected_id in {'lio_sam_noloop', 'point_lio', 'fast_livo2_lio'} \
            and backend.get('experimental') is True:
        raise ProfileError(f'{expected_id} must not be silently reclassified as experimental')
    if expected_id == 'lio_sam_loop_experimental':
        if mode != 'loop_experimental' or backend['loop_closure'] is not True:
            raise ProfileError('experimental loop profile must explicitly enable loop closure')
        if backend.get('experimental') is not True:
            raise ProfileError('loop profile must be explicitly marked experimental')
    if expected_id == 'fast_lio2_legacy' and backend.get('experimental') is not True:
        raise ProfileError('FAST-LIO2 legacy profile must be marked experimental')
    if expected_id == 'fast_lio2_legacy' and backend.get('status') != 'experimental_legacy':
        raise ProfileError('FAST-LIO2 legacy status must remain experimental_legacy')
    if backend.get('output_cloud_frame_mode') not in {'body', 'lidar', 'frontend'}:
        raise ProfileError('backend.output_cloud_frame_mode must be body, lidar, or frontend')
    if not backend.get('source_path') or not backend.get('config_path'):
        raise ProfileError('profile must identify backend.source_path and backend.config_path')
    digest = backend.get('config_sha256')
    if not isinstance(digest, str) or len(digest) != 64 \
            or any(c not in '0123456789abcdef' for c in digest.lower()):
        raise ProfileError('backend.config_sha256 must be a SHA-256 hex digest')
    executables = backend.get('required_executables')
    if not isinstance(executables, list) or not executables:
        raise ProfileError('backend.required_executables must list at least one executable')
    source_files = backend.get('source_files_sha256', {})
    if not isinstance(source_files, dict):
        raise ProfileError('backend.source_files_sha256 must be a path-to-hash mapping')
    return profile


def resolve_profile_paths(profile: dict[str, Any], profile_path: Path) -> dict[str, Any]:
    """把 profile 内全部相对路径解析为绝对路径（基准 = profile 文件所在目录）。"""
    backend = profile['backend']
    base = Path(profile_path).expanduser().resolve().parent
    for key in RELATIVE_PATH_FIELDS:
        value = backend.get(key)
        if value:
            backend[key] = str((base / Path(str(value)).expanduser()).resolve())
    backend['required_executables'] = [
        str((base / Path(str(item)).expanduser()).resolve())
        for item in backend.get('required_executables', [])
    ]
    if isinstance(backend.get('source_files_sha256'), dict):
        backend['source_files_sha256'] = {
            str((base / Path(str(item)).expanduser()).resolve()): value
            for item, value in backend['source_files_sha256'].items()
        }
    backend['profile_origin_path'] = str(Path(profile_path).expanduser().resolve())
    return profile


def verify_profile_provenance(profile: dict[str, Any]) -> None:
    """校验本地来源与哈希（已解析为绝对路径）。git 缺失时依赖 source_files_sha256。"""
    backend = profile['backend']
    source = Path(str(backend.get('source_path', ''))).expanduser()
    if not source.is_dir():
        raise ProfileError(f'backend.source_path is missing or not a directory: {source}')
    config = Path(str(backend.get('config_path', ''))).expanduser()
    expected_hash = backend.get('config_sha256')
    if not config.is_file():
        raise ProfileError(f'backend.config_path is missing: {config}')
    if not isinstance(expected_hash, str) or sha256_file(config) != expected_hash:
        raise ProfileError(f'backend.config_sha256 mismatch for {config}')
    if backend['id'] == 'fast_livo2_lio':
        from .native_config import validate_native_config
        validate_native_config(config.read_bytes(), profile)
    for executable_value in backend.get('required_executables', []):
        executable = Path(executable_value).expanduser()
        if not executable.is_file() or not os.access(executable, os.X_OK):
            raise ProfileError(f'backend executable is missing or not executable: {executable}')
    if backend.get('setup_path'):
        setup = Path(backend['setup_path'])
        if not setup.is_file():
            raise ProfileError(f'backend.setup_path is missing: {setup}')
    source_files = backend.get('source_files_sha256', {})
    for source_file_value, expected_digest in source_files.items():
        source_file = Path(source_file_value).expanduser()
        if not source_file.is_file() or sha256_file(source_file) != expected_digest:
            raise ProfileError(f'backend source file hash mismatch: {source_file}')
    repo = source
    while repo != repo.parent and not (repo / '.git').exists():
        repo = repo.parent
    if not (repo / '.git').exists() and not source_files:
        raise ProfileError(
            'backend source revision cannot be verified: provide a Git checkout '
            'or backend.source_files_sha256')


def resolve_backend(backend_id: str | None = None, *,
                    profile_path: str | Path | None = None,
                    profile_dir: str | Path = DEFAULT_PROFILE_DIR,
                    check_sources: bool = True,
                    allow_experimental_backend: bool = False) -> dict[str, Any]:
    """加载并校验一个 profile；默认 fast_livo2_lio（相对路径模板见 configs/backends/）。"""
    backend_id = str(backend_id).strip() if backend_id else DEFAULT_BACKEND_ID
    if backend_id == 'fast_lio2_legacy':
        raise ProfileError('FAST-LIO2 legacy is disabled by the mapping backend policy')
    if backend_id not in BACKEND_IDS:
        raise ProfileError(f'backend.unsupported: {backend_id}')
    if profile_path:
        selected_path = Path(profile_path).expanduser().resolve()
    else:
        selected_path = (Path(profile_dir) / f'{backend_id}.yaml').resolve()
    document, raw, selected_path = load_profile_document(selected_path)
    profile = validate_profile(document, backend_id)
    resolve_profile_paths(profile, selected_path)
    backend = profile['backend']
    backend['profile_origin_sha256'] = hashlib.sha256(raw).hexdigest()
    if backend.get('experimental') is True and not allow_experimental_backend:
        raise ProfileError(
            f'{backend_id} is experimental/legacy; set allow_experimental_backend explicitly')
    if check_sources:
        verify_profile_provenance(profile)
    return profile
