"""传感器 IP 探测单测（livox_probe）：配置解析、网卡定位、ARP 邻居与综合探测。"""
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

from pipeline.mapping.livox_probe import (
    format_probe_report, host_ip_owned, interface_for_ip, list_interface_neighbors,
    parse_livox_config, parse_neighbor_line, probe_sensor_ip,
)

REPO_CONFIGS = Path(__file__).resolve().parents[2] / 'configs' / 'livox'


def test_parse_mid360_object_section():
    info = parse_livox_config(REPO_CONFIGS / 'MID360_config.json')
    assert (info['section'], info['host_ip'], info['lidar_ip']) == \
        ('MID360', '192.168.1.5', '192.168.1.12')


def test_parse_mid360s_list_section_lab_config():
    info = parse_livox_config(REPO_CONFIGS / 'MID360s_lab_config.json')
    assert (info['section'], info['host_ip'], info['lidar_ip']) == \
        ('Mid360s', '192.168.1.50', '192.168.1.179')


def test_parse_rejects_missing_section(tmp_path):
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps({'lidar_configs': [{'ip': '192.168.1.12'}]}),
                    encoding='utf-8')
    with pytest.raises(ValueError, match='MID360 / Mid360s / Avia2'):
        parse_livox_config(path)


def test_parse_rejects_invalid_lidar_ip(tmp_path):
    path = tmp_path / 'bad.json'
    path.write_text(json.dumps({
        'Mid360s': {'host_net_info': [{'host_ip': '192.168.1.50'}]},
        'lidar_configs': [{'ip': 'not-an-ip'}]}), encoding='utf-8')
    with pytest.raises(ValueError, match='lidar IP'):
        parse_livox_config(path)


def test_host_ip_owned():
    assert host_ip_owned('127.0.0.1')
    assert not host_ip_owned('192.0.2.1')


def test_interface_for_ip_parses_ip_addr_output():
    output = (
        '1: lo    inet 127.0.0.1/8 scope host lo\\       valid_lft forever\n'
        '2: enp0s31f6    inet 10.0.0.5/24 brd 10.0.0.255 scope global enp0s31f6\\\n'
        '3: enx6c1ff7654cc5    inet 192.168.1.50/24 brd 192.168.1.255 scope global '
        'enx6c1ff7654cc5\\       valid_lft forever\n'
    )
    assert interface_for_ip('192.168.1.50', output) == 'enx6c1ff7654cc5'
    assert interface_for_ip('127.0.0.1', output) == 'lo'
    assert interface_for_ip('192.168.99.1', output) is None


def test_parse_neighbor_line():
    line = '192.168.1.179 dev enx6c1ff7654cc5 lladdr ec:72:f7:da:ab:0b REACHABLE'
    assert parse_neighbor_line(line, '192.168.1.179') == {
        'dev': 'enx6c1ff7654cc5', 'mac': 'ec:72:f7:da:ab:0b', 'state': 'REACHABLE'}
    # 无 lladdr 的条目（如 FAILED/INCOMPLETE）视为未发现
    assert parse_neighbor_line('192.168.1.179 dev enx0 FAILED', '192.168.1.179') is None
    assert parse_neighbor_line('', '192.168.1.179') is None


def test_list_interface_neighbors():
    output = (
        '192.168.1.179 dev enx0 lladdr ec:72:f7:da:ab:0b REACHABLE\n'
        '192.168.1.77 dev enx0 FAILED\n'
        '192.168.1.26 dev enx0 lladdr aa:bb:cc:dd:ee:ff STALE\n'
    )
    entries = list_interface_neighbors(output)
    assert [(e['ip'], e['mac']) for e in entries] == [
        ('192.168.1.179', 'ec:72:f7:da:ab:0b'),
        ('192.168.1.26', 'aa:bb:cc:dd:ee:ff')]


def _fake_run(ip_addr_output, neigh_lidar, neigh_iface, calls):
    def run(cmd):
        calls.append(cmd)
        if cmd[:4] == ['ip', '-o', '-4', 'addr']:
            return SimpleNamespace(stdout=ip_addr_output, returncode=0)
        if cmd[:3] == ['ip', 'neigh', 'show'] and len(cmd) == 4:
            return SimpleNamespace(stdout=neigh_lidar, returncode=0)
        if cmd[:3] == ['ip', 'neigh', 'show'] and cmd[3] == 'dev':
            return SimpleNamespace(stdout=neigh_iface, returncode=0)
        if cmd[0] == 'ping':
            return SimpleNamespace(stdout='', returncode=1)  # 雷达不回 ICMP 属正常
        raise AssertionError(f'unexpected command: {cmd}')
    return run


def test_probe_sensor_ip_ok_path(tmp_path):
    config = tmp_path / 'lab.json'
    config.write_text(json.dumps({
        'Mid360s': {'host_net_info': [{'host_ip': '127.0.0.1'}]},
        'lidar_configs': [{'ip': '192.168.1.179'}]}), encoding='utf-8')
    calls = []
    result = probe_sensor_ip(config, run=_fake_run(
        '1: lo    inet 127.0.0.1/8 scope host lo\n',
        '192.168.1.179 dev lo lladdr ec:72:f7:da:ab:0b REACHABLE\n',
        '192.168.1.179 dev lo lladdr ec:72:f7:da:ab:0b REACHABLE\n',
        calls))
    assert result['ok'] and result['host_owned'] and result['interface'] == 'lo'
    assert result['lidar']['mac'] == 'ec:72:f7:da:ab:0b'
    assert any(cmd[0] == 'ping' and '-I' in cmd for cmd in calls)
    report = format_probe_report(result)
    assert '✓ 属于本机网卡 lo' in report and 'ec:72:f7:da:ab:0b' in report


def test_probe_sensor_ip_host_not_local(tmp_path):
    config = tmp_path / 'default.json'
    config.write_text(json.dumps({
        'Mid360s': {'host_net_info': [{'host_ip': '192.0.2.1'}]},
        'lidar_configs': [{'ip': '192.168.1.179'}]}), encoding='utf-8')
    calls = []

    def run(cmd):
        calls.append(cmd)
        assert cmd[:4] == ['ip', '-o', '-4', 'addr'], f'不应执行 {cmd}'
        return SimpleNamespace(stdout=(
            '1: lo    inet 127.0.0.1/8 scope host lo\n'
            '2: wlp0s20f3    inet 192.168.1.26/24 brd 192.168.1.255 scope global wlp0s20f3\n'
            '3: enx6c1ff7654cc5    inet 10.0.0.7/24 brd 10.0.0.255 scope global enx6c1ff7654cc5\n'
        ), returncode=0)

    result = probe_sensor_ip(config, run=run)
    assert not result['ok'] and not result['host_owned']
    assert '不属于本机任何网卡' in result['problems'][0]
    report = format_probe_report(result)
    assert '✗ 不属于本机任何网卡' in report
    # 修改指引：优先选与雷达同网段的本机地址
    assert '如何修改配置文件' in report
    assert 'Mid360s.host_net_info[0].host_ip' in report
    assert '从 192.0.2.1 改为 192.168.1.26（网卡 wlp0s20f3 的地址）' in report
    assert '10.0.0.7（enx6c1ff7654cc5）' in report  # 其他候选也列出


def test_edit_guide_prefers_radar_subnet_and_handles_no_candidates(tmp_path):
    from pipeline.mapping.livox_probe import build_edit_guide
    base = {'ok': False, 'host_owned': False, 'config': '/cfg.json',
            'section': 'MID360', 'host_style': 'object', 'host_ip': '192.168.1.5',
            'lidar_ip': '192.168.1.12', 'neighbors': []}
    # 无本机候选：给出 ip -br addr 指引
    guide = build_edit_guide({**base, 'local_addresses': []})
    assert any('MID360.host_net_info.cmd_data_ip' in line for line in guide)
    assert any('ip -br addr' in line for line in guide)
    # 雷达未发现但邻居表有其他设备：给出 lidar_configs[0].ip 的改法
    guide = build_edit_guide({
        'ok': False, 'host_owned': True, 'config': '/cfg.json', 'section': 'Mid360s',
        'host_ip': '192.168.1.50', 'lidar_ip': '192.168.1.12',
        'neighbors': [{'ip': '192.168.1.179', 'mac': 'ec:72:f7:da:ab:0b', 'state': 'REACHABLE'}]})
    joined = '\n'.join(guide)
    assert 'lidar_configs[0].ip 从 192.168.1.12 改为 192.168.1.179' in joined
    assert 'MAC ec:72:f7:da:ab:0b' in joined


def test_edit_guide_empty_when_ok():
    from pipeline.mapping.livox_probe import build_edit_guide
    assert build_edit_guide({'ok': True}) == []


def test_parse_local_addresses():
    from pipeline.mapping.livox_probe import parse_local_addresses
    out = ('1: lo    inet 127.0.0.1/8 scope host lo\n'
           '2: enx6c1ff7654cc5    inet 192.168.1.50/24 brd 192.168.1.255 scope global enx6c1ff7654cc5\n')
    assert parse_local_addresses(out) == [
        {'dev': 'lo', 'ip': '127.0.0.1'},
        {'dev': 'enx6c1ff7654cc5', 'ip': '192.168.1.50'}]
    assert parse_local_addresses('') == []


def test_probe_sensor_ip_lidar_missing_lists_neighbor_hints(tmp_path):
    config = tmp_path / 'wrong_ip.json'
    config.write_text(json.dumps({
        'Mid360s': {'host_net_info': [{'host_ip': '127.0.0.1'}]},
        'lidar_configs': [{'ip': '192.168.1.12'}]}), encoding='utf-8')
    result = probe_sensor_ip(config, run=_fake_run(
        '1: lo    inet 127.0.0.1/8 scope host lo\n',
        '192.168.1.12 dev lo FAILED\n',
        '192.168.1.179 dev lo lladdr ec:72:f7:da:ab:0b REACHABLE\n',
        []))
    assert not result['ok'] and result['lidar'] is None
    assert '未发现雷达' in result['problems'][0]
    report = format_probe_report(result)
    assert '其他设备' in report and '192.168.1.179' in report
    # 修改指引：指向把 lidar_configs[0].ip 改为邻居表里发现的设备
    assert '如何修改配置文件' in report
    assert 'lidar_configs[0].ip 从 192.168.1.12 改为 192.168.1.179' in report
