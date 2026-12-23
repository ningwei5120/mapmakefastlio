#!/usr/bin/env python3
"""PCD → PLY 转换（供 CloudCompare 打不开 .pcd 时使用）。

背景：CloudCompare 对 `.pcd` 的读取由 qPCL 插件提供（依赖 PCL）。Ubuntu/Debian
的 cloudcompare 包通常**不带** qPCL，于是打开 .pcd 会报
`Can't guess file format: unhandled file extension 'pcd'`；而 `.ply` 由内置
Core I/O 插件支持，可直接打开。

本脚本把 PCD（v0.7，ascii 或 binary，字段 x/y/z[/intensity]）转成
binary_little_endian PLY，无 ROS 依赖，仅需 numpy。

用法：
    python3 scripts/pcd_to_ply.py <map.pcd> [map.ply]
"""
import argparse
from pathlib import Path
import sys

import numpy as np

_TYPES = {'F': 'f4', 'U': 'u4', 'I': 'i4', 'D': 'f8'}


def _read_header(f):
    """读取 PCD 头，返回 (header_dict, header_bytes)；文件指针停在数据起始处。"""
    lines = []
    header = {}
    while True:
        line = f.readline()
        if not line:
            raise ValueError('PCD 头缺少 DATA 行')
        lines.append(line)
        text = line.decode('utf-8', errors='replace').strip()
        if not text or text.startswith('#'):
            continue
        key, _, value = text.partition(' ')
        header[key.upper()] = value.strip().split()
        if key.upper() == 'DATA':
            break
    header_bytes = b''.join(lines)
    return header, header_bytes


def read_pcd(path):
    """读取 PCD，返回 (names, points[N,3] float32, intensity[N]|None)。"""
    path = Path(path)
    with open(path, 'rb') as f:
        header, header_bytes = _read_header(f)
        data_mode = (header.get('DATA') or ['ascii'])[0].lower()
        fields = header.get('FIELDS', [])
        sizes = [int(v) for v in header.get('SIZE', [])]
        types = header.get('TYPE', [])
        counts = [int(v) for v in header.get('COUNT', ['1'] * len(fields))]
        if not fields or not sizes or not types:
            raise ValueError(f'PCD 头缺少 FIELDS/SIZE/TYPE: {path}')

        names, dtypes = [], []
        for name, size, typ, count in zip(fields, sizes, types, counts):
            base = _TYPES.get(typ.upper())
            if base is None:
                raise ValueError(f'不支持的 PCD 字段类型 {typ!r}（字段 {name}）')
            if size != np.dtype(base).itemsize:
                base = {'4': 'f4', '8': 'f8'}.get(str(size), base) if typ.upper() in 'FD' else base
            if count == 1:
                names.append(name)
                dtypes.append((name, base))
            else:
                for i in range(count):
                    names.append(f'{name}_{i}')
                    dtypes.append((f'{name}_{i}', base))

        if data_mode == 'binary':
            raw = np.fromfile(f, dtype=np.dtype(dtypes))
            points = _points_from(raw, names, path)
            return names, points, _intensity_from(raw, names)
        if data_mode == 'ascii':
            table = np.loadtxt(f, dtype=np.float64, ndmin=2)
            total = sum(counts)
            if table.shape[1] != total:
                raise ValueError(
                    f'ascii PCD 列数 {table.shape[1]} 与 FIELDS 定义 {total} 不符: {path}')
            coords, intensity, col = {}, None, 0
            for name, count in zip(fields, counts):
                if count == 1 and name in ('x', 'y', 'z'):
                    coords[name] = table[:, col]
                if count == 1 and intensity is None and 'intensity' in name.lower():
                    intensity = table[:, col].astype(np.float32)
                col += count
            missing = [axis for axis in 'xyz' if axis not in coords]
            if missing:
                raise ValueError(f'PCD 缺少坐标字段 {missing}: {path}')
            points = np.stack([coords['x'], coords['y'], coords['z']], axis=1).astype(np.float32)
            return names, points, intensity
    raise ValueError(f'不支持的 PCD DATA 模式 {data_mode!r}（仅支持 ascii / binary）')


def _points_from(raw, names, path):
    missing = [axis for axis in 'xyz' if axis not in names]
    if missing:
        raise ValueError(f'PCD 缺少坐标字段 {missing}: {path}')
    return np.stack([raw['x'], raw['y'], raw['z']], axis=1).astype(np.float32)


def _intensity_from(raw, names):
    for name in names:
        if 'intensity' in name.lower():
            return raw[name].astype(np.float32)
    return None


def write_ply(path, points, intensity=None):
    """写出 binary_little_endian PLY（x/y/z + 可选 intensity）。"""
    count = int(points.shape[0])
    props = ['property float x', 'property float y', 'property float z']
    if intensity is not None:
        props.append('property float intensity')
    header = (['ply', 'format binary_little_endian 1.0', f'element vertex {count}']
              + props + ['end_header'])
    record = [('x', '<f4'), ('y', '<f4'), ('z', '<f4')]
    if intensity is not None:
        record.append(('intensity', '<f4'))
    table = np.empty(count, dtype=record)
    table['x'], table['y'], table['z'] = points[:, 0], points[:, 1], points[:, 2]
    if intensity is not None:
        table['intensity'] = intensity
    with open(path, 'wb') as f:
        f.write(('\n'.join(header) + '\n').encode('utf-8'))
        table.tofile(f)


def convert(src, dst=None):
    """转换入口；返回输出路径。"""
    src = Path(src)
    names, points, intensity = read_pcd(src)
    dst = Path(dst) if dst else src.with_suffix('.ply')
    write_ply(dst, points, intensity)
    return dst


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog='pcd_to_ply.py',
        description='PCD → PLY（CloudCompare Ubuntu 版缺 qPCL 插件、打不开 .pcd 时用）')
    parser.add_argument('pcd', help='输入 .pcd 文件')
    parser.add_argument('ply', nargs='?', help='输出 .ply（默认与输入同名）')
    args = parser.parse_args(argv)
    try:
        dst = convert(args.pcd, args.ply)
    except (OSError, ValueError) as exc:
        print(f'转换失败：{exc}', file=sys.stderr)
        return 2
    print(f'已生成：{dst}')
    return 0


if __name__ == '__main__':
    sys.setrecursionlimit(10000)
    raise SystemExit(main())
