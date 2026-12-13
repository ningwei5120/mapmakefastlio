"""Read-only rosbag and output validation; deliberately independent of ROS."""
from dataclasses import dataclass, replace
import math
import os
from pathlib import Path
import re


class PreflightError(ValueError):
    """An actionable input/environment error, before starting any ROS node."""


@dataclass(frozen=True)
class BagInfo:
    path: Path
    lidar_topic: str
    imu_topic: str
    duration_seconds: float
    message_count: int
    storage_identifier: str
    source_mode: str = 'custom_lio'   # 'custom_lio' (CustomMsg+Imu) or 'lio_odom' (PointCloud2+Odometry)
    dataset_manifest: str = ''        # 数据集描述目录里的 manifest.yaml（空 = 直接输入 rosbag2 目录）


def validate_number(value, name, *, allow_zero=False):
    try:
        number = float(value)
    except (ValueError, TypeError) as exc:
        raise PreflightError(f'{name} must be a finite number: {value}') from exc
    if not math.isfinite(number) or number < 0 or (number == 0 and not allow_zero):
        comparison = 'non-negative' if allow_zero else 'positive'
        raise PreflightError(f'{name} must be finite and {comparison}: {value}')
    return number


def parse_bool(value):
    if isinstance(value, bool):
        return value
    if str(value).lower() not in ('true', 'false'):
        raise PreflightError(f'Expected true or false, got: {value}')
    return str(value).lower() == 'true'


def _load_metadata(path):
    try:
        import yaml
    except ImportError as exc:
        raise PreflightError('PyYAML is required for bag preflight (python3-yaml).') from exc
    try:
        document = yaml.safe_load(path.read_text(encoding='utf-8'))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PreflightError(f'Cannot read rosbag metadata {path}: {exc}') from exc
    if not isinstance(document, dict) or not isinstance(
            document.get('rosbag2_bagfile_information'), dict):
        raise PreflightError(f'Not rosbag2 metadata: {path}')
    return document['rosbag2_bagfile_information']


def _select_topic(entries, requested, message_type, flag, preferred=()):
    candidates = []
    for entry in entries:
        if not isinstance(entry, dict) or not isinstance(entry.get('topic_metadata'), dict):
            raise PreflightError('Invalid topics_with_message_count entry in bag metadata')
        metadata = entry['topic_metadata']
        if metadata.get('type') != message_type:
            continue
        count = entry.get('message_count', 0)
        if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
            continue
        name = metadata.get('name', '')
        if not isinstance(name, str) or not re.fullmatch(r'(?:/[A-Za-z_][A-Za-z0-9_]*)+', name):
            raise PreflightError(f'Invalid ROS topic name in metadata: {name!r}')
        candidates.append(name)
    if requested and requested != 'auto':
        if requested not in candidates:
            raise PreflightError(f'--{flag} {requested}: no nonempty {message_type} stream in bag')
        return requested
    if not candidates:
        raise PreflightError(f'Bag has no nonempty {message_type} stream. '
                             'Choose a bag containing both raw Livox CustomMsg and IMU data.')
    if len(candidates) > 1 and preferred:
        # Resolve ambiguous names by explicit keyword priority (first keyword
        # with exactly one match wins) instead of guessing silently.
        for keyword in preferred:
            matches = [name for name in candidates if keyword in name]
            if len(matches) == 1:
                return matches[0]
    if len(candidates) != 1:
        raise PreflightError(f'Choose --{flag} explicitly; expected one nonempty {message_type} '
                             f'stream, found {candidates}')
    return candidates[0]


def inspect_bag(path, lidar_topic='', imu_topic=''):
    bag = Path(path).expanduser().resolve()
    if not bag.is_dir():
        raise PreflightError(f'Rosbag directory does not exist: {bag}')
    info = _load_metadata(bag / 'metadata.yaml')
    files = info.get('relative_file_paths')
    if not isinstance(files, list) or not files:
        raise PreflightError('Bag metadata contains no storage files')
    for name in files:
        if not isinstance(name, str) or not name or Path(name).is_absolute():
            raise PreflightError(f'Invalid relative bag storage path: {name!r}')
        file = (bag / name).resolve()
        if '..' in Path(name).parts or not file.is_relative_to(bag):
            raise PreflightError(f'Bag storage path escapes the input directory: {name}')
        if not file.is_file() or file.stat().st_size == 0:
            raise PreflightError(f'Missing or empty bag storage file: {file}')
    entries = info.get('topics_with_message_count')
    if not isinstance(entries, list):
        raise PreflightError('Bag metadata contains no topic information')
    source_mode = 'custom_lio'
    try:
        lidar = _select_topic(entries, lidar_topic, 'livox_ros_driver2/msg/CustomMsg', 'lidar-topic')
        imu = _select_topic(entries, imu_topic, 'sensor_msgs/msg/Imu', 'imu-topic')
    except PreflightError as custom_error:
        # Datasets recorded from an existing LIO run carry PointCloud2 plus
        # nav_msgs Odometry instead of raw Livox CustomMsg. Accept that pair as
        # a first-class source; the session then skips the LIO frontend and
        # feeds the recorded poses straight into the normalization adapter.
        try:
            lidar = _select_topic(entries, lidar_topic, 'sensor_msgs/msg/PointCloud2', 'lidar-topic',
                                  preferred=('livox', 'lidar'))
            imu = _select_topic(entries, imu_topic, 'nav_msgs/msg/Odometry', 'imu-topic',
                                preferred=('lio_odom', 'odometry'))
            source_mode = 'lio_odom'
        except PreflightError:
            raise custom_error
    count = info.get('message_count')
    if not isinstance(count, int) or isinstance(count, bool) or count <= 0:
        raise PreflightError('Bag message_count must be a positive integer')
    duration = info.get('duration', {})
    if not isinstance(duration, dict):
        raise PreflightError('Invalid bag duration metadata')
    seconds = validate_number(duration.get('nanoseconds', 0), 'bag duration', allow_zero=True) / 1e9
    storage = info.get('storage_identifier')
    if not isinstance(storage, str) or not storage:
        raise PreflightError('Bag metadata is missing storage_identifier')
    return BagInfo(bag, lidar, imu, seconds, count, storage, source_mode)


def dataset_bag_reference(manifest_path):
    """解析数据集描述 manifest.yaml 里指向真实 bag 的路径。

    支持字段：path / bag_path / dataset_path（取第一个非空字符串）；
    支持绝对路径、相对 manifest 目录的路径，以及 ${WORKSPACE}（或 $WORKSPACE）
    占位符 —— 占位符优先用环境变量 AGT_DATASET_WORKSPACE 展开，否则从 manifest
    所在目录向上逐级尝试（第一个存在该目标目录的祖先即为 workspace 根）。
    """
    manifest_path = Path(manifest_path).expanduser().resolve()
    try:
        import yaml
    except ImportError as exc:
        raise PreflightError('PyYAML is required for dataset manifests '
                             '(python3-yaml).') from exc
    try:
        document = yaml.safe_load(manifest_path.read_text(encoding='utf-8'))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PreflightError(
            f'Cannot read dataset manifest {manifest_path}: {exc}') from exc
    if not isinstance(document, dict):
        raise PreflightError(f'Dataset manifest must be a YAML mapping: {manifest_path}')
    raw = None
    for key in ('path', 'bag_path', 'dataset_path'):
        value = document.get(key)
        if isinstance(value, str) and value.strip():
            raw = value.strip()
            break
    if raw is None:
        raise PreflightError(
            f'dataset manifest 缺少 path/bag_path 字段: {manifest_path}')
    workspace_env = os.environ.get('AGT_DATASET_WORKSPACE')
    for token in ('${WORKSPACE}', '$WORKSPACE'):
        if token not in raw:
            continue
        remainder = raw.split(token, 1)[1].lstrip('/')
        if not remainder:
            raise PreflightError(
                f'dataset manifest 的 path 只有 {token} 占位符，缺少相对路径: '
                f'{manifest_path}')
        candidates = []
        if workspace_env:
            candidates.append(Path(workspace_env).expanduser())
        base = manifest_path.parent
        candidates.append(base)
        candidates.extend(base.parents)
        tried = []
        for candidate in candidates:
            target = candidate / remainder
            tried.append(str(target))
            if target.is_dir():
                return target.resolve()
        raise PreflightError(
            f'无法解析 dataset manifest 中的 {token} 占位符: {manifest_path}; '
            '可设置环境变量 AGT_DATASET_WORKSPACE 指定工作区根。尝试过: '
            + ', '.join(tried[:6]))
    path = Path(raw).expanduser()
    if not path.is_absolute():
        path = manifest_path.parent / path
    if not path.is_dir():
        raise PreflightError(
            f'dataset manifest 指向的 bag 目录不存在: {path} '
            f'(manifest: {manifest_path})')
    return path.resolve()


def inspect_dataset(path, lidar_topic='', imu_topic=''):
    """接受 rosbag2 目录或数据集描述目录，统一返回 BagInfo。

    - 目录含 metadata.yaml → 直接按 rosbag2 校验；
    - 否则目录含 manifest.yaml → 解析出真实 bag 路径后按 rosbag2 校验，
      并在 BagInfo.dataset_manifest 记录描述文件来源；
    - 两者都没有 → 明确报错。
    """
    root = Path(path).expanduser().resolve()
    if not root.is_dir():
        raise PreflightError(f'Dataset directory does not exist: {root}')
    if (root / 'metadata.yaml').is_file():
        return inspect_bag(root, lidar_topic, imu_topic)
    manifest = root / 'manifest.yaml'
    if manifest.is_file():
        bag_path = dataset_bag_reference(manifest)
        info = inspect_bag(bag_path, lidar_topic, imu_topic)
        return replace(info, dataset_manifest=str(manifest))
    raise PreflightError(
        f'输入既不是 rosbag2 bag（无 metadata.yaml）也不是数据集描述目录'
        f'（无 manifest.yaml）: {root}')


def frontend_remappings(config_path, imu_topic):
    """The pinned FAST-LIO2 reads YAML, not imu_topic/lidar_topic ROS parameters."""
    import yaml
    try:
        config = yaml.safe_load(Path(config_path).read_text(encoding='utf-8'))
    except (OSError, ValueError, yaml.YAMLError) as exc:
        raise PreflightError(f'Cannot read FAST-LIO2 config: {exc}') from exc
    if not isinstance(config, dict):
        raise PreflightError('FAST-LIO2 config must be a YAML mapping')
    for key in ('imu_topic', 'lidar_topic'):
        if not isinstance(config.get(key), str) or not config[key].startswith('/'):
            raise PreflightError(f'FAST-LIO2 config requires an absolute {key}')
    local_map_keys = ('cube_len', 'det_range', 'move_thresh')
    if any(key in config for key in local_map_keys):
        try:
            cube_len, det_range, move_thresh = (
                float(config[key]) for key in local_map_keys)
        except (KeyError, TypeError, ValueError) as exc:
            raise PreflightError(
                'FAST-LIO2 config requires numeric cube_len, det_range, and move_thresh') from exc
        if not all(math.isfinite(value) and value > 0
                   for value in (cube_len, det_range, move_thresh)):
            raise PreflightError(
                'FAST-LIO2 cube_len, det_range, and move_thresh must be finite and positive')
        if cube_len <= 2.0 * move_thresh * det_range:
            raise PreflightError(
                'FAST-LIO2 local map is unstable: cube_len must exceed '
                '2 * move_thresh * det_range')
    return [(config['imu_topic'], imu_topic),
            (config['lidar_topic'], '/mapping/sensor/livox')]


def check_output(path, bag_path):
    """Check only. Do not create directories during --dry-run."""
    output = Path(path).expanduser().resolve()
    bag = Path(bag_path).expanduser().resolve()
    # The existing backend status JSON cannot faithfully encode these path characters.
    if any(character in str(output) for character in ('"', '\\', '\n', '\r')):
        raise PreflightError('Output path cannot contain quotes, backslashes, or newlines '
                             '(current PGO status protocol limitation)')
    if output == bag or output.is_relative_to(bag):
        raise PreflightError(f'Output must be outside the read-only input bag: {output}')
    if output.exists() and (not output.is_dir() or any(output.iterdir())):
        raise PreflightError(f'Output is not empty; choose a new directory: {output}')
    ancestor = output.parent
    while not ancestor.exists():
        ancestor = ancestor.parent
    if not ancestor.is_dir():
        raise PreflightError(f'Output parent is not a directory: {ancestor}')
    return output
