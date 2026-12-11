"""合成数据 E2E（规格书 §8.3）：130 帧合成包全链路 < 60 s，证据包齐全可校验。"""
from __future__ import annotations

import json
import subprocess
import time
from pathlib import Path

import pytest
import yaml

from contracts.map_package import sha256
from tests.e2e.synthetic import build_synthetic_package

REPO_ROOT = Path(__file__).resolve().parents[2]
REQUIRED_DIRS = ('hba_export', 'logs', 'maps', 'eval')
METRIC_KEYS = {'points', 'mme', 'thickness_cm', 'planar'}


@pytest.fixture(scope='module')
def synthetic_package(tmp_path_factory):
    root = tmp_path_factory.mktemp('synth')
    return build_synthetic_package(root)


def test_synthetic_optimize_end_to_end(synthetic_package):
    bundle = synthetic_package / 'optimization'
    started = time.monotonic()
    result = subprocess.run(
        ['bash', str(REPO_ROOT / 'scripts' / 'optimize_map_package.sh'), 'run',
         '--package', str(synthetic_package), '--skip-loops', '--force'],
        capture_output=True, text=True, timeout=180)
    elapsed = time.monotonic() - started
    assert result.returncode == 0, result.stderr
    assert elapsed < 60.0, f'optimization took {elapsed:.1f}s (>60 s)'

    for name in REQUIRED_DIRS:
        assert (bundle / name).is_dir(), f'missing bundle dir {name}'
    for name in ('config.yaml', 'manifest.yaml', 'checksums.sha256', 'README.md'):
        assert (bundle / name).is_file(), f'missing bundle file {name}'
    for name in ('global_map_refined.ply',):
        assert (bundle / 'maps' / name).is_file()
    for name in ('metrics.txt', 'metrics.json'):
        assert (bundle / 'eval' / name).is_file()
    for name in ('pose.jsonl', 'stamps.txt', 'loops.jsonl', 'pose_pgo.json',
                 'pose_ba.json', 'pose_final.json'):
        assert (bundle / 'hba_export' / name).is_file(), f'missing hba_export/{name}'
    for log in ('pgo', 'ba', 'rebuild', 'eval'):
        assert (bundle / 'logs' / f'{log}.log').is_file()

    # checksums 行数 = bundle 文件数 - 1（排除自身）。
    files = [p for p in bundle.rglob('*') if p.is_file()]
    rows = (bundle / 'checksums.sha256').read_text(encoding='utf-8').splitlines()
    assert len(rows) == len(files) - 1
    for row in rows:
        digest, name = row.split('  ', 1)
        assert sha256(bundle / name) == digest

    manifest = yaml.safe_load((bundle / 'manifest.yaml').read_text(encoding='utf-8'))
    assert manifest['artifact_kind'] == 'map_optimization'
    for key in ('inputs', 'tool', 'params', 'results', 'metrics', 'files'):
        assert key in manifest

    metrics = json.loads((bundle / 'eval' / 'metrics.json').read_text(encoding='utf-8'))
    assert len(metrics) == 2, f'expected baseline+refined metrics, got {list(metrics)}'
    for record in metrics.values():
        assert set(record) == METRIC_KEYS

    # 空 loops.jsonl（--skip-loops 必须先写空文件，规格书 §9.6）。
    assert (bundle / 'hba_export' / 'loops.jsonl').read_text() == ''
