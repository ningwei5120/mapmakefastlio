"""AGT Map Console：建图与优化控制台（PyQt5）。

三种模式的操作界面，覆盖项目全部手动流程：

1. **在线传感器建图（live）**：MID360 驱动 + FAST-LIVO2 LIO-only，边录原始
   bag 边建图；按钮齐全（选择配置、开始/停止、结束采集服务调用、RViz、
   PGO、雷达屏蔽、dry-run 预览）。
2. **数据集建图（bag）**：rosbag2 回放建图（同上一版），含会话日志与状态。
3. **离线优化（optimize）**：`map_package` → loops/PGO/BA/重建/评估证据包；
   按钮齐全（运行/停止、查看指标、校验证据包、打开证据包）。

窗口是已验证 CLI 管线（scripts/run_mapping.sh / scripts/optimize_map_package.sh）
的薄前端，绝不绕过 preflight、会话锁或 artifact 校验。
"""
from __future__ import annotations

import json
import os
import shlex
import signal
import subprocess
import sys
from pathlib import Path

from pipeline.mapping.livox_probe import (format_probe_report, host_ip_owned,
                                          parse_livox_config, probe_sensor_ip)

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
    'mapping_wait_ready', 'mapping_export_verified', 'lidar_mask_node',
    'mapping_live_supervisor', 'livox_ros_driver2_node', 'pgo_backend_node',
    'pgo_node', 'rosbag2_player', 'ros2 bag record', 'rviz2',
    'mapping_sensor_extrinsic',
)

FINISH_SERVICE = '/mapping/session/finish'


def repository_root() -> Path:
    for name in ('AGT_MAP_REPOSITORY', 'AGT_MAPPING_REPOSITORY'):
        env = os.environ.get(name)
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
        self.setWindowTitle('AGT Map Console')
        self.setMinimumSize(1040, 700)
        self.resize(1320, 880)
        self.process: QProcess | None = None
        self.optimize_process: QProcess | None = None
        self.rviz_process: QProcess | None = None
        self.sensor_process: QProcess | None = None
        self._topic_proc: QProcess | None = None
        self._optimize_cancelled = False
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
        title = QLabel('AGT Map Console')
        title.setObjectName('title')
        subtitle = QLabel('在线传感器建图 · 数据集回放建图 · 离线优化证据包')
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
        left_layout.addWidget(self._live_group())
        left_layout.addWidget(self._bag_group())
        left_layout.addWidget(self._mask_group())
        left_layout.addWidget(self._optimize_group())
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
        body.setSizes([760, 560])

        controls = QHBoxLayout()
        self.preview_button = QPushButton('预览计划（dry-run）')
        self.preview_button.setObjectName('accent')
        self.preview_button.clicked.connect(self._preview_plan)
        self.start_button = QPushButton('开始建图')
        self.start_button.setObjectName('start')
        self.start_button.clicked.connect(self._start)
        self.stop_button = QPushButton('停止')
        self.stop_button.setObjectName('stop')
        self.stop_button.setEnabled(False)
        self.stop_button.clicked.connect(self._stop)
        self.finish_button = QPushButton('结束录制（在线）')
        self.finish_button.setObjectName('accent')
        self.finish_button.setEnabled(False)
        self.finish_button.clicked.connect(self._finish_live)
        self.open_output_button = QPushButton('打开输出目录')
        self.open_output_button.setObjectName('accent')
        self.open_output_button.clicked.connect(self._open_output)
        controls.addWidget(self.preview_button, 1)
        controls.addWidget(self.start_button, 1)
        controls.addWidget(self.stop_button, 1)
        controls.addWidget(self.finish_button, 1)
        controls.addWidget(self.open_output_button, 1)
        outer.addLayout(controls)
        self.rviz_process: QProcess | None = None
        self._update_mode()
        self._update_status_bar()

    def _mode_group(self) -> QWidget:
        group = QGroupBox('运行模式')
        layout = QVBoxLayout(group)
        self.mode_combo = QComboBox()
        self.mode_combo.addItem('在线传感器建图（MID360 live）', 'live')
        self.mode_combo.addItem('录制数据集（仅采集原始 Livox，不建图）', 'record')
        self.mode_combo.addItem('数据集建图（rosbag2 回放）', 'bag')
        self.mode_combo.addItem('离线优化（map_package → 证据包）', 'optimize')
        self.mode_combo.currentIndexChanged.connect(self._update_mode)
        layout.addWidget(self.mode_combo)
        self.rviz_check = QCheckBox('建图时同时打开 RViz 实时观看')
        self.rviz_check.setChecked(True)
        layout.addWidget(self.rviz_check)
        self.pgo_check = QCheckBox('启用 PGO 回环优化（需外部 PGO overlay）')
        self.pgo_check.toggled.connect(self._update_status_bar)
        layout.addWidget(self.pgo_check)
        return group

    def _output_group(self) -> QWidget:
        self.output_group = QGroupBox('保存位置（建图输出）')
        layout = QVBoxLayout(self.output_group)
        row = QHBoxLayout()
        self.output_edit = QLineEdit()
        self.output_edit.setPlaceholderText('留空自动生成时间戳目录；建好图保存在 <目录>/map_package')
        row.addWidget(self.output_edit, 1)
        browse = QPushButton('选择位置')
        browse.clicked.connect(self._choose_output)
        row.addWidget(browse)
        layout.addLayout(row)
        self.output_hint = QLabel('在线模式还会把原始 Livox 数据录制到 <输出目录>/raw_bag（可离线重放）。')
        self.output_hint.setObjectName('subtitle')
        self.output_hint.setWordWrap(True)
        layout.addWidget(self.output_hint)
        return self.output_group

    def _live_group(self) -> QWidget:
        self.live_group = QGroupBox('在线传感器设置（livox_ros_driver2 MID360）')
        layout = QVBoxLayout(self.live_group)
        rows = QGridLayout()
        rows.addWidget(QLabel('Livox 配置 JSON'), 0, 0)
        self.livox_edit = QLineEdit()
        self.livox_edit.setPlaceholderText('必填：MID360_config.json / MID360s_lab_config.json '
                                           '（项目内默认样例见 configs/livox/）')
        self.livox_edit.setText(self._default_livox_config())
        rows.addWidget(self.livox_edit, 0, 1, 1, 2)
        browse = QPushButton('选择配置')
        browse.clicked.connect(self._choose_livox)
        rows.addWidget(browse, 0, 3)
        rows.addWidget(QLabel('设备标签'), 1, 0)
        self.robot_combo = QComboBox()
        self.robot_combo.addItem('bunker_v1（整车）', 'bunker_v1')
        self.robot_combo.addItem('yhs_v1（仅传感器）', 'yhs_v1')
        rows.addWidget(self.robot_combo, 1, 1)
        rows.addWidget(QLabel('发布频率 Hz'), 2, 0)
        self.freq_combo = QComboBox()
        for freq in ('5', '10', '20', '50'):
            self.freq_combo.addItem(freq, float(freq))
        self.freq_combo.setCurrentText('10')
        rows.addWidget(self.freq_combo, 2, 1)
        rows.addWidget(QLabel('frame_id'), 3, 0)
        self.frame_edit = QLineEdit('livox_frame')
        rows.addWidget(self.frame_edit, 3, 1)
        rows.addWidget(QLabel('自动结束（秒，0=手动）'), 4, 0)
        self.duration_spin = QDoubleSpinBox()
        self.duration_spin.setRange(0.0, 86400.0)
        self.duration_spin.setValue(0.0)
        rows.addWidget(self.duration_spin, 4, 1)
        rows.addWidget(QLabel('IMU 停摆超时（秒，0=关闭）'), 5, 0)
        self.stall_spin = QDoubleSpinBox()
        self.stall_spin.setRange(0.0, 120.0)
        self.stall_spin.setValue(5.0)
        rows.addWidget(self.stall_spin, 5, 1)
        rows.addWidget(QLabel('附加录制话题'), 6, 0)
        self.record_topics_edit = QLineEdit()
        self.record_topics_edit.setPlaceholderText('逗号分隔；雷达/IMU 始终录制')
        rows.addWidget(self.record_topics_edit, 6, 1, 1, 2)
        layout.addLayout(rows)
        hint = QLabel('结束后自动关闭 raw_bag 并走与回放相同的 verified 导出流程；'
                      '「结束录制」按钮或在 domain 89 调 /mapping/session/finish。')
        hint.setObjectName('subtitle')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return self.live_group

    def _bag_group(self) -> QWidget:
        self.bag_group = QGroupBox('数据集（rosbag2 回放）')
        layout = QVBoxLayout(self.bag_group)
        row = QHBoxLayout()
        self.bag_edit = QLineEdit()
        self.bag_edit.setPlaceholderText('选择 rosbag2 目录，或含 manifest.yaml 的数据集描述目录')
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

    def _mask_group(self) -> QWidget:
        self.mask_group = QGroupBox('雷达遮挡屏蔽（车体/设备遮挡点云滤除，仅建图模式）')
        layout = QVBoxLayout(self.mask_group)
        self.mask_check = QCheckBox('启用屏蔽（只过滤 LIO 输入的点云，不改动回放/录制数据）')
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
        hint = QLabel('扇形示意 LIO 输入的屏蔽区域（方位/俯仰/距离），\n'
                      '只影响送往前端的点云，不修改回放/录制数据。')
        hint.setObjectName('subtitle')
        hint.setWordWrap(True)
        row.addWidget(hint, 1)
        layout.addLayout(row)
        for widget in (self.az_min, self.az_max, self.el_min, self.el_max,
                       self.r_min, self.r_max):
            widget.valueChanged.connect(self._update_mask_preview)
        self.mask_check.toggled.connect(self._update_mask_preview)
        self._update_mask_preview()
        return self.mask_group

    def _update_mask_preview(self):
        self.mask_preview.set_window({
            'azimuth_min': self.az_min.value(),
            'azimuth_max': self.az_max.value(),
            'range_max': self.r_max.value(),
        }, self.mask_check.isChecked())

    def _optimize_group(self) -> QWidget:
        self.optimize_group = QGroupBox('离线优化（loops → PGO → BA → 重建 → 评估）')
        layout = QVBoxLayout(self.optimize_group)
        row = QHBoxLayout()
        self.package_edit = QLineEdit()
        self.package_edit.setPlaceholderText('选择 map_package 目录（含 patches/ 与 poses.txt）')
        row.addWidget(self.package_edit, 1)
        browse = QPushButton('选择包')
        browse.clicked.connect(self._choose_package)
        row.addWidget(browse)
        layout.addLayout(row)
        grid = QGridLayout()
        grid.addWidget(QLabel('重建 voxel [m]'), 0, 0)
        self.voxel_spin = QDoubleSpinBox()
        self.voxel_spin.setRange(0.01, 1.0)
        self.voxel_spin.setSingleStep(0.01)
        self.voxel_spin.setValue(0.1)
        grid.addWidget(self.voxel_spin, 0, 1)
        grid.addWidget(QLabel('评估 voxel [m]'), 0, 2)
        self.eval_voxel_spin = QDoubleSpinBox()
        self.eval_voxel_spin.setRange(0.05, 2.0)
        self.eval_voxel_spin.setSingleStep(0.05)
        self.eval_voxel_spin.setValue(0.2)
        grid.addWidget(self.eval_voxel_spin, 0, 3)
        layout.addLayout(grid)
        boxes = QHBoxLayout()
        self.skip_loops_check = QCheckBox('跳过回环补检（--skip-loops）')
        self.ascii_check = QCheckBox('同时导出 ascii PLY')
        self.force_check = QCheckBox('覆盖已有证据包（--force）')
        boxes.addWidget(self.skip_loops_check)
        boxes.addWidget(self.ascii_check)
        boxes.addWidget(self.force_check)
        layout.addLayout(boxes)
        buttons = QHBoxLayout()
        self.optimize_start_button = QPushButton('运行优化')
        self.optimize_start_button.setObjectName('start')
        self.optimize_start_button.clicked.connect(self._start_optimize)
        self.optimize_stop_button = QPushButton('停止优化')
        self.optimize_stop_button.setObjectName('stop')
        self.optimize_stop_button.setEnabled(False)
        self.optimize_stop_button.clicked.connect(self._stop_optimize)
        self.metrics_button = QPushButton('查看指标')
        self.metrics_button.setObjectName('accent')
        self.metrics_button.clicked.connect(self._show_metrics)
        self.verify_button = QPushButton('校验证据包')
        self.verify_button.setObjectName('accent')
        self.verify_button.clicked.connect(self._verify_bundle)
        self.open_bundle_button = QPushButton('打开证据包')
        self.open_bundle_button.setObjectName('accent')
        self.open_bundle_button.clicked.connect(self._open_bundle)
        buttons.addWidget(self.optimize_start_button)
        buttons.addWidget(self.optimize_stop_button)
        buttons.addWidget(self.metrics_button)
        buttons.addWidget(self.verify_button)
        buttons.addWidget(self.open_bundle_button)
        layout.addLayout(buttons)
        hint = QLabel('产出 <map_package>/optimization/：hba_export、logs、maps、eval、'
                      'manifest.yaml、checksums.sha256（可一键校验）。')
        hint.setObjectName('subtitle')
        hint.setWordWrap(True)
        layout.addWidget(hint)
        return self.optimize_group

    def _actions_group(self) -> QWidget:
        group = QGroupBox('快捷操作')
        layout = QHBoxLayout(group)
        self.probe_button = QPushButton('检测传感器 IP')
        self.probe_button.setObjectName('accent')
        self.probe_button.clicked.connect(self._probe_sensor_ip)
        self.sensor_button = QPushButton('打开传感器')
        self.sensor_button.setObjectName('accent')
        self.sensor_button.clicked.connect(self._toggle_sensor)
        self.rviz_button = QPushButton('打开 RViz')
        self.rviz_button.setObjectName('accent')
        self.rviz_button.clicked.connect(self._toggle_rviz)
        self.kill_button = QPushButton('关闭所有 ROS 节点')
        self.kill_button.setObjectName('danger')
        self.kill_button.clicked.connect(self._kill_ros_nodes)
        layout.addWidget(self.probe_button)
        layout.addWidget(self.sensor_button)
        layout.addWidget(self.rviz_button)
        layout.addWidget(self.kill_button)
        return group

    def _topics_group(self) -> QWidget:
        group = QGroupBox('现有话题（ROS domain 89 视图）')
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

    # ---------- mode ----------
    def current_mode(self) -> str:
        return self.mode_combo.currentData()

    def _update_mode(self):
        mode = self.current_mode()
        self.live_group.setVisible(mode in ('live', 'record'))
        self.bag_group.setVisible(mode == 'bag')
        self.optimize_group.setVisible(mode == 'optimize')
        self.mask_group.setVisible(mode in ('live', 'bag'))
        self.output_group.setVisible(mode in ('live', 'bag', 'record'))
        self.rviz_check.setVisible(mode in ('live', 'bag'))
        self.pgo_check.setVisible(mode in ('live', 'bag'))
        self.preview_button.setVisible(mode in ('live', 'bag', 'record'))
        self.start_button.setVisible(mode in ('live', 'bag', 'record'))
        self.stop_button.setVisible(mode in ('live', 'bag', 'record'))
        self.finish_button.setVisible(mode in ('live', 'record'))
        self.open_output_button.setVisible(mode in ('live', 'bag', 'record'))
        self.start_button.setText('开始录制数据集' if mode == 'record' else '开始建图')
        self._update_status_bar()

    # ---------- behaviour ----------
    def _choose_output(self):
        path = QFileDialog.getExistingDirectory(self, '选择建图输出（保存）位置')
        if path:
            self.output_edit.setText(path)

    def _choose_livox(self):
        path, _ = QFileDialog.getOpenFileName(self, '选择 Livox MID360 配置', '',
                                              'JSON (*.json)')
        if path:
            self.livox_edit.setText(path)

    def _choose_bag(self):
        path = QFileDialog.getExistingDirectory(self, '选择 rosbag2 数据集目录')
        if path:
            self.bag_edit.setText(path)

    def _choose_package(self):
        path = QFileDialog.getExistingDirectory(self, '选择 map_package 目录')
        if path:
            self.package_edit.setText(path)

    def _open_output(self):
        text = self.output_edit.text().strip() or self._detected_output()
        if not text:
            QMessageBox.information(self, '提示', '尚未设置输出目录；留空时由 CLI 自动生成时间戳目录，'
                                               '会话启动后会自动识别。')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(text))

    def _bundle_dir(self) -> Path | None:
        package = self.package_edit.text().strip()
        if not package:
            return None
        return Path(package) / 'optimization'

    def _open_bundle(self):
        bundle = self._bundle_dir()
        if bundle is None or not bundle.is_dir():
            QMessageBox.information(self, '提示', '尚未运行优化：证据包目录不存在。')
            return
        QDesktopServices.openUrl(QUrl.fromLocalFile(str(bundle)))

    def _show_metrics(self):
        bundle = self._bundle_dir()
        metrics_path = bundle / 'eval' / 'metrics.json' if bundle else None
        if metrics_path is None or not metrics_path.is_file():
            QMessageBox.information(self, '提示', '尚未生成 eval/metrics.json；先运行优化。')
            return
        try:
            metrics = json.loads(metrics_path.read_text(encoding='utf-8'))
            text = json.dumps(metrics, ensure_ascii=False, indent=2)
            manifest_path = bundle / 'manifest.yaml'
            if manifest_path.is_file():
                summary = []
                for line in manifest_path.read_text(encoding='utf-8').splitlines():
                    stripped = line.strip()
                    if stripped.startswith(('loops:', 'error_before', 'error_after',
                                            'total_seconds', 'patches:')):
                        summary.append(stripped)
                if summary:
                    text = '\n'.join(summary) + '\n\n' + text
        except (OSError, json.JSONDecodeError) as exc:
            QMessageBox.critical(self, '错误', f'读取指标失败：{exc}')
            return
        box = QMessageBox(self)
        box.setWindowTitle('优化指标（eval/metrics.json）')
        box.setText('voxel 统一口径的 MME / 厚度 / planar：')
        box.setDetailedText(text)
        box.exec_()

    def _verify_bundle(self):
        bundle = self._bundle_dir()
        checksums = bundle / 'checksums.sha256' if bundle else None
        if checksums is None or not checksums.is_file():
            QMessageBox.information(self, '提示', '证据包不存在或缺少 checksums.sha256。')
            return
        try:
            result = subprocess.run(['sha256sum', '-c', 'checksums.sha256', '--quiet'],
                                    cwd=str(bundle), capture_output=True, text=True,
                                    timeout=600)
        except (OSError, subprocess.TimeoutExpired) as exc:
            QMessageBox.critical(self, '错误', f'校验失败：{exc}')
            return
        if result.returncode == 0:
            QMessageBox.information(self, '校验通过', 'checksums.sha256 全部校验通过（SHA-256 一致）。')
        else:
            QMessageBox.critical(self, '校验失败',
                                 (result.stdout + '\n' + result.stderr).strip() or
                                 f'sha256sum 退出码 {result.returncode}')

    def _refresh_topics(self):
        self.topic_list.clear()
        self.topics_label.setText('查询中…')
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('ROS_DOMAIN_ID', '89')
        env.insert('ROS_LOCALHOST_ONLY', '1')
        proc.setProcessEnvironment(env)
        overlay = self.root / 'external' / 'fastlivo2' / 'setup.bash'
        source_overlay = (f'source "{overlay}" && set +u && ' if overlay.is_file() else '')
        command = (f'source /opt/ros/humble/setup.bash && {source_overlay}'
                   f'source "{setup_script(self.root)}" && exec ros2 topic list -t')
        proc.start('bash', ['-lc', command])
        proc.finished.connect(lambda code, status: self._fill_topics(proc))
        self._topic_proc = proc

    def _fill_topics(self, proc: QProcess):
        output = bytes(proc.readAllStandardOutput()).decode(errors='replace')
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
            self.topic_list.addItem(item)
            count += 1
        self.topics_label.setText(f'{count} 个话题（建图会话在 domain 89 中运行时可见）')

    def _mask_argument(self) -> str:
        return (f'{self.az_min.value():g},{self.az_max.value():g},'
                f'{self.el_min.value():g},{self.el_max.value():g},'
                f'{self.r_min.value():g},{self.r_max.value():g}')

    # ---------- argument builders (unit-testable) ----------
    def _build_mapping_arguments(self, dry_run: bool = False) -> list[str] | None:
        script = self.root / 'scripts' / 'run_mapping.sh'
        if not script.is_file():
            QMessageBox.critical(self, '错误', f'找不到启动脚本：{script}')
            return None
        args = [str(script)]
        mode = self.current_mode()
        if mode == 'optimize':
            return None
        if mode in ('live', 'record'):
            config = self.livox_edit.text().strip()
            if not config or not Path(config).is_file():
                QMessageBox.warning(self, '提示',
                                    '在线/录制模式需要先选择 Livox MID360 配置 JSON。')
                return None
            args.append('--live')
            output = self.output_edit.text().strip()
            if output:
                args.append(output)
            args.extend(['--livox-config', config])
            args.extend(['--robot', self.robot_combo.currentData()])
            args.extend(['--publish-freq', f'{self.freq_combo.currentData():g}'])
            args.extend(['--frame-id', self.frame_edit.text().strip() or 'livox_frame'])
            args.extend(['--duration', f'{self.duration_spin.value():g}'])
            args.extend(['--sensor-stall-seconds', f'{self.stall_spin.value():g}'])
            topics = self.record_topics_edit.text().strip()
            if topics:
                args.extend(['--record-topics', topics])
            if mode == 'record':
                args.append('--record-only')
        else:
            bag = self.bag_edit.text().strip()
            if not bag or not Path(bag).is_dir():
                QMessageBox.warning(self, '提示',
                                    '请先选择数据集目录（rosbag2 目录或含 manifest.yaml 的描述目录）')
                return None
            args.append(bag)
            output = self.output_edit.text().strip()
            if output:
                args.append(output)
            args.extend(['--rate', f'{self.rate_spin.value():g}'])
        args.extend(['--setup', setup_script(self.root)])
        if mode != 'record':
            args.append('--rviz' if self.rviz_check.isChecked() else '--no-rviz')
            args.append('--pgo' if self.pgo_check.isChecked() else '--no-pgo')
            if self.mask_check.isChecked():
                # 用 `=` 形式：屏蔽方位下界默认为负数，空格形式会被 argparse 当成选项。
                args.append(f'--lidar-mask={self._mask_argument()}')
        if dry_run:
            args.append('--dry-run')
        problem = self._output_dir_problem()
        if problem:
            QMessageBox.warning(self, '提示', problem)
            return None
        return args

    def _output_dir_problem(self) -> str | None:
        """输出目录已存在且非空时提前拦截（CLI preflight 拒绝覆盖已有内容）。

        与 preflight.check_output 的全部拒绝规则对齐：非空/非目录、路径含
        引号/反斜杠/换行、输出落在只读输入目录内、父路径不是目录。
        """
        text = self.output_edit.text().strip()
        if not text:
            return None  # 留空由 CLI 自动生成时间戳目录
        if any(character in text for character in ('"', '\\', '\n', '\r')):
            return ('输出路径不能包含引号、反斜杠或换行符'
                    '（后端 PGO 状态协议限制）。')
        path = Path(text).expanduser().resolve()
        source = self._input_path()
        if source is not None and (path == source or path.is_relative_to(source)):
            return f'输出不能落在只读输入目录内（{source}）；请选择其外的目录或留空自动生成。'
        if path.exists():
            if not path.is_dir():
                return f'输出位置已存在且不是目录：{text}；请选择新的目录或留空自动生成。'
            try:
                next(path.iterdir())
            except StopIteration:
                return None
            return (f'输出目录已存在且非空：{text}\n'
                    'preflight 会拒绝覆盖已有内容。请留空（自动生成时间戳目录），'
                    '或选择一个新目录。')
        ancestor = path.parent
        while not ancestor.exists() and ancestor != ancestor.parent:
            ancestor = ancestor.parent
        if ancestor.exists() and not ancestor.is_dir():
            return f'输出父路径不是目录：{ancestor}；请检查上级路径。'
        return None

    def _input_path(self) -> Path | None:
        """当前模式的只读输入目录（bag），用于「输出不得落在输入内」拦截。"""
        if self.current_mode() == 'bag':
            bag = self.bag_edit.text().strip()
            if bag:
                candidate = Path(bag).expanduser()
                if candidate.exists():
                    return candidate.resolve()
        return None

    def _build_optimize_arguments(self) -> list[str] | None:
        script = self.root / 'scripts' / 'optimize_map_package.sh'
        if not script.is_file():
            QMessageBox.critical(self, '错误', f'找不到脚本：{script}')
            return None
        package = self.package_edit.text().strip()
        if not package or not (Path(package) / 'patches').is_dir():
            QMessageBox.warning(self, '提示', '请先选择有效的 map_package 目录（含 patches/）。')
            return None
        args = [str(script), 'run', '--package', package]
        args.extend(['--voxel', f'{self.voxel_spin.value():g}'])
        args.extend(['--eval-voxel', f'{self.eval_voxel_spin.value():g}'])
        if self.skip_loops_check.isChecked():
            args.append('--skip-loops')
        if self.ascii_check.isChecked():
            args.append('--ascii')
        if self.force_check.isChecked():
            args.append('--force')
        return args

    # ---------- mapping process ----------
    def _preview_plan(self):
        args = self._build_mapping_arguments(dry_run=True)
        if args is None:
            return
        try:
            result = subprocess.run(args, capture_output=True, text=True, timeout=120)
        except (OSError, subprocess.TimeoutExpired) as exc:
            QMessageBox.critical(self, '错误', f'dry-run 执行失败：{exc}')
            return
        if result.returncode != 0:
            QMessageBox.critical(self, 'dry-run 失败', result.stderr.strip() or
                                 f'退出码 {result.returncode}')
            return
        box = QMessageBox(self)
        plan_name = '录制数据集计划' if self.current_mode() == 'record' else '建图计划'
        box.setWindowTitle(f'{plan_name}（dry-run，不启动任何节点）')
        box.setText('命令：' + shlex.join(args))
        box.setDetailedText(result.stdout)
        box.exec_()

    def _stop_sensor_for_mapping(self) -> bool:
        """建图前把独立传感器进程关掉（同一 domain 里节点名会冲突）。"""
        if not self._sensor_running():
            return True
        proc = self.sensor_process
        self.log.append('检测到独立传感器进程：先关闭它，再启动建图…')
        try:
            os.kill(proc.processId(), signal.SIGINT)
        except (OSError, ValueError, ProcessLookupError):
            proc.terminate()
        if proc.waitForFinished(5000):
            return True
        proc.terminate()
        if proc.waitForFinished(2000):
            return True
        proc.kill()
        if proc.waitForFinished(2000):
            return True
        QMessageBox.critical(self, '错误', '独立传感器进程未能退出，请稍后重试。')
        return False

    def _start(self):
        if self.process is not None:
            return
        if self.optimize_process is not None:
            QMessageBox.warning(self, '提示', '优化进程进行中：请先停止优化，再开始建图/录制。')
            return
        args = self._build_mapping_arguments()
        if args is None:
            return
        if not self._stop_sensor_for_mapping():
            return
        self.sensor_process = None
        self._sync_sensor_button()
        self.log.append(f'$ {shlex.join(args)}')
        self.state_label.setText('启动中')
        self.process = QProcess(self)
        self.process.setProcessChannelMode(QProcess.MergedChannels)
        self.process.readyReadStandardOutput.connect(self._read_output)
        self.process.finished.connect(self._finished)
        self.process.start('bash', ['-lc', 'exec ' + shlex.join(args)])
        self.start_button.setEnabled(False)
        self.stop_button.setEnabled(True)
        self.finish_button.setEnabled(self.current_mode() in ('live', 'record'))
        self.mode_combo.setEnabled(False)
        self._sync_sensor_button()

    def _stop(self):
        if self.process is not None:
            # SIGINT（等同 Ctrl+C）让 ros2 launch 优雅关闭子节点；
            # SIGTERM 会直接杀死 launch，遗留孤儿节点占用 topics/服务。
            try:
                os.kill(self.process.processId(), signal.SIGINT)
            except (OSError, ValueError, ProcessLookupError):
                self.process.terminate()
            self.state_label.setText('正在停止')

    def _finish_live(self):
        # 一次性服务调用同样带 exec：QProcess 的 pid 即 ros2 本体，不留包装器残留。
        command = (f'export ROS_DOMAIN_ID=89 ROS_LOCALHOST_ONLY=1 && '
                   f'exec ros2 service call {FINISH_SERVICE} std_srvs/srv/Trigger "{{}}"')
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        proc.start('bash', ['-lc',
                            f'source /opt/ros/humble/setup.bash && source '
                            f'"{setup_script(self.root)}" && {command}'])
        proc.finished.connect(lambda code, status: self.log.append(
            f'\n[结束录制服务] exit={code}\n'
            + bytes(proc.readAllStandardOutput()).decode(errors='replace')))
        self.log.append('请求结束在线录制（/mapping/session/finish）…')

    def _probe_sensor_ip(self):
        """检测传感器 IP：host IP 归属 → 网卡 → 雷达 ARP 邻居 → 线索列表。"""
        config = self.livox_edit.text().strip()
        if not config or not Path(config).is_file():
            QMessageBox.warning(self, '提示',
                                '检测前需要先选择 Livox 配置 JSON'
                                '（项目内默认样例见 configs/livox/）。')
            return
        self.log.append(f'\n检测传感器 IP：{config} …')
        try:
            result = probe_sensor_ip(config)
        except Exception as exc:  # noqa: BLE001 - 弹窗呈现探测失败原因
            QMessageBox.critical(self, '检测失败', f'传感器 IP 检测失败：{exc}')
            return
        report = format_probe_report(result)
        self.log.append(report)
        if result['ok']:
            QMessageBox.information(self, '传感器 IP 检测通过', report)
        else:
            QMessageBox.warning(self, '传感器 IP 检测发现问题', report)

    def _sensor_running(self) -> bool:
        return (self.sensor_process is not None
                and self.sensor_process.state() != QProcess.NotRunning)

    def _sync_sensor_button(self):
        running = self._sensor_running()
        self.sensor_button.setText('关闭传感器' if running else '打开传感器')
        self.sensor_button.setEnabled(self.process is None)
        self._update_status_bar()

    @staticmethod
    def _livox_host_ip(config: str) -> str | None:
        """从 Livox 配置 JSON 解析 host IP（MID360 对象 / Mid360s·Avia2 列表）。"""
        try:
            document = json.loads(Path(config).read_text(encoding='utf-8'))
        except (OSError, ValueError):
            return None
        for section in ('MID360', 'Mid360s', 'Avia2'):
            body = document.get(section)
            if not isinstance(body, dict):
                continue
            host = body.get('host_net_info')
            if isinstance(host, dict):
                return host.get('cmd_data_ip')
            if isinstance(host, list) and host and isinstance(host[0], dict):
                return host[0].get('host_ip')
        return None

    @staticmethod
    def _host_ip_owned(ip: str) -> bool:
        """该 IP 是否属于本机任一网卡（UDP 绑定探测，无需发包）。"""
        import socket
        probe = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        try:
            probe.bind((ip, 0))
            return True
        except OSError:
            return False
        finally:
            probe.close()

    def _sensor_command(self) -> str | None:
        config = self.livox_edit.text().strip()
        if not config or not Path(config).is_file():
            QMessageBox.warning(self, '提示',
                                '打开传感器前需要先选择 Livox 配置 JSON'
                                '（项目内默认样例见 configs/livox/）。')
            return None
        host_ip = self._livox_host_ip(config)
        if host_ip and not self._host_ip_owned(host_ip):
            QMessageBox.warning(
                self, '提示',
                f'Livox 配置里的 host IP {host_ip} 不属于本机任何网卡，'
                '驱动会 bind failed。\n'
                '请改用与现场网络匹配的配置（本机实机配置：'
                'configs/livox/MID360s_lab_config.json，'
                'host 192.168.1.50 / lidar 192.168.1.179；'
                '或按 ip -br addr 把 host IP 改成雷达网卡的地址）。')
            return None
        freq = float(self.freq_combo.currentData())
        frame = self.frame_edit.text().strip() or 'livox_frame'
        overlay = self.root / 'external' / 'fastlivo2' / 'setup.bash'
        source_overlay = f'source "{overlay}" && set +u && ' if overlay.is_file() else ''
        # 直接 exec 驱动可执行文件：QProcess 的 pid 就是节点进程，
        # SIGINT 直达（`ros2 run` 包装器会把节点留成子进程无法级联关闭）。
        node_bin = (self.root / 'install' / 'livox_ros_driver2' / 'lib' /
                    'livox_ros_driver2' / 'livox_ros_driver2_node')
        entry = (f'exec "{node_bin}"' if node_bin.is_file()
                 else 'exec ros2 run livox_ros_driver2 livox_ros_driver2_node')
        return (f'source /opt/ros/humble/setup.bash && {source_overlay}'
                f'source "{setup_script(self.root)}" && {entry} --ros-args '
                f'-r __node:=livox_lidar_publisher '
                f'-p xfer_format:=1 -p multi_topic:=0 -p data_src:=0 '
                f'-p publish_freq:={freq!r} -p output_data_type:=0 '
                f'-p frame_id:={shlex.quote(frame)} '
                f'-p user_config_path:={shlex.quote(config)} '
                f'-p cmdline_input_bd_code:=livox0000000001')

    def _sensor_force_stop(self, proc: QProcess, stage: str):
        """驱动收到 SIGINT 也可能不退出（如 SDK 初始化失败）：分级兜底。"""
        if proc is not self.sensor_process or proc.state() == QProcess.NotRunning:
            return
        if stage == 'terminate':
            proc.terminate()
            self.log.append('传感器未在 3 秒内退出：发送 SIGTERM。')
            QTimer.singleShot(2000,
                              lambda p=proc: self._sensor_force_stop(p, 'kill'))
        else:
            proc.kill()
            self.log.append('传感器仍未退出：强制结束（SIGKILL）。')

    def _toggle_sensor(self):
        if self._sensor_running():
            proc = self.sensor_process
            try:
                os.kill(proc.processId(), signal.SIGINT)
            except (OSError, ValueError, ProcessLookupError):
                proc.terminate()
            self.log.append('正在关闭传感器（Livox 驱动）…')
            QTimer.singleShot(3000,
                              lambda p=proc: self._sensor_force_stop(p, 'terminate'))
            return
        if self.process is not None:
            QMessageBox.warning(self, '提示',
                                '建图会话进行中：先停止建图，再单独打开传感器。')
            return
        command = self._sensor_command()
        if command is None:
            return
        proc = QProcess(self)
        proc.setProcessChannelMode(QProcess.MergedChannels)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('ROS_DOMAIN_ID', '89')          # 与建图会话同一隔离域
        env.insert('ROS_LOCALHOST_ONLY', '1')
        proc.setProcessEnvironment(env)
        proc.readyReadStandardOutput.connect(lambda: self._read_sensor_output(proc))
        proc.finished.connect(
            lambda code, status, p=proc: self._sensor_finished(p, code, status))
        self.sensor_process = proc
        self.log.append(f'$ {command}')
        self.log.append('打开传感器：数据将发布到 domain 89 的 /livox/lidar 与 '
                        '/livox/imu（仅供检查，不启动建图）。')
        proc.start('bash', ['-lc', command])
        self._sync_sensor_button()

    def _read_sensor_output(self, proc: QProcess):
        data = bytes(proc.readAllStandardOutput()).decode(errors='replace')
        self.log.moveCursor(self.log.textCursor().End)
        self.log.insertPlainText(data)
        self.log.moveCursor(self.log.textCursor().End)

    def _sensor_finished(self, proc: QProcess, code, _status):
        if proc is self.sensor_process:
            self.sensor_process = None
        try:
            note = ''
            if code in (11, -11):
                note = '（驱动关闭时的已知退出崩溃，不影响录制/建图流程）'
            self.log.append(f'\n[传感器进程结束，退出码 {code}]{note}')
            self._sync_sensor_button()
        except RuntimeError:  # 窗口已销毁（退出清理阶段）
            pass

    def _default_livox_config(self) -> str:
        """预选第一个 host IP 属于本机网卡的配置；都没有时留空。"""
        directory = self.root / 'configs' / 'livox'
        try:
            candidates = sorted(directory.glob('*.json'))
        except OSError:
            return ''
        for candidate in candidates:
            try:
                info = parse_livox_config(candidate)
            except ValueError:
                continue
            if host_ip_owned(info['host_ip']):
                return str(candidate)
        return ''

    def _rviz_command(self) -> str:
        config = self.root / 'pipeline' / 'mapping' / 'rviz' / 'mapping_v0.rviz'
        # 回放会话运行在 bag 时间轴上；RViz 必须同用 sim time，否则 TF 全是
        # 「extrapolation into the future」而看不到任何数据。
        extra = ' --ros-args -p use_sim_time:=true' if self.current_mode() == 'bag' else ''
        # 直接 exec rviz2：`ros2 run` 是 Python 包装进程，terminate 只会杀掉
        # 包装器并把真正的 rviz2 留成孤儿窗口。
        return (f'source /opt/ros/humble/setup.bash && '
                f'source "{setup_script(self.root)}" && '
                f'exec rviz2 -d "{config}"{extra}')

    def _toggle_rviz(self):
        if self.rviz_process is not None and self.rviz_process.state() != QProcess.NotRunning:
            self.rviz_process.terminate()
            self.rviz_button.setText('打开 RViz')
            self.log.append('已关闭 RViz')
            self._update_status_bar()
            return
        if not (self.root / 'pipeline' / 'mapping' / 'rviz' / 'mapping_v0.rviz').is_file():
            QMessageBox.critical(self, '错误', f'RViz 配置缺失：{self.root}/pipeline/mapping/rviz/'
                                               'mapping_v0.rviz')
            return
        command = self._rviz_command()
        self.rviz_process = QProcess(self)
        self.rviz_process.setProcessChannelMode(QProcess.MergedChannels)
        self.rviz_process.readyReadStandardOutput.connect(
            lambda: self._read_rviz_output(self.rviz_process))
        self.rviz_process.finished.connect(self._rviz_finished)
        env = QProcessEnvironment.systemEnvironment()
        env.insert('ROS_DOMAIN_ID', '89')          # 与建图会话同一隔离域
        env.insert('ROS_LOCALHOST_ONLY', '1')
        for key in ('SNAP', 'SNAP_LIBRARY_PATH', 'GTK_PATH', 'GTK_EXE_PREFIX',
                    'GIO_MODULE_DIR', 'GTK_IM_MODULE_FILE'):
            env.remove(key)
        self.rviz_process.setProcessEnvironment(env)
        self.rviz_process.start('bash', ['-lc', command])
        self.rviz_button.setText('关闭 RViz')
        self.log.append('已启动 RViz（ROS domain 89，显示建图话题）')
        self._update_status_bar()

    def _read_rviz_output(self, proc: QProcess):
        data = bytes(proc.readAllStandardOutput()).decode(errors='replace')
        self.log.insertPlainText(data)

    def _rviz_finished(self, _code, _status):
        try:
            self.rviz_process = None
            self.rviz_button.setText('打开 RViz')
            self._update_status_bar()
        except RuntimeError:  # 窗口已销毁
            pass

    def _kill_ros_nodes(self):
        if QMessageBox.question(self, '确认', '将结束本机所有映射相关 ROS 节点/回放进程，'
                                              '正在运行的建图会被取消。继续？') != QMessageBox.Yes:
            return
        if self.process is not None:
            try:
                os.kill(self.process.processId(), signal.SIGINT)
            except (OSError, ValueError, ProcessLookupError):
                self.process.terminate()
        if self.rviz_process is not None:
            self.rviz_process.terminate()
            self.rviz_process = None
        if self.sensor_process is not None:
            self.sensor_process.terminate()
            self.sensor_process = None
        if self.optimize_process is not None:
            self._optimize_cancelled = True
            self.optimize_process.terminate()
            self.optimize_process = None
        for pattern in ROS_NODE_PATTERNS:
            QProcess.execute('pkill', ['-f', pattern])
        self.rviz_button.setText('打开 RViz')
        self.optimize_start_button.setEnabled(True)
        self.optimize_stop_button.setEnabled(False)
        self.finish_button.setEnabled(False)
        self.mode_combo.setEnabled(True)
        self.log.append('已清理本机映射相关 ROS 节点')
        self.state_label.setText('空闲')
        self.stage_label.setText('空闲')
        self._sync_sensor_button()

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
        self.finish_button.setEnabled(False)
        self.mode_combo.setEnabled(True)
        self.state_label.setText('空闲')
        self._sync_sensor_button()

    # ---------- optimize process ----------
    def _start_optimize(self):
        if self.optimize_process is not None:
            return
        if self.process is not None:
            QMessageBox.warning(self, '提示', '建图/录制会话进行中：请先停止会话，再运行优化。')
            return
        args = self._build_optimize_arguments()
        if args is None:
            return
        self._optimize_cancelled = False
        self.log.append(f'\n$ {shlex.join(args)}')
        self.state_label.setText('优化中')
        self.optimize_process = QProcess(self)
        self.optimize_process.setProcessChannelMode(QProcess.MergedChannels)
        self.optimize_process.readyReadStandardOutput.connect(self._read_optimize_output)
        self.optimize_process.finished.connect(self._optimize_finished)
        self.optimize_process.start('bash', ['-lc', 'exec ' + shlex.join(args)])
        self.optimize_start_button.setEnabled(False)
        self.optimize_stop_button.setEnabled(True)
        self.mode_combo.setEnabled(False)

    def _stop_optimize(self):
        if self.optimize_process is not None:
            self._optimize_cancelled = True
            self.optimize_process.terminate()
            self.state_label.setText('正在停止优化')

    def _read_optimize_output(self):
        data = bytes(self.optimize_process.readAllStandardOutput()).decode(errors='replace')
        self.log.moveCursor(self.log.textCursor().End)
        self.log.insertPlainText(data)
        self.log.moveCursor(self.log.textCursor().End)

    def _optimize_finished(self, code, _status):
        self.log.append(f'\n[优化进程结束，退出码 {code}]')
        self.optimize_process = None
        self.optimize_start_button.setEnabled(True)
        self.optimize_stop_button.setEnabled(False)
        self.mode_combo.setEnabled(True)
        metrics = self._bundle_dir()
        metrics = metrics / 'eval' / 'metrics.json' if metrics else None
        if code == 0 and metrics is not None and metrics.is_file():
            self.state_label.setText('优化完成')
            self.stage_label.setText(f'优化完成 · {metrics}')
        elif self._optimize_cancelled:
            self.state_label.setText('已停止优化')
            self.stage_label.setText('已停止优化')
        else:
            self.state_label.setText('优化失败' if code != 0 else '空闲')
        self._optimize_cancelled = False

    # ---------- shared status ----------
    def _update_status_bar(self):
        mode = {'live': '在线建图', 'record': '录制数据集',
                'bag': '数据集建图', 'optimize': '离线优化'}.get(self.current_mode(), '未选择模式')
        output = self.output_edit.text().strip() or '自动时间戳目录'
        pgo = 'PGO 开' if self.pgo_check.isChecked() else 'PGO 关'
        rviz = ('RViz 开' if self.rviz_process is not None
                and self.rviz_process.state() != QProcess.NotRunning else 'RViz 关')
        mask = ('屏蔽开' if self.mask_check.isChecked()
                and self.current_mode() != 'record' else '屏蔽关')
        sensor = '传感器开' if self._sensor_running() else '传感器关'
        if self.current_mode() == 'optimize':
            package = self.package_edit.text().strip() or '未选择包'
            self.statusBar().showMessage(f'{mode} | 包: {package}')
        else:
            self.statusBar().showMessage(
                f'{mode} | {pgo} | {rviz} | {mask} | {sensor} | 输出: {output}')

    def _detected_output(self) -> str:
        """输出目录留空时，CLI 会在日志打印 `Output: <dir>`；据此轮询会话状态。"""
        text = self.output_edit.text().strip()
        if text:
            return text
        import re
        match = re.search(r'^Output: (.+)$', self.log.toPlainText(), re.M)
        if match:
            candidate = Path(match.group(1).strip())
            if (candidate / 'session.json').is_file():
                return str(candidate)
        return ''

    def _poll_session(self):
        output = self._detected_output()
        if not output or self.current_mode() == 'optimize':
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
        self.statusBar().showMessage(f'会话状态: {status} · {message[:60]}'
                                     + ('' if message else ''))


def main(args=None):
    app = QApplication(sys.argv if args is None else args)
    app.setStyle('Fusion')
    app.setStyleSheet(STYLE)
    window = Console()
    window.showMaximized()
    return app.exec_()


if __name__ == '__main__':
    raise SystemExit(main())
