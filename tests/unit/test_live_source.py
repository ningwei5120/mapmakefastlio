"""在线传感器预检单测（live_source）：Livox JSON 校验与拒绝路径。"""
import json

import pytest

from pipeline.mapping.live_source import inspect_live_config
from pipeline.mapping.preflight import PreflightError


def _config(tmp_path, *, host_ips=None, lidars=None):
    host = {'cmd_data_ip': '192.168.1.50', 'push_msg_ip': '192.168.1.50',
            'point_data_ip': '192.168.1.50', 'imu_data_ip': '192.168.1.50'}
    if host_ips:
        host = host_ips
    document = {
        'MID360': {'host_net_info': host},
        'lidar_configs': lidars if lidars is not None else [{'ip': '192.168.1.150'}],
    }
    path = tmp_path / 'MID360_config.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


def test_valid_live_config(tmp_path):
    source = inspect_live_config(_config(tmp_path))
    assert source.host_ip == '192.168.1.50'
    assert source.lidar_ip == '192.168.1.150'
    assert source.lidar_topic == '/livox/lidar'
    assert source.imu_topic == '/livox/imu'
    assert source.publish_freq == 10.0


def test_multiple_host_ips_rejected(tmp_path):
    host = {'cmd_data_ip': '192.168.1.50', 'push_msg_ip': '192.168.1.51',
            'point_data_ip': '192.168.1.50', 'imu_data_ip': '192.168.1.50'}
    with pytest.raises(PreflightError, match='one host IP'):
        inspect_live_config(_config(tmp_path, host_ips=host))


def test_multiple_lidars_rejected(tmp_path):
    with pytest.raises(PreflightError, match='Exactly one entry'):
        inspect_live_config(_config(tmp_path, lidars=[{'ip': '192.168.1.150'},
                                                      {'ip': '192.168.1.151'}]))


def test_same_ip_rejected(tmp_path):
    with pytest.raises(PreflightError, match='must differ'):
        inspect_live_config(_config(tmp_path, lidars=[{'ip': '192.168.1.50'}]))


def test_publish_freq_whitelist(tmp_path):
    with pytest.raises(PreflightError, match='5, 10, 20, 50'):
        inspect_live_config(_config(tmp_path), publish_freq=15.0)


def test_custom_topics_rejected(tmp_path):
    with pytest.raises(PreflightError, match='driver topics'):
        inspect_live_config(_config(tmp_path), lidar_topic='/custom/lidar')


def test_missing_file_rejected(tmp_path):
    with pytest.raises(PreflightError, match='does not exist'):
        inspect_live_config(tmp_path / 'nope.json')
