"""在线传感器预检单测（live_source）：Livox JSON 校验与拒绝路径。"""
import json
from pathlib import Path

import pytest

from pipeline.mapping.live_source import (host_ip_owned, inspect_live_config,
                                          require_host_ip_owned)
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


def _mid360s_config(tmp_path, host_ip='192.168.1.50', lidar_ip='192.168.1.179'):
    document = {
        'Mid360s': {'host_net_info': [{'host_ip': host_ip, 'cmd_data_port': 56101,
                                       'push_msg_port': 56201, 'point_data_port': 56301,
                                       'imu_data_port': 56401, 'log_data_port': 56501}]},
        'lidar_configs': [{'ip': lidar_ip}],
    }
    path = tmp_path / 'MID360s_config.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    return path


def test_mid360s_config_supported(tmp_path):
    source = inspect_live_config(_mid360s_config(tmp_path))
    assert source.host_ip == '192.168.1.50'
    assert source.lidar_ip == '192.168.1.179'


def test_mid360s_multiple_host_ips_rejected(tmp_path):
    document = {
        'Mid360s': {'host_net_info': [{'host_ip': '192.168.1.50'},
                                      {'host_ip': '192.168.1.51'}]},
        'lidar_configs': [{'ip': '192.168.1.179'}],
    }
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps(document), encoding='utf-8')
    with pytest.raises(PreflightError, match='one host IP'):
        inspect_live_config(path)


def test_neither_section_rejected(tmp_path):
    path = tmp_path / 'empty.json'
    path.write_text(json.dumps({'lidar_configs': [{'ip': '192.168.1.179'}]}), encoding='utf-8')
    with pytest.raises(PreflightError, match='neither'):
        inspect_live_config(path)


def test_avia2_section_has_explicit_driver_hint(tmp_path):
    path = tmp_path / 'avia.json'
    path.write_text(json.dumps({'Avia2': {'host_net_info': [{'host_ip': '192.168.1.5'}]},
                                'lidar_configs': [{'ip': '192.168.1.12'}]}), encoding='utf-8')
    with pytest.raises(PreflightError, match='Avia2 section.*HAP/MID360/Mid360s'):
        inspect_live_config(path)


def test_repo_default_livox_configs_are_preflighted():
    root = Path(__file__).resolve().parents[2] / 'configs' / 'livox'
    for name in ('MID360_config.json', 'MID360s_config.json'):
        source = inspect_live_config(root / name)
        assert (source.host_ip, source.lidar_ip) == ('192.168.1.5', '192.168.1.12')
    avia = json.loads((root / 'AVIA_config.json').read_text(encoding='utf-8'))
    assert 'Avia2' in avia
    with pytest.raises(PreflightError, match='Avia2'):
        inspect_live_config(root / 'AVIA_config.json')


def test_host_ip_owned_loopback_is_true_and_testnet_is_false():
    assert host_ip_owned('127.0.0.1')
    assert not host_ip_owned('192.0.2.1')  # TEST-NET，必不属于本机


def test_require_host_ip_owned_rejects_unowned_with_actionable_error():
    with pytest.raises(PreflightError, match='does not belong to any local'):
        require_host_ip_owned('192.0.2.1')
    # 错误信息里要带可操作指引
    try:
        require_host_ip_owned('192.0.2.1')
    except PreflightError as exc:
        message = str(exc)
    assert 'ip addr add' in message
    assert '检测传感器 IP' in message


def test_require_host_ip_owned_accepts_loopback():
    assert require_host_ip_owned('127.0.0.1') == '127.0.0.1'
