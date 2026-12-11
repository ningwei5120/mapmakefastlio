"""preflight 单测（规格书 §8.2）：lio_odom 自动识别、CustomMsg 优先、输出检查。"""
from pathlib import Path

import pytest
import yaml

from pipeline.mapping.preflight import PreflightError, check_output, inspect_bag


def _write_bag(root: Path, topics, duration_s=10.0) -> Path:
    root.mkdir(parents=True, exist_ok=True)
    (root / 'bag_0.mcap').write_bytes(b'\x00' * 16)
    metadata = {
        'rosbag2_bagfile_information': {
            'version': 4,
            'duration': {'nanoseconds': int(duration_s * 1e9)},
            'message_count': 1000,
            'storage_identifier': 'mcap',
            'relative_file_paths': ['bag_0.mcap'],
            'topics_with_message_count': topics,
        }
    }
    (root / 'metadata.yaml').write_text(yaml.safe_dump(metadata), encoding='utf-8')
    return root


def _topic(name: str, message_type: str, count: int = 100) -> dict:
    return {'topic_metadata': {'name': name, 'type': message_type, 'serialization_format': 'cdr'},
            'message_count': count}


def test_custom_lio_bag_detected(tmp_path):
    bag = _write_bag(tmp_path / 'bag', [
        _topic('/livox/lidar', 'livox_ros_driver2/msg/CustomMsg'),
        _topic('/livox/imu', 'sensor_msgs/msg/Imu'),
    ])
    info = inspect_bag(bag)
    assert info.source_mode == 'custom_lio'
    assert info.lidar_topic == '/livox/lidar' and info.imu_topic == '/livox/imu'
    assert info.duration_seconds == pytest.approx(10.0)


def test_lio_odom_bag_auto_detected(tmp_path):
    bag = _write_bag(tmp_path / 'bag', [
        _topic('/recording/livox_cloud', 'sensor_msgs/msg/PointCloud2'),
        _topic('/recording/lio_odom', 'nav_msgs/msg/Odometry'),
    ])
    info = inspect_bag(bag)
    assert info.source_mode == 'lio_odom'
    assert info.lidar_topic == '/recording/livox_cloud'
    assert info.imu_topic == '/recording/lio_odom'


def test_missing_bag_metadata_rejected(tmp_path):
    bag = tmp_path / 'bag'
    bag.mkdir()
    with pytest.raises(PreflightError):
        inspect_bag(bag)


def test_empty_storage_file_rejected(tmp_path):
    bag = _write_bag(tmp_path / 'bag', [
        _topic('/livox/lidar', 'livox_ros_driver2/msg/CustomMsg'),
        _topic('/livox/imu', 'sensor_msgs/msg/Imu'),
    ])
    (bag / 'bag_0.mcap').write_bytes(b'')
    with pytest.raises(PreflightError):
        inspect_bag(bag)


def test_check_output_rejects_nonempty_and_bag_inside(tmp_path):
    bag = _write_bag(tmp_path / 'bag', [
        _topic('/livox/lidar', 'livox_ros_driver2/msg/CustomMsg'),
        _topic('/livox/imu', 'sensor_msgs/msg/Imu'),
    ])
    with pytest.raises(PreflightError):
        check_output(bag / 'output', bag)
    occupied = tmp_path / 'occupied'
    occupied.mkdir()
    (occupied / 'x').write_text('x')
    with pytest.raises(PreflightError):
        check_output(occupied, bag)
    fresh = check_output(tmp_path / 'fresh', bag)
    assert not fresh.exists()  # dry-run 不创建目录
