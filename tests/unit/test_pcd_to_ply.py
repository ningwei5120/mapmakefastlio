"""scripts/pcd_to_ply.py 单测：PCD(ascii/binary) → PLY 往返与边界。"""
import importlib.util
from pathlib import Path

import numpy as np
import pytest

ROOT = Path(__file__).resolve().parents[2]
_spec = importlib.util.spec_from_file_location(
    'pcd_to_ply', ROOT / 'scripts' / 'pcd_to_ply.py')
pcd_to_ply = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(pcd_to_ply)


def _write_binary_pcd(path, arr):
    """arr: N×4 (x y z intensity) float32 → binary PCD。"""
    arr = np.asarray(arr, dtype='<f4')
    header = ('# .PCD v0.7 - Point Cloud Data file format\n'
              'VERSION 0.7\nFIELDS x y z intensity\nSIZE 4 4 4 4\n'
              'TYPE F F F F\nCOUNT 1 1 1 1\n'
              f'WIDTH {len(arr)}\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n'
              f'POINTS {len(arr)}\nDATA binary\n')
    record = np.dtype([('x', '<f4'), ('y', '<f4'), ('z', '<f4'), ('intensity', '<f4')])
    table = np.empty(len(arr), dtype=record)
    table['x'], table['y'], table['z'], table['intensity'] = \
        arr[:, 0], arr[:, 1], arr[:, 2], arr[:, 3]
    with open(path, 'wb') as f:
        f.write(header.encode())
        table.tofile(f)


def _read_ply(path):
    with open(path, 'rb') as f:
        header = b''
        while True:
            line = f.readline()
            header += line
            if line.strip() == b'end_header':
                break
        text = header.decode('utf-8')
        fields = [ln.split()[-1] for ln in text.splitlines() if ln.startswith('property float')]
        record = np.dtype([(name, '<f4') for name in fields])
        data = np.frombuffer(f.read(), dtype=record)
    return text, fields, data


def test_binary_pcd_roundtrip_preserves_xyz_and_intensity(tmp_path):
    arr = np.array([[1.0, 2.0, 3.0, 10.0],
                    [4.0, 5.0, 6.0, 20.0],
                    [-7.0, 8.0, -9.0, 30.0]], dtype='<f4')
    src = tmp_path / 'a.pcd'
    _write_binary_pcd(src, arr)
    dst = pcd_to_ply.convert(src)
    assert dst == src.with_suffix('.ply')
    _, fields, data = _read_ply(dst)
    assert fields == ['x', 'y', 'z', 'intensity']
    assert len(data) == 3
    np.testing.assert_allclose(data['x'], arr[:, 0])
    np.testing.assert_allclose(data['y'], arr[:, 1])
    np.testing.assert_allclose(data['z'], arr[:, 2])
    np.testing.assert_allclose(data['intensity'], arr[:, 3])


def test_ascii_pcd_with_reordered_fields_maps_by_name(tmp_path):
    src = tmp_path / 'ascii.pcd'
    src.write_text(
        '# .PCD v0.7\nVERSION 0.7\nFIELDS intensity x y z\nSIZE 4 4 4 4\n'
        'TYPE F F F F\nCOUNT 1 1 1 1\nWIDTH 2\nHEIGHT 1\n'
        'VIEWPOINT 0 0 0 1 0 0 0\nPOINTS 2\nDATA ascii\n'
        '99 1 2 3\n88 -4 5 -6\n', encoding='utf-8')
    dst = pcd_to_ply.convert(src)
    _, fields, data = _read_ply(dst)
    assert fields == ['x', 'y', 'z', 'intensity']
    np.testing.assert_allclose(data['x'], [1.0, -4.0])
    np.testing.assert_allclose(data['y'], [2.0, 5.0])
    np.testing.assert_allclose(data['z'], [3.0, -6.0])
    np.testing.assert_allclose(data['intensity'], [99.0, 88.0])


def test_pcd_without_intensity_emits_xyz_only_ply(tmp_path):
    src = tmp_path / 'xyz.pcd'
    src.write_text(
        '# .PCD v0.7\nVERSION 0.7\nFIELDS x y z\nSIZE 4 4 4\nTYPE F F F\n'
        'COUNT 1 1 1\nWIDTH 1\nHEIGHT 1\nVIEWPOINT 0 0 0 1 0 0 0\n'
        'POINTS 1\nDATA ascii\n1 2 3\n', encoding='utf-8')
    dst = pcd_to_ply.convert(src)
    _, fields, data = _read_ply(dst)
    assert fields == ['x', 'y', 'z']
    assert len(data) == 1


def test_compressed_pcd_reports_actionable_error(tmp_path):
    src = tmp_path / 'cz.pcd'
    src.write_bytes(b'# .PCD v0.7\nVERSION 0.7\nFIELDS x y z\nSIZE 4 4 4\n'
                    b'TYPE F F F\nCOUNT 1 1 1\nWIDTH 1\nHEIGHT 1\n'
                    b'POINTS 1\nDATA binary_compressed\n\x00\x00\x00\x00')
    with pytest.raises(ValueError, match='binary_compressed'):
        pcd_to_ply.convert(src)


def test_cli_main_writes_ply_and_returns_zero(tmp_path, capsys):
    arr = np.array([[0.0, 0.0, 0.0, 1.0]], dtype='<f4')
    src = tmp_path / 'cli.pcd'
    _write_binary_pcd(src, arr)
    out = tmp_path / 'cli_out.ply'
    code = pcd_to_ply.main([str(src), str(out)])
    assert code == 0
    assert out.is_file()
    assert '已生成' in capsys.readouterr().out


def test_cli_main_missing_file_returns_2(tmp_path, capsys):
    code = pcd_to_ply.main([str(tmp_path / 'nope.pcd')])
    assert code == 2
    assert '转换失败' in capsys.readouterr().err
