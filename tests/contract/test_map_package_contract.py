"""map_package 契约测试（规格书 §8.2）：齐全性、篡改、路径逃逸、容差。"""
from __future__ import annotations

import yaml
import numpy as np
import pytest

from contracts.map_package import (
    PackageError, reprojection_tolerance, sha256, verify_map_package,
)
from tests.e2e.synthetic import build_synthetic_package


@pytest.fixture(scope='module')
def package(tmp_path_factory):
    return build_synthetic_package(tmp_path_factory.mktemp('contract_synth'), keyframes=8)


def test_written_package_verifies(package):
    report = verify_map_package(package)
    assert report['status'] == 'PASS'
    assert report['keyframes'] == 8
    assert report['backend_id'] == 'fast_livo2_lio'


def test_tampered_patch_rejected(package, tmp_path):
    import shutil
    target = tmp_path / 'tampered'
    shutil.copytree(package, target)
    patch = target / 'patches' / '3.pcd'
    payload = bytearray(patch.read_bytes())
    payload[-1] ^= 0xFF
    patch.write_bytes(bytes(payload))
    with pytest.raises(PackageError, match='checksum mismatch'):
        verify_map_package(target)


def test_missing_file_rejected(package, tmp_path):
    import shutil
    target = tmp_path / 'missing'
    shutil.copytree(package, target)
    (target / 'calibration.yaml').unlink()
    with pytest.raises(PackageError, match='missing required entries'):
        verify_map_package(target)


def test_manifest_tamper_rejected(package, tmp_path):
    import shutil
    target = tmp_path / 'manifest_tamper'
    shutil.copytree(package, target)
    manifest = yaml.safe_load((target / 'manifest.yaml').read_text())
    manifest['files']['poses.txt'] = '0' * 64
    (target / 'manifest.yaml').write_text(yaml.safe_dump(manifest))
    with pytest.raises(PackageError, match='manifest payload checksum mismatch|checksum mismatch'):
        verify_map_package(target)


def test_checksum_path_escape_rejected(package, tmp_path):
    import shutil
    target = tmp_path / 'escape'
    shutil.copytree(package, target)
    rows = (target / 'checksums.sha256').read_text().splitlines()
    rows.append(f"{'0' * 64}  ../evil.pcd")
    (target / 'checksums.sha256').write_text('\n'.join(rows) + '\n')
    with pytest.raises(PackageError, match='unsafe or repeated checksum path'):
        verify_map_package(target)


def test_bad_pose_syntax_rejected(package, tmp_path):
    import shutil
    target = tmp_path / 'bad_pose'
    shutil.copytree(package, target)
    lines = (target / 'poses.txt').read_text().splitlines()
    lines[2] = 'banana 1 2 3'
    (target / 'poses.txt').write_text('\n'.join(lines) + '\n')
    # 同步更新 manifest 与校验和，让失败点落在位姿语法而不是哈希上。
    pose_digest = sha256(target / 'poses.txt')
    manifest = yaml.safe_load((target / 'manifest.yaml').read_text())
    manifest['files']['poses.txt'] = pose_digest
    (target / 'manifest.yaml').write_text(yaml.safe_dump(manifest))
    manifest_digest = sha256(target / 'manifest.yaml')
    rows = []
    for row in (target / 'checksums.sha256').read_text().splitlines():
        old, name = row.split('  ', 1)
        if name == 'poses.txt':
            old = pose_digest
        elif name == 'manifest.yaml':
            old = manifest_digest
        rows.append(f'{old}  {name}')
    (target / 'checksums.sha256').write_text('\n'.join(rows) + '\n')
    with pytest.raises(PackageError, match='pose format mismatch'):
        verify_map_package(target)


def test_reprojection_tolerance_scale_aware():
    """tol = max(5e-6, 4·ulp_f32(max|coord|))（规格书 §9.3）。"""
    assert reprojection_tolerance(1.0) == pytest.approx(
        max(5e-6, 4 * float(np.spacing(np.float32(1.0)))))
    small = reprojection_tolerance(0.001)
    large = reprojection_tolerance(280.0)
    assert small >= 5e-6 and large >= small
    # 1433 帧真实包实测最大偏差 1.47e-05 m，280 m 尺度容差必须覆盖它。
    assert large >= 1.47e-05
