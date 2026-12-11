"""AGT Map Console：建图控制台（PyQt5），数据集回放建图的操作界面。

从源仓库 `apps/agt_mapping_console`（commit 5f5b815）精简迁入：实时传感器
模式不在本项目范围（规格书非目标），保留 rosbag2 回放建图入口。

窗口是已验证 CLI 管线（scripts/run_mapping.sh）的薄前端，绝不绕过 preflight、
会话锁或 artifact 校验。
"""
from __future__ import annotations

import json
import os
import shlex
import sys
from pathlib import Path

from PyQt5.QtCore import QProcess, QProcessEnvironment, Qt, QTimer, QUrl
from PyQt5.QtGui import QDesktopServices
from PyQt5.QtWidgets import (
    QApplication, QCheckBox, QComboBox, QDoubleSpinBox, QFileDialog, QGroupBox,
    QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem, QMainWindow,
    QMessageBox, QPushButton, QScrollArea, QSplitter, QTextEdit, QVBoxLayout,
    QWidget, QGridLayout,
)

STYLE = """
QMainWindow, QWidget { background: #141821; color: #d8dee9; }
QScrollArea { border: none; }
QGroupBox {
  background: #1b2029; border: 1px solid #2c3440; border-radius: 10px;
  margin-top: 14px; padding: 14px 10px 10px 10px; font-weight: 600;
}
QGroupBox::title { subcontrol-origin: margin; left: 12px; padding: 0 6px; color: #7aa2f7; }
QLabel { font-size: 13px; }
QLabel#title { font-size: 20px; font-weight: 700; color: #7aa2f7; }
QLabel#subtitle { color: #6b7486; font-size: 12px; }
QLabel#state { padding: 4px 10px; border-radius: 6px; background: #223042; color: #9ece6a; font-weight: 600; }
QLineEdit, QComboBox, QDoubleSpinBox {
  background: #0f131a; border: 1px solid #2c3440; border-radius: 6px;
  padding: 6px 8px; selection-background-color: #3d59a1;
}
QLineEdit:focus, QComboBox:focus, QDoubleSpinBox:focus { border-color: #7aa2f7; }
QPushButton {
  background: #2c3440; border: 1px solid #36415a; border-radius: 8px;
  padding: 8px 16px; font-weight: 600;
}
QPushButton:hover { background: #36415a; }
QPushButton:disabled { color: #5c6472; background: #1b2029; }
QPushButton#start { background: #2a4a35; border-color: #3f7a51; color: #9ece6a; }
QPushButton#start:hover { background: #356045; }
QPushButton#start:disabled { background: #1f2a24; color: #4a5a50; }
QPushButton#stop { background: #4a2a2f; border-color: #7a3f48; color: #f7768e; }
QPushButton#stop:hover { background: #603540; }
QPushButton#stop:disabled { background: #2a1f22; color: #5a4a4e; }
QPushButton#danger { background: #3a2a1f; border-color: #7a5a3f; color: #e0af68; }
QPushButton#danger:hover { background: #4a3828; }
QPushButton#accent { background: #22304a; border-color: #3d5a8a; color: #7aa2f7; }
QPushButton#accent:hover { background: #2c3e60; }
QListWidget { background: #0f131a; border: 1px solid #2c3440; border-radius: 6px; }
QListWidget::item { padding: 4px; }
QTextEdit { background: #0f131a; border: 1px solid #2c3440; border-radius: 6px; font-family: monospace; }
QCheckBox { spacing: 8px; }
QCheckBox::indicator { width: 16px; height: 16px; border-radius: 4px; border: 1px solid #36415a; background: #0f131a; }
QCheckBox::indicator:checked { background: #7aa2f7; border-color: #7aa2f7; }
QSplitter::handle { background: #2c3440; width: 4px; }
"""

# Known processes started by a mapping session; used by the cleanup button.
ROS_NODE_PATTERNS = (
    'fastlivo_mapping', 'mapping_frontend_adapter_node', 'frontend_map_exporter',
    'mapping_wait_ready', 'mapping_export_verified', 'mapping_live_supervisor',
    'pgo_backend_node', 'pgo_node', 'lidar_mask_node', 'mid360_adapter_node',
    'rosbag2_player', 'ros2 bag record', 'mapping_imu_accel_scaler',
    'agt_mapping_rviz', 'rviz2',
)


def repository_root() -> Path:
    env = os.environ.get('AGT_MAPPING_REPOSITORY')
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[3]


def setup_script(root: Path) -> str:
    return str(root / 'install' / 'setup.bash')


class MaskPreview(QWidget):
    """Small top-down sketch of the suppressed azimuth/range window."""

    def __init__(self):
        super().__init__()
        self.setMinimumSize(160, 160)
        self.window = {'azimuth_min': -40.0, 'azimuth_max': 40.0,
                       'range_max': 3.0, 'enabled': True}

    def set_window(self, window, enabled):
        self.window = dict(window)
        self.window['enabled'] = enabled
        self.update()

    def paintEvent(self, _event):
        from PyQt5.QtGui import QPainter, QPen, QColor
        from PyQt5.QtCore import QPointF, QRectF
        painter = QPainter(self)
        painter.setRenderHint(QPainter.Antialiasing)
        side = max(40, min(self.width(), self.height()) - 12)
        rect = QRectF((self.width() - side) / 2, (self.height() - side) / 2, side, side)
        painter.setPen(QPen(QColor('#2c3440'), 1))
        painter.setBrush(QColor('#0f131a'))
        painter.drawEllipse(rect)
        center = rect.center()
        painter.setPen(QPen(QColor('#7aa2f7'), 2))
        painter.drawLine(QPointF(center.x(), center.y()),
                         QPointF(center.x() + side / 2 - 4, center.y()))
        if self.window.get('enabled'):
            start = self.window['azimuth_min']
            end = self.window['azimuth_max']
            span = end - start if end >= start else end + 360.0 - start
            radius = side / 2 * min(1.0, max(0.15, self.window['range_max'] / 10.0))
            painter.setPen(Qt.NoPen)
            painter.setBrush(QColor(255, 89, 51, 90))
            painter.drawPie(QRectF(center.x() - radius, center.y() - radius,
                                   radius * 2, radius * 2),
                            int(start * 16), int(span * 16))
        painter.end()


class Console(QMainWindow):
    def __init__(self):
        super().__init__()
        self.setWindowTitle('AGT Mapping Console')
        self.setMinimumSize(980, 640)
        self.resize(1240, 820)
        self.process: QProcess | None = None
        self.rviz_process: QProcess | None = None
        self._topic_proc: QProcess | None = None
        self.root = repository_root()
        self._build_ui()
        self._timer = QTimer(self)
        self._timer.timeout.connect(self._poll_session)
        self._timer.start(1000)

    # ---------- layout ----------
    def _build_ui(self):
        central = QWidget()
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QScrollArea.NoFrame)
        scroll.setWidget(central)
        self.setCentralWidget(scroll)
        outer = QVBoxLayout(central)
        outer.setContentsMargins(18, 14, 18, 14)
        outer.setSpacing(10)

        header = QHBoxLayout()
        titles = QVBoxLayout()
        title = QLabel('AGT Mapping Console')
        title.setObjectName('title')
        subtitle = QLabel('MID360 实时建图 / 数据集回放 · 可选 PGO · 原始数据录制 · RViz 实时观看')
        subtitle.setObjectName('subtitle')
        titles.addWidget(title)
        titles.addWidget(subtitle)
        header.addLayout(titles, 1)
        self.state_label = QLabel('空闲')
        self.state_label.setObjectName('state')
        header.addWidget(self.state_label, 0, Qt.AlignTop)
        outer.addLayout(header)

        body = QSplitter(Qt.Horizontal)
        body.setChildrenCollapsible(False)
        outer.addWidget(body, 1)

        # ----- left column (scrollable) -----
        left_scroll = QScrollArea()
        left_scroll.setWidgetResizable(True)
        left_scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
        left_body = QWidget()
        left_layout = QVBoxLayout(left_body)
        left_layout.setContentsMargins(0, 0, 8, 0)
        left_layout.setSpacing(10)
        left_layout.addWidget(self._mode_group())
        left_layout.addWidget(self._output_group())
        left_layout.addWidget(self._mask_group())
        left_layout.addWidget(self._bag_group())
        left_layout.addWidget(self._actions_group())
        left_layout.addStretch(1)
        left_scroll.setWidget(left_body)
        body.addWidget(left_scroll)

        # ----- right column -----
        right = QWidget()
        right_layout = QVBoxLayout(right)
        right_layout.setContentsMargins(8, 0, 0, 0)
        right_layout.setSpacing(10)
        right_layout.addWidget(self._topics_group(), 1)
        right_layout.addWidget(self._session_group(), 2)
        body.addWidget(right)
        body.setStretchFactor(0, 3)
        body.setStretchFactor(1, 2)
        body.setSizes([700, 520])

        controls = QHBoxLayout()
        self.start_button = QPushButton('开始建图')
        self.start_button.setObjectName('start')
        self.start_button.clicked.connect(self._start)
        self.stop_button = QPushButton('停止')
        self.stop_button.setObjectName('stop')
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop)
        self.open_output_button = QPushButton('打开输出目录')
        self.open_output_button.setObjectName('accent')
        self.open_output_button.clicked.connect(self._open_output)
        controls.addWidget(self.start_button, 1)
        controls.addWidget(self.stop_button, 1)
        controls.addWidget(self.open_output_button, 1)
        outer.addLayout(controls)
        self.rviz_process: QProcess | None = None
        self._update_status_bar()

    def _mode_group(self) -> QWidget:
        group = QGroupBox('建图选项（rosbag2 数据集回放）')
        layout = QVBoxLayout(group)
        self.rviz_check = QCheckBox('建图时同时打开 RViz 实时观看')
        self.rviz_check.setChecked(True)
        layout.addWidget(self.rviz_check)
        self.pgo_check = QCheckBox('启用 PGO 回环优化')
        self.pgo_check.toggled.connect(self._update_status_bar)
        layout.addWidget(self.pgo_check)
        return group

    def _output_group(self) -> QWidget:
        group = QGroupBox('保存位置（建图输出）')
        layout = QVBoxLayout(group)
        row = QHBoxLayout()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText('留空自动生成时间戳目录；建好图保存在 <目录>/map_package')
        row.addWidget(self.output_edit, 1)
        browse = QPushButton('选择位置')
        browse.clicked.connect(self._choose_output)
        row.addWidget(browse)
        layout.addLayout(row)
        self.output_hint = QLabel('建图成果：<输出目录>/map_package（LIO）  ·  <输出目录>/pgo（PGO 优化）')
        self.output_hint.setObjectName('subtitle')
        layout.addWidget(self.output_hint)
        return group

    def _mask_group(self) -> QWidget:
        group = QGroupBox('雷达遮挡屏蔽（车体/设备遮挡点云滤除）')
        layout = QVBoxLayout(group)
        self.mask_check = QCheckBox('启用屏蔽（只过滤 LIO 输入，原始数据集仍完整录制）')
        layout.addWidget(self.mask_check)
        grid = QGridLayout()
        grid.addWidget(QLabel('方位角°'), 0, 0)
        self.az_min = QDoubleSpinBox()
        self.az_min.setRange(-180.0, 180.0)
        self.az_min.setValue(-40.0)
        self.az_max = QDoubleSpinBox()
        self.az_max.setRange(-180.0, 180.0)
        self.az_max.setValue(40.0)
        grid.addWidget(self.az_min, 0, 1)
        grid.addWidget(self.az_max, 0, 2)
        grid.addWidget(QLabel('俯仰角°'), 1, 0)
        self.el_min = QDoubleSpinBox()
        self.el_min.setRange(-90.0, 90.0)
        self.el_min.setValue(-20.0)
        self.el_max = QDoubleSpinBox()
        self.el_max.setRange(-90.0, 90.0)
        self.el_max.setValue(20.0)
        grid.addWidget(self.el_min, 1, 1)
        grid.addWidget(self.el_max, 1, 2)
        grid.addWidget(QLabel('距离 m'), 2, 0)
        self.r_min = QDoubleSpinBox()
        self.r_min.setRange(0.0, 100.0)
        self.r_min.setValue(0.0)
        self.r_min.setSingleStep(0.1)
        self.r_max = QDoubleSpinBox()
        self.r_max.setRange(0.1, 100.0)
        self.r_max.setValue(3.0)
        self.r_max.setSingleStep(0.1)
        grid.addWidget(self.r_min, 2, 1)
        grid.addWidget(self.r_max, 2, 2)
        layout.addLayout(grid)
        row = QHBoxLayout()
        self.mask_preview = MaskPreview()
        row.addWidget(self.mask_preview)
        hint = QLabel('扇形为 RViz 中实时显示的屏蔽区域(/livox/mask_markers)，\n'
                      '角度范围从车体正后方 -180° 绕到正前方 0°。')
        hint.setObjectName('subtitle')
        hint.setWordWrap(True)
        row.addWidget(hint, 1)
        layout.addLayout(row)
        for widget in (self.az_min, self.az_max, self.el_min, self.el_max,
                       self.r_min, self.r_max):
            widget.valueChanged.connect(self._update_mask_preview)
        self.mask_check.toggled.connect(self._update_mask_preview)
        self._update_mask_preview()
        return group

    def _update_mask_preview(self):
        self.mask_preview.set_window({
            'azimuth_min': self.az_min.value(),
            'azimuth_max': self.az_max.value(),
            'range_max': self.r_max.value(),
        }, self.mask_check.isChecked())

    def _bag_group(self) -> QWidget:
        self.bag_group = QGroupBox('数据集（rosbag2）')
        layout = QVBoxLayout(self.bag_group)
        row = QHBoxLayout()
        self.bag_edit = QLineEdit()
        self.bag_edit.setPlaceholderText('选择包含 metadata.yaml 的 rosbag2 目录')
        row.addWidget(self.bag_edit, 1)
        browse = QPushButton('选择数据集')
        browse.clicked.connect(self._choose_bag)
        row.addWidget(browse)
        layout.addLayout(row)
        row2 = QHBoxLayout()
        row2.addWidget(QLabel('回放速率'))
        self.rate_spin = QDoubleSpinBox()
        self.rate_spin.setRange(0.1, 4.0)
        self.rate_spin.setSingleStep(0.1)
        self.rate_spin.setValue(1.0)
        row2.addWidget(self.rate_spin)
        row2.addStretch(1)
        layout.addLayout(row2)
        return self.bag_group

    def _actions_group(self) -> QWidget:
        group = QGroupBox('快捷操作')
        layout = QHBoxLayout(group)
        self.rviz_button = QPushButton('打开 RViz')
        self.rviz_button.setObjectName('accent')
        self.rviz_button.clicked.connect(self._toggle_rviz)
        self.kill_button = QPushButton('关闭所有 ROS 节点')
        self.kill_button.setObjectName('danger')
        self.kill_button.clicked.connect(self._kill_ros_nodes)
        layout.addWidget(self.rviz_button)
        layout.addWidget(self.kill_button)
        return group

    def _topics_group(self) -> QWidget:
        group = QGroupBox('现有话题（勾选 = 保存进数据集）')
        layout = QVBoxLayout(group)
        row = QHBoxLayout()
        self.topics_label = QLabel('尚未刷新')
        self.topics_label.setObjectName('subtitle')
        row.addWidget(self.topics_label, 1)
        self.refresh_topics = QPushButton('刷新话题')
        self.refresh_topics.clicked.connect(self._refresh_topics)
        row.addWidget(self.refresh_topics)
        layout.addLayout(row)
        self.topic_list = QListWidget()
        self.topic_list.setSelectionMode(QListWidget.NoSelection)
        self.topic_list.setMinimumHeight(120)
        layout.addWidget(self.topic_list, 1)
        return group

    def _session_group(self) -> QWidget:
        group = QGroupBox('会话状态与日志')
        layout = QVBoxLayout(group)
        self.stage_label = QLabel('等待启动')
        self.stage_label.setObjectName('subtitle')
        layout.addWidget(self.stage_label)
        self.log = QTextEdit()
        self.log.setReadOnly(True)
        layout.addWidget(self.log, 1)
        return group

    # ---------- behaviour ----------
    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, '选择建图输出（保存）位置')
        if path:
            self.output_edit.setText(path)

    def _choose_bag(self):
        path = QFileDialog.getExistingDirectory(self, '选择 rosbag2 数据集目录')
        if path:
            self.bag_edit.setText(path)

    def _open_output(self):
        text = self.output_edit.text().strip()
        if not text:
            QMessageBox.information(self, '提示', '尚未设置输出目录；留空时由 CLI 自动生成时间戳目录。')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(text))

    def _refresh_topics(self):
        self.topic_list.clear()
        self.topics_label.setText('查询中…')
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('ROS_DOMAIN_ID', '89')
        env.insert('ROS_LOCALHOST_ONLY', '1')
        proc.setProcessEnvironment(env)
        command = (f'source /opt/ros/humble/setup.bash && '
                   f'source "{setup_script(self.root)}" && ros2 topic list -t')
        proc.start('bash', ['-lc', command])
        proc.finished.connect(lambda code, status: self._fill_topics(proc))
        self._topic_proc = proc

    def _fill_topics(self, proc: QProcess):
        output = bytes(proc.readAllStandardOutput()).decode(errors='replace')
        existing = self._selected_topics()
        count = 0
        for line in output.splitlines():
            line = line.strip()
            if not line or ' ' not in line:
                continue
            name, topic_type = line.split(' ', 1)
            if not name.startswith('/'):
                continue
            item = QListWidgetItem(f'{name}   [{topic_type.strip("[] ")}]')
            item.setData(Qt.UserRole, name)
            item.setFlags(item.flags() | Qt.ItemIsUserCheckable)
            item.setCheckState(Qt.Checked if name in existing else Qt.Unchecked)
            self.topic_list.addItem(item)
            count += 1
        self.topics_label.setText(f'{count} 个话题；勾选即加入录制')

    def _selected_topics(self) -> set[str]:
        selected = set()
        for row in range(self.topic_list.count()):
            item = self.topic_list.item(row)
            if item.checkState() == Qt.Checked:
                selected.add(item.data(Qt.UserRole))
        return selected

    def _mask_argument(self) -> str:
        return (f'{self.az_min.value():g},{self.az_max.value():g},'
                f'{self.el_min.value():g},{self.el_max.value():g},'
                f'{self.r_min.value():g},{self.r_max.value():g}')

    def _build_arguments(self) -> list[str] | None:
        script = self.root / 'scripts' / 'run_mapping.sh'
        if not script.is_file():
            QMessageBox.critical(self, '错误', f'找不到启动脚本：{script}')
            return None
        args = [str(script)]
        bag = self.bag_edit.text().strip()
        if not bag or not Path(bag).is_dir():
            QMessageBox.warning(self, '提示', '请先选择数据集目录（包含 metadata.yaml）')
            return None
        args.append(bag)
        output = self.output_edit.text().strip()
        if output:
            args.append(output)
        args.append('--setup')
        args.append(setup_script(self.root))
        args.append('--rviz' if self.rviz_check.isChecked() else '--no-rviz')
        args.append('--pgo' if self.pgo_check.isChecked() else '--no-pgo')
        args.extend(['--rate', str(self.rate_spin.value())])
        if self.mask_check.isChecked():
            args.extend(['--lidar-mask', self._mask_argument()])
        return args

    def _start(self):
        if self.process is not None:
            return
        args = self._build_arguments()
        if args is None:
            return
        self.log.append(f'$ {shlex.join(args)}')
        self.state_label.setText('启动中')
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.start('bash', ['-lc', shlex.join(args)])
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)

    def _stop(self):
        if self.process is not None:
            self.process.terminate()
            self.state_label.setText('正在停止')

    def _toggle_rviz(self):
        if self.rviz_process is not None and self.rviz_process.state() != QProcess.NotRunning:
            self.rviz_process.terminate()
            self.rviz_button.setText('打开 RViz')
            self.log.append('已关闭 RViz')
            self._update_status_bar()
            return
        config = self.root / 'pipeline' / 'mapping' / 'rviz' / 'mapping_v0.rviz'
        command = (f'source /opt/ros/humble/setup.bash && '
                   f'source "{setup_script(self.root)}" && exec ros2 run rviz2 rviz2 -d "{config}"')
        self.rviz_process = QProcess(self)
        self.rviz_process.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        for key in ('SNAP', 'SNAP_LIBRARY_PATH', 'GTK_PATH', 'GTK_EXE_PREFIX',
                    'GIO_MODULE_DIR', 'GTK_IM_MODULE_FILE'):
            env.remove(key)
        self.rviz_process.setProcessEnvironment(env)
        self.rviz_process.start('bash', ['-lc', command])
        self.rviz_button.setText('关闭 RViz')
        self.log.append('已启动 RViz（显示建图全部话题）')
        self._update_status_bar()

    def _kill_ros_nodes(self):
        if QMessageBox.question(self, '确认', '将结束本机所有映射相关 ROS 节点/回放进程，'
                                              '正在运行的建图会被取消。继续？') != QMessageBox.Yes:
            return
        if self.process is not None:
            self.process.terminate()
        if self.rviz_process is not None:
            self.rviz_process.terminate()
        for pattern in ROS_NODE_PATTERNS:
            QProcess.execute('pkill', ['-f', pattern])
        # rosbag2 player/record become 'ros2 bag ...' processes; the patterns above cover both.
        self.log.append('已清理本机映射相关 ROS 节点')
        self.state_label.setText('空闲')

    def _read_output(self):
        data = bytes(self.process.readAllStandardOutput()).decode(errors='replace')
        self.log.moveCursor(self.log.textCursor().End)
        self.log.insertPlainText(data)
        self.log.moveCursor(self.log.textCursor().End)

    def _finished(self, code, _status):
        self.log.append(f'\n[进程结束，退出码 {code}]')
        self.process = None
        self.start_button.setEnabled(True)
        self.stop_button.setEnabled(False)
        self.state_label.setText('空闲')

    def _update_status_bar(self):
        output = self.output_edit.text().strip() or '自动时间戳目录'
        pgo = 'PGO 开' if self.pgo_check.isChecked() else 'PGO 关'
        rviz = ('RViz 开' if self.rviz_process is not None
                and self.rviz_process.state() != QProcess.NotRunning else 'RViz 关')
        mask = ('屏蔽开' if self.mask_check.isChecked() else '屏蔽关')
        self.statusBar().showMessage(f'数据集 | {pgo} | {rviz} | {mask} | 输出: {output}')

    def _poll_session(self):
        output = self.output_edit.text().strip()
        if not output:
            return
        session = Path(output) / 'session.json'
        if not session.is_file():
            return
        try:
            record = json.loads(session.read_text())
        except (OSError, json.JSONDecodeError):
            return
        status = record.get('status', '?')
        message = record.get('message', '')
        self.state_label.setText(status)
        self.stage_label.setText(f'{status} · {message}' if message else status)
        self.statusBar().showMessage(f'会话状态: {status} · {message[:60]}' + ('' if message else ''))


def main(args=None):
    app = QApplication(sys.argv if args is None else args)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    window = Console()
    window.setWindowFlags(Qt.Window | Qt.WindowMinMaxButtonsHint |
                          Qt.WindowCloseButtonHint | Qt.WindowTitleHint)
    window.showMaximized()
    return app.exec_()


if __name__ == '__main__':
    raise SystemExit(main())
