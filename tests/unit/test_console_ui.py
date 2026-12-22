"""建图控制台 UI 自动化测试（offscreen，无显示器）。

覆盖：
- 全部按钮/控件存在（在线传感器与数据集两种模式的所有操作按钮）；
- live / bag / optimize 三组参数构建逻辑；
- dry-run 预览参数追加。
"""
import json
import os
from pathlib import Path

os.environ.setdefault('QT_QPA_PLATFORM', 'offscreen')

import pytest  # noqa: E402

pytest.importorskip('PyQt5.QtWidgets')

from PyQt5.QtWidgets import QApplication, QPushButton  # noqa: E402

from apps.console.agt_map_console.app import Console  # noqa: E402


@pytest.fixture(scope='session')
def qapp():
    app = QApplication.instance() or QApplication([])
    yield app


@pytest.fixture()
def window(qapp):
    return Console()


REQUIRED_BUTTONS = (
    '预览计划（dry-run）', '开始建图', '停止', '结束录制（在线）', '打开输出目录',
    '运行优化', '停止优化', '查看指标', '校验证据包', '打开证据包',
    '刷新话题', '检测传感器 IP', '打开传感器', '打开 RViz', '关闭所有 ROS 节点',
    '选择位置', '选择配置', '选择数据集', '选择包',
)


def test_all_buttons_present(window):
    texts = {button.text() for button in window.findChildren(QPushButton)}
    missing = [name for name in REQUIRED_BUTTONS if name not in texts]
    assert not missing, f'missing buttons: {missing}'


def test_three_modes_in_combo(window):
    assert [window.mode_combo.itemData(i) for i in range(window.mode_combo.count())] == \
        ['live', 'record', 'bag', 'optimize']


def test_live_widgets_present(window):
    for name in ('livox_edit', 'robot_combo', 'freq_combo', 'frame_edit',
                 'duration_spin', 'stall_spin', 'record_topics_edit'):
        assert hasattr(window, name), f'missing live widget: {name}'
    assert window.freq_combo.count() == 4


def test_optimize_widgets_present(window):
    for name in ('package_edit', 'voxel_spin', 'eval_voxel_spin', 'skip_loops_check',
                 'ascii_check', 'force_check'):
        assert hasattr(window, name), f'missing optimize widget: {name}'


def test_mode_switch_visibility(window):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('live'))
    assert window.live_group.isVisibleTo(window)
    assert not window.optimize_group.isVisibleTo(window)
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('optimize'))
    assert window.optimize_group.isVisibleTo(window)
    assert not window.live_group.isVisibleTo(window)


def test_record_mode_visibility_and_button_text(window):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('record'))
    assert window.live_group.isVisibleTo(window)      # 复用在线传感器设置
    assert window.output_group.isVisibleTo(window)
    assert window.preview_button.isVisibleTo(window)
    assert window.start_button.isVisibleTo(window)
    assert window.stop_button.isVisibleTo(window)
    assert window.finish_button.isVisibleTo(window)
    assert not window.mask_group.isVisibleTo(window)  # 录制不屏蔽
    assert not window.rviz_check.isVisibleTo(window)  # 仅录制无建图话题
    assert not window.pgo_check.isVisibleTo(window)
    assert window.start_button.text() == '开始录制数据集'
    window.mode_combo.setCurrentIndex(0)
    assert window.start_button.text() == '开始建图'


def test_record_arguments(window, tmp_path):
    from tests.unit.test_live_source import _config
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('record'))
    window.livox_edit.setText(str(_config(tmp_path)))
    window.output_edit.setText(str(tmp_path / 'rec_out'))
    window.mask_check.setChecked(True)  # 录制模式必须忽略掩码
    window.rviz_check.setChecked(True)
    window.pgo_check.setChecked(True)
    args = window._build_mapping_arguments()
    assert args is not None
    joined = ' '.join(args)
    assert '--live' in joined
    assert '--record-only' in joined
    assert '--lidar-mask' not in joined
    assert '--rviz' not in joined and '--no-rviz' not in joined
    assert '--pgo' not in joined and '--no-pgo' not in joined
    dry = window._build_mapping_arguments(dry_run=True)
    assert dry[-1] == '--dry-run'


def test_bag_arguments(window, tmp_path):
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('bag'))
    bag = tmp_path / 'bag'
    bag.mkdir()
    window.bag_edit.setText(str(bag))
    window.output_edit.setText(str(tmp_path / 'out'))
    window.rate_spin.setValue(2.0)
    window.pgo_check.setChecked(False)
    window.mask_check.setChecked(True)
    args = window._build_mapping_arguments()
    assert args is not None
    assert args[0].endswith('scripts/run_mapping.sh')
    assert args[1] == str(bag)
    assert args[2] == str(tmp_path / 'out')
    joined = ' '.join(args)
    assert '--rate 2' in joined
    assert '--no-pgo' in joined
    assert '--lidar-mask' in joined
    assert '--setup' in joined
    dry = window._build_mapping_arguments(dry_run=True)
    assert dry[-1] == '--dry-run'


def test_mask_argument_uses_equals_form_and_parses(window, tmp_path):
    """屏蔽方位下界默认是负数；用空格形式会被 argparse 当成选项（旧 UI 的 bug）。"""
    from pipeline.mapping.cli import normalize_negative_values, parser
    from tests.unit.test_live_source import _config
    window.mode_combo.setCurrentIndex(0)
    window.livox_edit.setText(str(_config(tmp_path)))
    window.mask_check.setChecked(True)
    window.az_min.setValue(-51.0)
    args = window._build_mapping_arguments()
    assert args is not None
    mask_args = [a for a in args if a.startswith('--lidar-mask=')]
    assert len(mask_args) == 1
    assert '-51,40,-20,20,0,3' in mask_args[0]
    # 空格形式单独传也要能被 CLI 归一化后正确解析
    parsed = parser().parse_args(normalize_negative_values(
        ['--live', '--lidar-mask', '-51,40,-20,20,0,3', '--dry-run']))
    assert parsed.lidar_mask == '-51,40,-20,20,0,3'


def test_live_arguments(window, tmp_path):
    from tests.unit.test_live_source import _config
    window.mode_combo.setCurrentIndex(0)
    config = _config(tmp_path)
    window.livox_edit.setText(str(config))
    window.output_edit.setText(str(tmp_path / 'live_out'))
    window.duration_spin.setValue(30.0)
    window.stall_spin.setValue(8.0)
    window.record_topics_edit.setText('/tf,/clock')
    args = window._build_mapping_arguments()
    assert args is not None
    joined = ' '.join(args)
    assert '--live' in joined
    assert f'--livox-config {config}' in joined
    assert '--robot bunker_v1' in joined
    assert '--publish-freq 10' in joined
    assert '--duration 30' in joined
    assert '--sensor-stall-seconds 8' in joined
    assert '--record-topics /tf,/clock' in joined


def test_live_requires_config(window, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: None)
    window.mode_combo.setCurrentIndex(0)
    window.livox_edit.setText('')
    assert window._build_mapping_arguments() is None


def test_optimize_arguments(window, tmp_path):
    package = tmp_path / 'map_package'
    (package / 'patches').mkdir(parents=True)
    window.package_edit.setText(str(package))
    window.voxel_spin.setValue(0.2)
    window.eval_voxel_spin.setValue(0.3)
    window.skip_loops_check.setChecked(True)
    window.ascii_check.setChecked(True)
    window.force_check.setChecked(True)
    args = window._build_optimize_arguments()
    assert args is not None
    assert args[0].endswith('scripts/optimize_map_package.sh')
    joined = ' '.join(args)
    assert 'run --package' in joined
    assert '--voxel 0.2' in joined
    assert '--eval-voxel 0.3' in joined
    assert '--skip-loops' in joined and '--ascii' in joined and '--force' in joined


def test_optimize_requires_package(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: None)
    window.package_edit.setText('/nonexistent/pkg')
    assert window._build_optimize_arguments() is None


def test_sensor_toggle_warns_without_config(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    captured = {}
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.__setitem__('text', text))
    window.mode_combo.setCurrentIndex(0)
    window.livox_edit.setText('')
    window._toggle_sensor()
    assert 'Livox 配置' in captured['text'] and 'configs/livox' in captured['text']
    assert window.sensor_process is None
    assert window.sensor_button.text() == '打开传感器'


def test_sensor_toggle_blocked_during_mapping(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    captured = {}
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.__setitem__('text', text))
    window.process = object()  # 模拟建图会话运行中
    try:
        window._toggle_sensor()
    finally:
        window.process = None
    assert '建图会话进行中' in captured['text']
    assert window.sensor_process is None


def test_sensor_command_uses_driver_params(window, monkeypatch, tmp_path):
    from apps.console.agt_map_console.app import Console
    from tests.unit.test_live_source import _config
    config = _config(tmp_path)
    window.livox_edit.setText(str(config))
    # 用确定性的“本机网卡”判定，避免依赖测试机雷达网卡是否在线。
    monkeypatch.setattr(Console, '_host_ip_owned', staticmethod(lambda ip: True))
    window.freq_combo.setCurrentText('10')
    window.frame_edit.setText('livox_frame')
    command = window._sensor_command()
    assert command is not None
    assert 'livox_ros_driver2_node' in command
    assert '-p xfer_format:=1' in command
    assert '-p multi_topic:=0' in command
    assert '-p publish_freq:=10' in command
    assert f'user_config_path:={config}' in command
    # domain 由 QProcess 环境变量注入（ROS_DOMAIN_ID=89），不在命令串里
    assert 'ROS_DOMAIN_ID' not in command


def test_sensor_command_warns_without_config(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: None)
    window.livox_edit.setText('/nonexistent/livox.json')
    assert window._sensor_command() is None


def test_sensor_command_warns_when_host_ip_not_local(window, monkeypatch, tmp_path):
    """官方默认模板 host 192.168.1.5 不属于本机时应给出明确警告而不是 bind failed。"""
    from PyQt5.QtWidgets import QMessageBox
    captured = {}
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.__setitem__('text', text))
    config = tmp_path / 'MID360s_default.json'
    config.write_text(json.dumps({
        'lidar_summary_info': {'lidar_type': 8},
        'Mid360s': {'host_net_info': [{'host_ip': '192.0.2.1'}]},  # TEST-NET，必不属于本机
        'lidar_configs': [{'ip': '192.168.1.12'}],
    }), encoding='utf-8')
    window.livox_edit.setText(str(config))
    assert window._sensor_command() is None
    assert '192.0.2.1' in captured['text'] and '不属于本机' in captured['text']
    assert 'MID360s_lab_config.json' in captured['text']


def test_livox_host_ip_parses_object_and_list_sections(window):
    assert window._livox_host_ip(
        str(Path(__file__).resolve().parents[2] / 'configs' / 'livox' / 'MID360_config.json')
    ) == '192.168.1.5'
    assert window._livox_host_ip(
        str(Path(__file__).resolve().parents[2] / 'configs' / 'livox' / 'MID360s_lab_config.json')
    ) == '192.168.1.50'
    assert window._livox_host_ip(
        str(Path(__file__).resolve().parents[2] / 'configs' / 'livox' / 'AVIA_config.json')
    ) == '192.168.1.5'


def test_host_ip_owned_loopback(window):
    assert window._host_ip_owned('127.0.0.1')
    assert not window._host_ip_owned('192.0.2.1')


def test_probe_sensor_ip_reports_ok(window, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QMessageBox
    import apps.console.agt_map_console.app as app_module
    captured = {}
    monkeypatch.setattr(QMessageBox, 'information',
                        lambda parent, title, text, *a, **k: captured.update(
                            title=str(title), text=str(text)) or QMessageBox.Ok)
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.update(
                            warning=str(text)) or QMessageBox.Ok)
    monkeypatch.setattr(app_module, 'probe_sensor_ip', lambda config: {
        'config': str(config), 'section': 'Mid360s',
        'host_ip': '192.168.1.50', 'lidar_ip': '192.168.1.179',
        'host_owned': True, 'interface': 'enx0',
        'lidar': {'dev': 'enx0', 'mac': 'ec:72:f7:da:ab:0b', 'state': 'REACHABLE'},
        'neighbors': [], 'problems': [], 'ok': True,
    })
    config = tmp_path / 'c.json'
    config.write_text('{}', encoding='utf-8')
    window.livox_edit.setText(str(config))
    window._probe_sensor_ip()
    assert '检测通过' in captured['title']
    assert 'ec:72:f7:da:ab:0b' in captured['text']
    assert 'warning' not in captured
    assert '检测传感器 IP' in window.log.toPlainText()


def test_probe_sensor_ip_reports_problem(window, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QMessageBox
    import apps.console.agt_map_console.app as app_module
    captured = {}
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.__setitem__(
                            'text', text) or QMessageBox.Ok)
    monkeypatch.setattr(app_module, 'probe_sensor_ip', lambda config: {
        'config': str(config), 'section': 'Mid360s',
        'host_ip': '192.168.1.5', 'lidar_ip': '192.168.1.12',
        'host_owned': False, 'interface': None, 'lidar': None,
        'neighbors': [], 'ok': False,
        'problems': ['host IP 192.168.1.5 不属于本机任何网卡'],
    })
    config = tmp_path / 'c.json'
    config.write_text('{}', encoding='utf-8')
    window.livox_edit.setText(str(config))
    window._probe_sensor_ip()
    assert '192.168.1.5' in captured['text'] and '不属于本机' in captured['text']


def test_probe_sensor_ip_warns_without_config(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'warning', lambda *a, **k: QMessageBox.Ok)
    window.livox_edit.setText('')
    window._probe_sensor_ip()  # 不抛异常即可


def test_output_dir_problem_detects_nonempty_and_allows_new(window, tmp_path):
    window.output_edit.setText(str(tmp_path / 'new_run'))
    assert window._output_dir_problem() is None  # 尚不存在 → 可以
    empty = tmp_path / 'empty_dir'
    empty.mkdir()
    window.output_edit.setText(str(empty))
    assert window._output_dir_problem() is None  # 空目录 → 可以
    window.output_edit.setText('')  # 留空自动时间戳目录 → 可以
    assert window._output_dir_problem() is None
    used = tmp_path / 'used'
    used.mkdir()
    (used / 'session.json').write_text('{}', encoding='utf-8')
    window.output_edit.setText(str(used))
    problem = window._output_dir_problem()
    assert '非空' in problem and str(used) in problem and '时间戳' in problem
    not_dir = tmp_path / 'file.txt'
    not_dir.write_text('x', encoding='utf-8')
    window.output_edit.setText(str(not_dir))
    assert '不是目录' in window._output_dir_problem()


def test_output_dir_problem_matches_cli_preflight_rules(window, tmp_path):
    """与 preflight.check_output 全部拒绝规则对齐：引号/反斜杠、落在输入内、父路径非目录。"""
    # 含引号/反斜杠 → 拒绝
    window.output_edit.setText(str(tmp_path / 'a"b'))
    assert '引号' in window._output_dir_problem()
    window.output_edit.setText(str(tmp_path / 'a\\b'))
    assert '反斜杠' in window._output_dir_problem()
    # 输出落在只读输入 bag 内（bag 模式）→ 拒绝
    bag = tmp_path / 'bag'
    bag.mkdir()
    window.mode_combo.setCurrentIndex(window.mode_combo.findData('bag'))
    window.bag_edit.setText(str(bag))
    window.output_edit.setText(str(bag / 'out'))
    assert '只读输入' in window._output_dir_problem()
    window.output_edit.setText(str(bag))  # 与 bag 相同 → 拒绝
    assert '只读输入' in window._output_dir_problem()
    window.output_edit.setText(str(tmp_path / 'outside'))  # bag 之外 → 可以
    assert window._output_dir_problem() is None
    # 父路径是文件（不是目录）→ 拒绝
    blocker = tmp_path / 'blocker'
    blocker.write_text('x', encoding='utf-8')
    window.mode_combo.setCurrentIndex(0)  # 回 live，_input_path 为 None
    window.output_edit.setText(str(blocker / 'child'))
    assert '父路径不是目录' in window._output_dir_problem()


def test_start_blocked_when_output_not_empty(window, monkeypatch, tmp_path):
    from PyQt5.QtWidgets import QMessageBox
    from tests.unit.test_live_source import _config
    captured = {}
    monkeypatch.setattr(QMessageBox, 'warning',
                        lambda parent, title, text, *a, **k: captured.__setitem__(
                            'text', text) or QMessageBox.Ok)
    window.mode_combo.setCurrentIndex(0)
    window.livox_edit.setText(str(_config(tmp_path)))
    used = tmp_path / 'data'
    used.mkdir()
    (used / 'session.json').write_text('{}', encoding='utf-8')
    window.output_edit.setText(str(used))
    assert window._build_mapping_arguments() is None
    assert '非空' in captured['text']
    assert window._build_mapping_arguments(dry_run=True) is None  # 预览同样拦截


def test_sensor_button_disabled_while_mapping(window):
    window.process = object()  # 模拟建图会话运行中
    window._sync_sensor_button()
    assert not window.sensor_button.isEnabled()
    window.process = None
    window._sync_sensor_button()
    assert window.sensor_button.isEnabled()


def test_kill_ros_nodes_resets_ui_state(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    from PyQt5.QtCore import QProcess

    class FakeProc:
        def __init__(self):
            self.terminated = False
            self.killed = False

        def processId(self):
            return 999999999  # 不存在的 pid → os.kill 抛 ProcessLookupError → 走 terminate

        def terminate(self):
            self.terminated = True

        def kill(self):
            self.killed = True

        def state(self):
            return QProcess.NotRunning

    calls = []
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.Yes)
    monkeypatch.setattr(QProcess, 'execute', staticmethod(lambda *a, **k: calls.append(a)))
    rviz, optimize, sensor = FakeProc(), FakeProc(), FakeProc()
    window.rviz_process = rviz
    window.optimize_process = optimize
    window.sensor_process = sensor
    window.rviz_button.setText('关闭 RViz')
    window.optimize_start_button.setEnabled(False)
    window.optimize_stop_button.setEnabled(True)
    window.mode_combo.setEnabled(False)
    window._kill_ros_nodes()
    assert window.rviz_process is None and rviz.terminated
    assert window.optimize_process is None and optimize.terminated
    assert window.sensor_process is None and sensor.terminated
    assert window.rviz_button.text() == '打开 RViz'
    assert window.optimize_start_button.isEnabled()
    assert not window.optimize_stop_button.isEnabled()
    assert window.mode_combo.isEnabled()
    assert window.state_label.text() == '空闲'
    assert calls, '应执行 pkill 清理残留节点'


def test_kill_ros_nodes_cancel_does_nothing(window, monkeypatch):
    from PyQt5.QtWidgets import QMessageBox
    monkeypatch.setattr(QMessageBox, 'question', lambda *a, **k: QMessageBox.No)
    before = window.log.toPlainText()
    window._kill_ros_nodes()
    assert window.log.toPlainText() == before


def test_open_output_falls_back_to_detected_timestamp_dir(window, monkeypatch, tmp_path):
    from PyQt5.QtGui import QDesktopServices
    captured = []
    monkeypatch.setattr(QDesktopServices, 'openUrl', staticmethod(lambda url: captured.append(url)))
    run = tmp_path / 'auto_run'
    run.mkdir()
    (run / 'session.json').write_text('{}', encoding='utf-8')
    window.output_edit.setText('')
    window.log.setPlainText(f'Output: {run}\nRaw bag: {run / "raw_bag"}')
    window._open_output()
    assert captured and captured[0].toLocalFile() == str(run)


def test_stop_optimize_reports_stopped_not_failed(window):
    class FakeProc:
        def terminate(self):
            pass

    window.optimize_process = FakeProc()
    window._stop_optimize()
    assert window._optimize_cancelled is True
    window.optimize_process = None
    window._optimize_finished(-15, None)
    assert window.state_label.text() == '已停止优化'
    assert window._optimize_cancelled is False
    assert window.sensor_button.text() == '打开传感器'
