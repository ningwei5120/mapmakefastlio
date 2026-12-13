"""数据集描述目录（manifest.yaml）解析测试。

覆盖：绝对路径/相对路径/${WORKSPACE} 占位（祖先搜索与环境变量覆盖）、
缺字段、目标缺失、metadata.yaml 优先、两种都没有时明确报错、CLI dry-run。
"""
import json
from pathlib import Path

import pytest
import yaml

from pipeline.mapping.cli import main
from pipeline.mapping.preflight import (
    PreflightError, dataset_bag_reference, inspect_dataset,
)
from tests.unit.test_preflight import _topic, _write_bag


def _bag(root: Path) -> Path:
    return _write_bag(root, [
        _topic('/livox/lidar', 'livox_ros_driver2/msg/CustomMsg'),
        _topic('/livox/imu', 'sensor_msgs/msg/Imu'),
    ])


def _descriptor(root: Path, path_value: str) -> Path:
    desc = root / 'bags' / 'lab_loop_01'
    desc.mkdir(parents=True, exist_ok=True)
    (desc / 'manifest.yaml').write_text(yaml.safe_dump(
        {'name': 'lab_loop_01', 'path': path_value}), encoding='utf-8')
    return desc


def test_absolute_path(tmp_path):
    bag = _bag(tmp_path / 'bag_abs')
    desc = _descriptor(tmp_path, str(bag))
    info = inspect_dataset(desc)
    assert info.path == bag.resolve()
    assert info.source_mode == 'custom_lio'
    assert info.dataset_manifest == str((desc / 'manifest.yaml').resolve())


def test_workspace_placeholder_ancestor_search(tmp_path):
    ws = tmp_path / 'fastlivo2'
    bag = _bag(ws / 'mid360_recording_01')
    desc = _descriptor(ws, '${WORKSPACE}/mid360_recording_01')
    info = inspect_dataset(desc)
    assert info.path == bag.resolve()
    assert info.dataset_manifest


def test_workspace_placeholder_env_override(tmp_path, monkeypatch):
    other = tmp_path / 'other_ws'
    bag = _bag(other / 'rec_b')
    desc = _descriptor(tmp_path, '${WORKSPACE}/rec_b')
    monkeypatch.setenv('AGT_DATASET_WORKSPACE', str(other))
    info = inspect_dataset(desc)
    assert info.path == bag.resolve()


def test_relative_path(tmp_path):
    desc = _descriptor(tmp_path, 'rev/sub_bag')
    bag = _bag(desc / 'rev' / 'sub_bag')
    info = inspect_dataset(desc)
    assert info.path == bag.resolve()


def test_missing_target_rejected(tmp_path):
    desc = _descriptor(tmp_path, str(tmp_path / 'nope'))
    with pytest.raises(PreflightError, match='不存在'):
        inspect_dataset(desc)


def test_unresolvable_placeholder_rejected(tmp_path):
    desc = _descriptor(tmp_path, '${WORKSPACE}/never_exists')
    with pytest.raises(PreflightError, match='占位符'):
        inspect_dataset(desc)


def test_missing_path_field_rejected(tmp_path):
    desc = tmp_path / 'bags' / 'broken'
    desc.mkdir(parents=True)
    (desc / 'manifest.yaml').write_text(
        yaml.safe_dump({'name': 'broken'}), encoding='utf-8')
    with pytest.raises(PreflightError, match='path'):
        inspect_dataset(desc)


def test_metadata_yaml_has_priority(tmp_path):
    desc = _descriptor(tmp_path, str(tmp_path / 'ignored'))
    _bag(desc)  # 描述目录里同时放置真实 bag 数据 → 按 bag 处理
    info = inspect_dataset(desc)
    assert info.dataset_manifest == ''
    assert info.path == desc.resolve()


def test_neither_bag_nor_descriptor_rejected(tmp_path):
    empty = tmp_path / 'empty'
    empty.mkdir()
    with pytest.raises(PreflightError, match='也不是数据集描述目录'):
        inspect_dataset(empty)


def test_cli_dry_run_on_descriptor(tmp_path, capsys):
    bag = _bag(tmp_path / 'cli_bag')
    desc = _descriptor(tmp_path, str(bag))
    out = tmp_path / 'run_out'
    code = main([str(desc), str(out), '--dry-run', '--no-rviz'])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan['bag'] == str(bag.resolve())
    assert plan['dataset_descriptor'] == str(desc.resolve())
    assert plan['dataset_manifest'].endswith('manifest.yaml')
    assert not out.exists()


def test_cli_rejects_output_inside_descriptor(tmp_path, capsys):
    bag = _bag(tmp_path / 'cli_bag2')
    desc = _descriptor(tmp_path, str(bag))
    code = main([str(desc), str(desc / 'output'), '--dry-run', '--no-rviz'])
    assert code == 2
    assert 'read-only input' in capsys.readouterr().err
