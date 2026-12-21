"""在线 MID360 来源预检（源 bringup/agt_mapping_bringup/live_source.py，commit 5f5b815）。

与 rosbag 预检同构：启动任何 ROS 节点前先校验 Livox 驱动网络 JSON，
让不可达/配错的传感器快速失败并给出可操作信息，而不是静默空转。
"""
from dataclasses import dataclass
import ipaddress
import json
from pathlib import Path
import re

from .preflight import PreflightError

DEFAULT_LIDAR_TOPIC = '/livox/lidar'
DEFAULT_IMU_TOPIC = '/livox/imu'
DEFAULT_FRAME_ID = 'livox_frame'
TOPIC_PATTERN = re.compile(r'(?:/[A-Za-z_][A-Za-z0-9_]*)+')


@dataclass(frozen=True)
class LiveSource:
    """与 BagInfo 形状兼容，可直接用于 session_state.create_session。"""
    path: Path            # livox_ros_driver2 用户配置 JSON
    lidar_topic: str
    imu_topic: str
    duration_seconds: float
    message_count: int
    storage_identifier: str
    host_ip: str
    lidar_ip: str
    publish_freq: float


def _validate_topic(name, flag):
    if not isinstance(name, str) or not TOPIC_PATTERN.fullmatch(name):
        raise PreflightError(f'--{flag} must be an absolute ROS topic name, got {name!r}')
    return name


def inspect_live_config(path, lidar_topic=DEFAULT_LIDAR_TOPIC, imu_topic=DEFAULT_IMU_TOPIC,
                        publish_freq=10.0):
    """校验 livox_ros_driver2 MID360 JSON 配置（无 ROS 依赖）。"""
    config = Path(path).expanduser().resolve()
    if not config.is_file():
        raise PreflightError(f'Livox config JSON does not exist: {config}')
    try:
        document = json.loads(config.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise PreflightError(f'Cannot read Livox config {config}: {exc}') from exc
    if not isinstance(document, dict):
        raise PreflightError(f'Livox config must be a JSON object: {config}')
    mid360 = document.get('MID360')
    if isinstance(mid360, dict):
        host = mid360.get('host_net_info')
        if not isinstance(host, dict):
            raise PreflightError('Livox config MID360.host_net_info is missing')
        host_ips = {host.get(key) for key in
                    ('cmd_data_ip', 'push_msg_ip', 'point_data_ip', 'imu_data_ip')}
        if len(host_ips) != 1:
            raise PreflightError('Livox host_net_info must use one host IP for all streams, '
                                 f'got {sorted(map(str, host_ips))}')
        host_ip = host_ips.pop()
    else:
        mid360s = document.get('Mid360s')
        if not isinstance(mid360s, dict):
            if isinstance(document.get('Avia2'), dict):
                raise PreflightError(
                    'Livox config uses the Avia2 section; the bundled livox_ros_driver2 '
                    'SDK2 parser supports only HAP/MID360/Mid360s sections '
                    '(see configs/livox/README.md)')
            raise PreflightError('Livox config has neither "MID360" nor "Mid360s" section '
                                 '(single middle-range lidar is required)')
        hosts = mid360s.get('host_net_info')
        if not isinstance(hosts, list) or not hosts:
            raise PreflightError('Livox config Mid360s.host_net_info must be a non-empty list')
        host_ips = {entry.get('host_ip') for entry in hosts if isinstance(entry, dict)}
        if len(host_ips) != 1 or None in host_ips:
            raise PreflightError('Livox Mid360s host_net_info must use one host IP, '
                                 f'got {sorted(map(str, host_ips))}')
        host_ip = host_ips.pop()
    try:
        ipaddress.ip_address(host_ip)
    except ValueError as exc:
        raise PreflightError(f'Livox host IP is invalid: {host_ip!r}') from exc
    lidars = document.get('lidar_configs')
    if not isinstance(lidars, list) or len(lidars) != 1:
        raise PreflightError('Exactly one entry is required in lidar_configs (single MID360 mode)')
    lidar_ip = lidars[0].get('ip') if isinstance(lidars[0], dict) else None
    try:
        ipaddress.ip_address(lidar_ip)
    except (ValueError, TypeError) as exc:
        raise PreflightError(f'lidar_configs[0].ip is invalid: {lidar_ip!r}') from exc
    if lidar_ip == host_ip:
        raise PreflightError('Lidar IP and host IP must differ')
    for topic, flag in ((lidar_topic, 'lidar-topic'), (imu_topic, 'imu-topic')):
        _validate_topic(topic, flag)
    if lidar_topic == imu_topic:
        raise PreflightError('lidar and IMU topics must differ')
    if float(publish_freq) not in (5.0, 10.0, 20.0, 50.0):
        raise PreflightError('--publish-freq must be one of 5, 10, 20, 50 Hz '
                             '(Livox driver constraint)')
    if lidar_topic != DEFAULT_LIDAR_TOPIC or imu_topic != DEFAULT_IMU_TOPIC:
        # livox_ros_driver2 (multi_topic=0) 固定发布 /livox/lidar 与 /livox/imu；
        # 其他名字需要 relay，这里不放行，保持契约显式。
        raise PreflightError('Live mode uses the driver topics /livox/lidar and /livox/imu '
                             '(multi_topic=0). Remapping is not supported here.')
    return LiveSource(config, lidar_topic, imu_topic, 0.0, 0, 'live', host_ip, lidar_ip,
                      float(publish_freq))


def host_interface_hint(host_ip):
    """dry-run 与报错中使用的 shell-free 提示。"""
    return (f'The host must own {host_ip} on the interface connected to the MID360 '
            f'(e.g. sudo ip addr add {host_ip}/24 dev <iface>).')


def host_ip_owned(host_ip):
    """该 host IP 是否属于本机任一网卡（UDP 绑定探测，无需发包/无需 root）。

    与 pipeline.mapping.livox_probe.host_ip_owned 同实现；此处独立保留一份，
    使 live 预检不依赖探测模块（该模块还 import subprocess 等较重依赖）。
    """
    import socket
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.bind((host_ip, 0))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def require_host_ip_owned(host_ip):
    """启动 live/record 前校验 host IP 归属；不属本机时给出可操作错误。"""
    if not host_ip_owned(host_ip):
        raise PreflightError(
            f'host IP {host_ip} does not belong to any local network interface; '
            f'the Livox driver would bind failed. {host_interface_hint(host_ip)} '
            f'Use the config matching the field network, or run the console\'s '
            f'"检测传感器 IP" for the exact field to change.')
    return host_ip
