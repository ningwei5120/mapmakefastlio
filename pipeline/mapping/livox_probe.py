"""Livox 传感器 IP 探测（无 ROS 依赖）。

用于建图前/「检测传感器 IP」按钮：校验配置里的 host IP 是否属于本机网卡、
定位该 IP 所在网卡，并用 ARP 邻居表确认雷达 IP 是否在线，同时列出该网卡上
发现的其他设备（帮助排查「找不到雷达 IP」）。
"""
from __future__ import annotations

import ipaddress
import json
import re
import socket
import subprocess
from pathlib import Path

_SECTIONS = ('MID360', 'Mid360s', 'Avia2')


def parse_livox_config(path) -> dict:
    """解析 Livox 配置 JSON，返回 section / host_ip / lidar_ip。"""
    config = Path(path).expanduser().resolve()
    if not config.is_file():
        raise ValueError(f'Livox 配置不存在：{config}')
    try:
        document = json.loads(config.read_text(encoding='utf-8'))
    except (OSError, ValueError) as exc:
        raise ValueError(f'无法读取 Livox 配置 {config}: {exc}') from exc
    if not isinstance(document, dict):
        raise ValueError('Livox 配置必须是 JSON 对象')
    section = next((name for name in _SECTIONS
                    if isinstance(document.get(name), dict)), None)
    if section is None:
        raise ValueError('Livox 配置缺少 MID360 / Mid360s / Avia2 段')
    host = document[section].get('host_net_info')
    if isinstance(host, dict):
        host_ip = host.get('cmd_data_ip')
        host_style = 'object'
    elif isinstance(host, list) and host and isinstance(host[0], dict):
        host_ip = host[0].get('host_ip')
        host_style = 'list'
    else:
        raise ValueError(f'{section}.host_net_info 缺失或格式错误')
    lidars = document.get('lidar_configs')
    lidar_ip = (lidars[0].get('ip')
                if isinstance(lidars, list) and lidars and isinstance(lidars[0], dict)
                else None)
    for label, value in (('host IP', host_ip), ('lidar IP', lidar_ip)):
        try:
            ipaddress.ip_address(value)
        except (ValueError, TypeError) as exc:
            raise ValueError(f'Livox 配置里的 {label} 无效：{value!r}') from exc
    return {'config': str(config), 'section': section, 'host_style': host_style,
            'host_ip': host_ip, 'lidar_ip': lidar_ip}


def host_ip_owned(ip: str) -> bool:
    """该 IP 是否属于本机任一网卡（UDP 绑定探测，无需发包）。"""
    probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
    try:
        probe.bind((ip, 0))
        return True
    except OSError:
        return False
    finally:
        probe.close()


def interface_for_ip(ip: str, ip_addr_output: str) -> str | None:
    """从 `ip -o -4 addr show` 输出里找持有该 IP 的网卡名。"""
    pattern = re.compile(r'^\d+:\s+(\S+)\s+inet\s+([\d.]+)/', re.M)
    for dev, addr in pattern.findall(ip_addr_output or ''):
        if addr == ip:
            return dev
    return None


def parse_local_addresses(ip_addr_output: str) -> list[dict]:
    """从 `ip -o -4 addr show` 输出里列出本机全部 IPv4 地址（含网卡名）。"""
    pattern = re.compile(r'^\d+:\s+(\S+)\s+inet\s+([\d.]+)/', re.M)
    return [{'dev': dev, 'ip': addr} for dev, addr in pattern.findall(ip_addr_output or '')]


def parse_neighbor_line(output: str, ip: str) -> dict | None:
    """从 `ip neigh show <ip>` 输出里解析该 IP 的邻居条目（含 lladdr）。"""
    for line in (output or '').splitlines():
        parts = line.split()
        if not parts or parts[0] != ip:
            continue
        entry = {'dev': None, 'mac': None, 'state': None}
        index = 1
        while index < len(parts):
            token = parts[index]
            if token in ('dev', 'lladdr') and index + 1 < len(parts):
                entry['dev' if token == 'dev' else 'mac'] = parts[index + 1]
                index += 2
                continue
            if entry['state'] is None:
                entry['state'] = token
            index += 1
        return entry if entry['mac'] else None
    return None


def list_interface_neighbors(output: str) -> list[dict]:
    """从 `ip neigh show dev <iface>` 输出里列出有 MAC 的邻居设备。"""
    entries = []
    for line in (output or '').splitlines():
        parts = line.split()
        if not parts:
            continue
        entry = parse_neighbor_line(line, parts[0])
        if entry:
            entries.append({'ip': parts[0], **entry})
    return entries


def _default_run(cmd):
    return subprocess.run(cmd, capture_output=True, text=True, timeout=10)


def probe_sensor_ip(config_path, run=None) -> dict:
    """综合探测：host IP 归属 → 网卡 → 雷达 ARP 邻居。run 可注入（单测）。"""
    run = run or _default_run
    result = parse_livox_config(config_path)
    result.update({'host_owned': False, 'interface': None, 'lidar': None,
                   'neighbors': [], 'local_addresses': [], 'problems': [], 'ok': False})
    host_ip, lidar_ip = result['host_ip'], result['lidar_ip']
    try:
        addr = run(['ip', '-o', '-4', 'addr', 'show'])
        addr_out = getattr(addr, 'stdout', '') or ''
    except Exception:  # noqa: BLE001 - ip 不可用时不阻塞后续判断
        addr_out = ''
    result['local_addresses'] = parse_local_addresses(addr_out)
    if not host_ip_owned(host_ip):
        result['problems'].append(
            f'host IP {host_ip} 不属于本机任何网卡（驱动会 bind failed）；'
            '请把配置里的 host IP 改成雷达网卡地址，或改用实机配置 '
            'configs/livox/MID360s_lab_config.json')
        return result
    result['host_owned'] = True
    iface = interface_for_ip(host_ip, addr_out)
    result['interface'] = iface
    if iface is None:
        result['problems'].append(f'未能定位持有 host IP {host_ip} 的网卡（ip addr 输出异常）')
        return result
    # Livox 雷达通常不响应 ICMP；ping 的作用是触发 ARP 解析，结果看邻居表。
    try:
        run(['ping', '-I', iface, '-c', '1', '-W', '1', lidar_ip])
    except Exception:  # noqa: BLE001 - ping 失败不影响后续邻居表检查
        pass
    neigh = run(['ip', 'neigh', 'show', lidar_ip])
    entry = parse_neighbor_line(getattr(neigh, 'stdout', '') or '', lidar_ip)
    if entry:
        result['lidar'] = entry
        result['ok'] = True
    else:
        result['problems'].append(
            f'在网卡 {iface} 的 ARP 邻居表中未发现雷达 {lidar_ip}；'
            '请检查传感器供电/网线，或确认 lidar_configs[0].ip 是否为实际设备 IP')
    listing = run(['ip', 'neigh', 'show', 'dev', iface])
    result['neighbors'] = list_interface_neighbors(getattr(listing, 'stdout', '') or '')
    return result


def _host_ip_fields(section: str, style: str) -> str:
    """给出配置里需要修改的 host IP 字段名（JSON 路径风格）。"""
    if style == 'object':
        return (f'{section}.host_net_info.cmd_data_ip（以及 push_msg_ip、'
                'point_data_ip、imu_data_ip 同样改为该地址）')
    return f'{section}.host_net_info[0].host_ip'


def build_edit_guide(result: dict) -> list[str]:
    """根据探测结果生成「如何修改配置文件」的逐步指引（空列表=无需修改）。"""
    if result.get('ok'):
        return []
    config = result['config']
    guide = ['如何修改配置文件：']
    if not result.get('host_owned'):
        candidates = [entry for entry in result.get('local_addresses', [])
                      if not entry['ip'].startswith('127.')]
        lidar_prefix = '.'.join(result['lidar_ip'].split('.')[:3])

        def same_subnet(entry):
            return entry['ip'].startswith(lidar_prefix + '.')

        preferred = [entry for entry in candidates if same_subnet(entry)] or candidates
        fields = _host_ip_fields(result['section'], result.get('host_style', 'list'))
        guide.append(f'1) 打开文件：{config}')
        if preferred:
            pick = preferred[0]
            guide.append(f"2) 把 {fields} 从 {result['host_ip']} 改为 {pick['ip']}"
                         f"（网卡 {pick['dev']} 的地址）")
            others = [entry for entry in candidates
                      if entry['ip'] != pick['ip']]
            if others:
                guide.append('   其他本机候选：' + '、'.join(
                    f"{entry['ip']}（{entry['dev']}）" for entry in others))
        else:
            guide.append(f'2) 把 {fields} 改为连接雷达的网卡 IP'
                         '（用 ip -br addr 查看，如 enx… 的 192.168.x.y）')
        guide.append('3) 保存后重新点「检测传感器 IP」')
        return guide
    hints = [entry for entry in result.get('neighbors', [])
             if entry['ip'] != result['lidar_ip']]
    guide.append(f'1) 打开文件：{config}')
    if hints:
        pick = hints[0]
        guide.append(f"2) 把 lidar_configs[0].ip 从 {result['lidar_ip']} 改为 "
                     f"{pick['ip']}（邻居表中发现的设备，MAC {pick['mac']}）")
        if len(hints) > 1:
            guide.append('   其他候选：' + '、'.join(entry['ip'] for entry in hints[1:]))
    else:
        guide.append('2) 邻居表里没有发现任何设备：先检查传感器供电与网线，'
                     '再确认 lidar_configs[0].ip 与设备标签一致')
    guide.append('3) 保存后重新点「检测传感器 IP」')
    return guide


def format_probe_report(result: dict) -> str:
    """把探测结果整理成控制台/弹窗可读的多行文本（含修改配置文件指引）。"""
    lines = [f"配置：{result['config']}（段 {result['section']}）",
             f"host IP：{result['host_ip']} "
             + (f"✓ 属于本机网卡 {result['interface']}" if result['host_owned']
                else '✗ 不属于本机任何网卡')]
    if result['lidar']:
        lines.append(f"lidar IP：{result['lidar_ip']} ✓ 在线（MAC "
                     f"{result['lidar']['mac']}，状态 {result['lidar']['state']}）")
    else:
        lines.append(f"lidar IP：{result['lidar_ip']} ✗ 未在邻居表中发现")
    for problem in result['problems']:
        lines.append(f'问题：{problem}')
    others = [n for n in result['neighbors'] if n['ip'] != result['lidar_ip']]
    if others and not result['lidar']:
        lines.append('该网卡上发现的其他设备（可作为实际雷达 IP 的线索）：')
        lines.extend(f"  {n['ip']}  {n['mac']}  {n['state']}" for n in others)
    guide = build_edit_guide(result)
    if guide:
        lines.append('')
        lines.extend(guide)
    return '\n'.join(lines)
