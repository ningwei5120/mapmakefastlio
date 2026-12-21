"""CLI 在线模式单测：--live --dry-run 的计划输出（无需 ROS 节点）。"""
import json

import pytest

from pipeline.mapping.cli import main
from tests.unit.test_live_source import _config


def test_live_dry_run_plan(tmp_path, capsys):
    config = _config(tmp_path)
    output = tmp_path / 'run1'
    code = main(['--live', '--livox-config', str(config), str(output), '--dry-run'])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan['mode'] == 'dry-run'
    assert plan['livox_config'] == str(config.resolve())
    assert plan['host_ip'] == '192.168.1.50'
    assert plan['lidar_ip'] == '192.168.1.150'
    assert plan['output'] == str(output.resolve())
    assert plan['raw_bag'] == str(output.resolve() / 'raw_bag')
    assert 'mapping_live_mid360.launch.py' in ' '.join(plan['command'])
    assert plan['robot'] == 'bunker_v1'
    assert 'network_hint' in plan


def test_live_requires_livox_config(tmp_path, capsys):
    code = main(['--live', '--dry-run', str(tmp_path / 'run2')])
    assert code == 2
    assert '--livox-config' in capsys.readouterr().err


def test_live_rejects_two_positionals(tmp_path, capsys):
    code = main(['--live', '--livox-config', str(_config(tmp_path)),
                 str(tmp_path / 'a'), str(tmp_path / 'b'), '--dry-run'])
    assert code == 2
    assert 'does not take a bag' in capsys.readouterr().err


def test_live_positional_is_output(tmp_path, capsys):
    out = tmp_path / 'live_out'
    code = main(['--live', '--livox-config', str(_config(tmp_path)), str(out),
                 '--dry-run'])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan['output'] == str(out.resolve())


def test_record_only_dry_run_plan(tmp_path, capsys):
    config = _config(tmp_path)
    out = tmp_path / 'dataset_out'
    code = main(['--live', '--record-only', '--livox-config', str(config), str(out),
                 '--dry-run'])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert plan['record_only'] is True
    assert plan['mode'] == 'dry-run'
    assert plan['raw_bag'] == str(out.resolve() / 'raw_bag')
    assert 'mapping_record_only.launch.py' in ' '.join(plan['command'])


def test_record_only_rejects_mapping_only_options(tmp_path, capsys):
    config = _config(tmp_path)
    out = tmp_path / 'dataset_out2'
    assert main(['--live', '--record-only', '--pgo', '--livox-config', str(config),
                 str(out), '--dry-run']) == 2
    assert '--pgo does not apply' in capsys.readouterr().err
    assert main(['--live', '--record-only', '--lidar-mask', '-51,40,-20,20,0,3',
                 '--livox-config', str(config), str(out), '--dry-run']) == 2
    assert '--lidar-mask only filters' in capsys.readouterr().err


def test_lidar_mask_negative_value_is_normalized(tmp_path, capsys):
    """旧 UI bug：屏蔽方位下界默认负数，`--lidar-mask -51,...` 会被 argparse 当成选项。"""
    config = _config(tmp_path)
    out = tmp_path / 'mask_out'
    code = main(['--live', '--livox-config', str(config), str(out),
                 '--lidar-mask', '-51,40,-20,20,0,3', '--dry-run'])
    assert code == 0
    plan = json.loads(capsys.readouterr().out)
    assert 'lidar_mask:=-51,40,-20,20,0,3' in ' '.join(plan['command'])
