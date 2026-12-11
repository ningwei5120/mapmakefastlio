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
