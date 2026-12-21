# AGT Map Console —— 建图/优化控制台 UI 规格书（可复现描述）

> 目的：把本项目的建图/优化控制台（`apps/console/agt_map_console/app.py`）描述成一份**与实现逐项一致**的规格，
> 供其他建图软件实现同类 UI。
> 本文件以 2026-12-12 的代码为准；所有控件、默认值、命令、可见性矩阵均从运行中的程序导出（见附录 A）。
> 实现技术栈为 Python 3.10 + PyQt5；本规格的行为描述与具体 GUI 框架无关，可等价移植到 Qt/C++、Electron、网页等。

---

## 1. 目标与非目标

### 目标
1. 一个窗口覆盖三类任务：**在线传感器建图**、**数据集（rosbag2）回放建图**、**离线优化（map_package → 证据包）**。
2. UI 只是后端命令行管线（建图脚本 / 优化脚本）的**薄前端**：不绕过前置检查、会话锁、产物校验；不直接调用算法。
3. 所有会产生副作用的操作都有明确按钮；所有破坏性操作都有确认；失败如实显示，不伪造成功。
4. 会话运行在**独立 ROS domain**，与机器人运行时隔离。

### 非目标
- 不在 UI 内做算法、不做地图渲染（地图查看由独立的 MapStudio 完成）。
- 不做多会话并发（同一时刻一个建图进程 + 一个优化进程）。
- 不做远程/多机控制。

---

## 2. 运行环境与启动（复现步骤）

```bash
cd /home/hong/aicode/mapmakefastlio
bash scripts/mapping_console.sh          # 打开窗口；--help 打印用法后退出
```

| 项 | 值 |
|---|---|
| 启动脚本 | `scripts/mapping_console.sh` |
| 进程 | `python3 -m agt_map_console.app` |
| 仓库根解析 | 环境变量 `AGT_MAP_REPOSITORY`（兼容旧名 `AGT_MAPPING_REPOSITORY`），否则取 `app.py` 向上第 3 级目录 |
| Python 路径 | `PYTHONPATH=<repo>:<repo>/apps/console` |
| 显示 | 需要 `DISPLAY`（本机 `:0`）；Wayland 下可 `QT_QPA_PLATFORM=xcb` |
| 依赖 | PyQt5；后端命令另行需要 ROS 2 Humble 环境 |

启动脚本内容（等价）：

```bash
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
[[ "${1:-}" == "--help" || "${1:-}" == "-h" ]] && { echo "usage: mapping_console.sh"; exit 0; }
export AGT_MAP_REPOSITORY="$ROOT"
export PYTHONPATH="$ROOT/apps/console:$ROOT"
exec python3 -m agt_map_console.app "$@"
```

---

## 3. 窗口与布局

| 项 | 值 |
|---|---|
| 标题 | `AGT Map Console` |
| 最小尺寸 / 初始尺寸 | 1040×700 / 1320×880，启动后最大化 |
| 主题 | `Fusion` 调色板 + 深色样式表（见 §10） |

```
┌──────────────────────────────────────────────────────────────────────────────┐
│ AGT Map Console                                   [状态徽标: 空闲/运行状态]   │
│ 在线传感器建图 · 数据集回放建图 · 离线优化证据包                               │
├───────────────────────────────────┬──────────────────────────────────────────┤
│ 左栏（可滚动）                    │ 右栏                                     │
│  ┌ 运行模式 ─────────────────┐    │  ┌ 现有话题（ROS domain 89 视图）─────┐  │
│  │ 模式下拉 / RViz / PGO     │    │  │ [刷新话题]                         │  │
│  ├ 保存位置（建图输出）──────┤    │  │ 话题列表（只读）                   │  │
│  ├ 在线传感器设置 ───────────┤    │  └────────────────────────────────────┘  │
│  ├ 数据集（rosbag2 回放）────┤    │  ┌ 会话状态与日志 ───────────────────┐  │
│  ├ 雷达遮挡屏蔽 ─────────────┤    │  │ 阶段行：status · message           │  │
│  ├ 离线优化 ─────────────────┤    │  │ 日志（等宽、只读、随进程输出滚动） │  │
│  ├ 快捷操作（RViz / 清理）───┤    │  └────────────────────────────────────┘  │
│  └───────────────────────────┘    │                                          │
├───────────────────────────────────┴──────────────────────────────────────────┤
│ [预览计划(dry-run)] [开始建图] [停止] [结束录制(在线)] [打开输出目录]         │
├──────────────────────────────────────────────────────────────────────────────┤
│ 状态栏：模式 | PGO 开/关 | RViz 开/关 | 屏蔽开/关 | 输出: …                   │
└──────────────────────────────────────────────────────────────────────────────┘
```

- 主体是水平 `QSplitter`，左右初始宽度 760 / 560，伸缩比 3 : 2。
- 左栏是一个纵向滚动区，分组按下列顺序排列：
  `运行模式` → `保存位置（建图输出）` → `在线传感器设置（livox_ros_driver2 MID360）` → `数据集（rosbag2 回放）` → `雷达遮挡屏蔽（车体/设备遮挡点云滤除，仅建图模式）` → `离线优化（loops → PGO → BA → 重建 → 评估）` → `快捷操作`。
- 右栏两个分组：`现有话题（ROS domain 89 视图）`（伸缩 1）、`会话状态与日志`（伸缩 2）。
- 底部操作条 5 个按钮，状态栏 1 行。

---

## 4. 四种模式与可见性矩阵

模式下拉框四项（显示文本 → 内部值）：

| 显示文本 | 内部值 |
|---|---|
| 在线传感器建图（MID360 live） | `live` |
| 录制数据集（仅采集原始 Livox，不建图） | `record` |
| 数据集建图（rosbag2 回放） | `bag` |
| 离线优化（map_package → 证据包） | `optimize` |

默认选中 `live`。切换模式时按下列矩阵显示/隐藏控件（✓=显示）：

| 控件 | live | record | bag | optimize |
|---|:--:|:--:|:--:|:--:|
| 在线传感器设置（组） | ✓ | ✓ | | |
| 数据集（组） | | | ✓ | |
| 离线优化（组） | | | | ✓ |
| 保存位置（组） | ✓ | ✓ | ✓ | |
| 雷达遮挡屏蔽（组） | ✓ | | ✓ | |
| RViz 勾选 / PGO 勾选 | ✓ | | ✓ | |
| 预览计划（dry-run）按钮 | ✓ | ✓ | ✓ | |
| 开始建图 / 录制数据集 / 停止 / 打开输出目录 | ✓ | ✓ | ✓ | |
| 结束录制（在线）按钮 | ✓ | ✓ | | |

`record`（录制数据集）模式复用在线传感器设置与输出目录，仅录制 `/livox/lidar`、
`/livox/imu`（及附加录制话题）到 `<输出>/raw_bag`，不启动 FAST-LIVO2 建图/导出；
开始按钮文案变为「开始录制数据集」，不显示屏蔽/RViz/PGO（这些只作用于建图）。

始终可见：模式组、快捷操作组、右栏（话题 + 日志）、状态栏。

状态栏文本：

- 建图模式：`{在线建图|录制数据集|数据集建图} | PGO 开/关 | RViz 开/关 | 屏蔽开/关 | 输出: {输出目录 或 "自动时间戳目录"}`
- 优化模式：`离线优化 | 包: {map_package 路径 或 "未选择包"}`
- 会话轮询有结果时覆盖为：`会话状态: {status} · {message 前 60 字}`

---

## 5. 控件清单（类型 / 默认值 / 范围）

### 5.1 运行模式组

| 用途 | 控件 | 默认 | 说明 |
|---|---|---|---|
| 模式选择 | 下拉框 | `live` | 见 §4 |
| 建图时同时打开 RViz 实时观看 | 复选框 | 勾选 | 映射为 `--rviz` / `--no-rviz` |
| 启用 PGO 回环优化（需外部 PGO overlay） | 复选框 | 未勾选 | 映射为 `--pgo` / `--no-pgo` |

### 5.2 保存位置（建图输出）组

| 用途 | 控件 | 默认 | 占位/说明 |
|---|---|---|---|
| 输出目录 | 文本框 + 「选择位置」（目录选择对话框） | 空 | 占位：`留空自动生成时间戳目录；建好图保存在 <目录>/map_package`；提示：`在线模式还会把原始 Livox 数据录制到 <输出目录>/raw_bag（可离线重放）。` |

### 5.3 在线传感器设置组

| 用途 | 控件 | 默认 | 范围/说明 |
|---|---|---|---|
| Livox 配置 JSON | 文本框 + 「选择配置」（文件对话框，过滤 `JSON (*.json)`） | 空 | 占位：`必填：MID360_config.json（含 host/lidar IP）` |
| 设备标签 | 下拉框 | `bunker_v1` | `bunker_v1（整车）`、`yhs_v1（仅传感器）` |
| 发布频率 Hz | 下拉框 | `10` | `5 / 10 / 20 / 50`（Livox 驱动约束） |
| frame_id | 文本框 | `livox_frame` | 空时回退为 `livox_frame` |
| 自动结束（秒，0=手动） | 数值框 | `0` | 0–86400，步长 1 |
| IMU 停摆超时（秒，0=关闭） | 数值框 | `5` | 0–120，步长 1 |
| 附加录制话题 | 文本框 | 空 | 逗号分隔；雷达/IMU 始终录制 |

组内提示：`结束后自动关闭 raw_bag 并走与回放相同的 verified 导出流程；「结束录制」按钮或在 domain 89 调 /mapping/session/finish。`

### 5.4 数据集（rosbag2 回放）组

| 用途 | 控件 | 默认 | 范围/说明 |
|---|---|---|---|
| 数据集目录 | 文本框 + 「选择数据集」（目录对话框） | 空 | 占位：`选择包含 metadata.yaml 的 rosbag2 目录` |
| 回放速率 | 数值框 | `1.0` | 0.1–4.0，步长 0.1 |

### 5.5 雷达遮挡屏蔽组（live 与 bag 共用）

| 用途 | 控件 | 默认 | 范围 |
|---|---|---|---|
| 启用屏蔽 | 复选框 | 未勾选 | 文案：`启用屏蔽（只过滤 LIO 输入的点云，不改动回放/录制数据）` |
| 方位角 min / max（°） | 数值框 ×2 | `-40` / `40` | −180–180 |
| 俯仰角 min / max（°） | 数值框 ×2 | `-20` / `20` | −90–90 |
| 距离 min / max（m） | 数值框 ×2 | `0` / `3` | 0–100 / 0.1–100，步长 0.1 |
| 预览 | 自绘小部件 160×160 | — | 俯视示意：圆盘 + 方位扇形，半径按 `range_max/10` 归一（0.15–1.0） |

六个数值框与复选框任一变化即重绘预览。参数以 `az_min,az_max,el_min,el_max,r_min,r_max`（`:g` 格式）拼成 `--lidar-mask` 的值。

### 5.6 离线优化组

| 用途 | 控件 | 默认 | 范围/说明 |
|---|---|---|---|
| map_package 目录 | 文本框 + 「选择包」（目录对话框） | 空 | 占位：`选择 map_package 目录（含 patches/ 与 poses.txt）` |
| 重建 voxel [m] | 数值框 | `0.1` | 0.01–1.0，步长 0.01 |
| 评估 voxel [m] | 数值框 | `0.2` | 0.05–2.0，步长 0.05 |
| 跳过回环补检（`--skip-loops`） | 复选框 | 未勾选 | |
| 同时导出 ascii PLY | 复选框 | 未勾选 | |
| 覆盖已有证据包（`--force`） | 复选框 | 未勾选 | |

按钮 5 个：运行优化、停止优化（初始禁用）、查看指标、校验证据包、打开证据包。
组内提示：`产出 <map_package>/optimization/：hba_export、logs、maps、eval、manifest.yaml、checksums.sha256（可一键校验）。`

### 5.7 快捷操作组

| 按钮 | 行为 |
|---|---|
| 打开 RViz / 关闭 RViz（文字随状态切换） | 见 §6.6 |
| 关闭所有 ROS 节点 | 见 §6.7 |

### 5.8 右栏

| 用途 | 控件 | 默认 |
|---|---|---|
| 话题状态行 | 标签 | `尚未刷新`；刷新后：`{n} 个话题（建图会话在 domain 89 中运行时可见）` |
| 话题列表 | 列表（不可选） | 空 |
| 阶段行 | 标签 | `等待启动`；轮询后：`{status} · {message}` |
| 日志 | 多行文本（只读，等宽） | 空 |

### 5.9 底部操作条

| 按钮 | 初始状态 | 行为 |
|---|---|---|
| 预览计划（dry-run） | 启用 | §6.3 |
| 开始建图（record 模式文案为「开始录制数据集」） | 启用 | §6.4 |
| 停止 | 禁用 | §6.5 |
| 结束录制（在线） | 禁用 | §6.8（live/record 运行中启用） |
| 打开输出目录 | 启用 | §6.9 |

---

## 6. 按钮行为与精确命令

约定：`<root>` = 仓库根；`<setup>` = `<root>/install/setup.bash`；`<root>/external/fastlivo2/setup.bash` 为外部传感器 overlay（存在才 source）。

### 6.1 建图参数构建（live / record / bag 共用函数，纯函数、可单测）

校验（失败则弹警告并返回 `None`，不启动任何进程）：

- 脚本 `<root>/scripts/run_mapping.sh` 必须存在，否则弹错误。
- live/record：Livox 配置 JSON 必须是已存在的文件。
- record：不传 `--rviz`/`--pgo`/`--lidar-mask`，只传 `--live --record-only` 与传感器参数。
- bag：数据集目录必须是已存在的目录。
- 输出目录可空（后端自动生成时间戳目录）。

命令（参数顺序固定）：

```bash
# live
<root>/scripts/run_mapping.sh --live [<output>] \
  --livox-config <cfg.json> --robot <bunker_v1|yhs_v1> \
  --publish-freq <5|10|20|50> --frame-id <frame_id> \
  --duration <sec> --sensor-stall-seconds <sec> [--record-topics <csv>] \
  --setup <setup> (--rviz|--no-rviz) (--pgo|--no-pgo) [--lidar-mask <6 个值>] [--dry-run]

# bag
<root>/scripts/run_mapping.sh <bag_dir> [<output>] --rate <rate> \
  --setup <setup> (--rviz|--no-rviz) (--pgo|--no-pgo) [--lidar-mask <6 个值>] [--dry-run]
```

所有数值以 `:g` 格式（无多余尾零）拼入参数。

### 6.2 优化参数构建（纯函数、可单测）

校验：脚本 `<root>/scripts/optimize_map_package.sh` 存在；`<package>/patches/` 目录存在。

```bash
<root>/scripts/optimize_map_package.sh run --package <pkg> \
  --voxel <v> --eval-voxel <e> [--skip-loops] [--ascii] [--force]
```

### 6.3 预览计划（dry-run）

- 用 6.1 的参数追加 `--dry-run`，同步执行（`subprocess.run`，捕获 stdout/stderr，超时 120 s）。
- 退出码 ≠ 0：弹错误框显示 stderr（或退出码）。
- 退出码 0：弹信息框，标题 `建图计划（dry-run，不启动任何节点）`，正文为完整命令，展开详情为 stdout（JSON 计划）。
- 不写任何文件、不启动 ROS 节点。

### 6.4 开始建图

1. 若已有建图进程在跑，直接返回。
2. 构建参数（6.1）；失败返回。
3. 日志追加 `$ <命令>`，状态徽标置 `启动中`。
4. 以子进程方式启动：`bash -lc "<命令>"`，标准输出/错误合并。
5. 进程输出实时追加到日志（光标始终移至末尾）。
6. 禁用「开始建图」、启用「停止」；live 模式同时启用「结束录制（在线）」。
7. 进程结束时：日志追加 `[进程结束，退出码 N]`；`开始建图` 重新启用，`停止`/`结束录制` 禁用；状态徽标置 `空闲`。

> 移植要求：入口脚本链必须用 `exec` 传递 PID（脚本 → python → launch 环境脚本 → `ros2 launch`），否则「停止」的信号到不了真正的进程。

### 6.5 停止（建图）

- 对建图子进程发送终止信号（`terminate()`），状态徽标置 `正在停止`。
- 后端收到信号后取消会话（`session.json` → `cancelled`），**不导出部分结果**。

### 6.6 打开 RViz / 关闭 RViz

- 运行中再次点击：终止 RViz 进程，按钮文字恢复 `打开 RViz`，日志 `已关闭 RViz`。
- 未运行时启动：

```bash
bash -lc 'source /opt/ros/humble/setup.bash && source "<setup>" && exec ros2 run rviz2 rviz2 -d "<root>/pipeline/mapping/rviz/mapping_v0.rviz"'
```

  环境：注入 `ROS_DOMAIN_ID=89`、`ROS_LOCALHOST_ONLY=1`；移除 `SNAP`、`SNAP_LIBRARY_PATH`、`GTK_PATH`、`GTK_EXE_PREFIX`、`GIO_MODULE_DIR`、`GTK_IM_MODULE_FILE`（避免 snap 版 RViz 库冲突）。
  回放（数据集）模式下追加 `--ros-args -p use_sim_time:=true`，与 bag 时钟对齐（否则 TF 查询全部落在「未来」而看不到任何数据）。
  按钮文字变 `关闭 RViz`，日志 `已启动 RViz（ROS domain 89，显示建图话题）`。

  RViz 配置 `mapping_v0.rviz` 的 Fixed Frame 为 `camera_init`；TF 链由 FAST-LIVO2 的
  `camera_init -> livox_imu`（动态）与 launch 补发的 `livox_imu -> lidar_link`（静态外参）组成。
  显示话题：`/cloud_registered`、`/cloud_registered_lidar`、`/mapping/frontend/cloud`、
  `/mapping/frontend/path`、`/mapping/frontend/odometry`、`/path`、`/aft_mapped_to_init`、
  `/livox/mask_markers`、`/pgo/loop_markers`、`/mapping/backend/map_pose`。

### 6.7 关闭所有 ROS 节点

1. 确认框：`将结束本机所有映射相关 ROS 节点/回放进程，正在运行的建图会被取消。继续？`；取消则不做任何事。
2. 终止建图进程与 RViz 进程。
3. 对下列每个模式执行 `pkill -f <模式>`：

```
fastlivo_mapping            mapping_frontend_adapter_node   frontend_map_exporter
mapping_wait_ready          mapping_export_verified         lidar_mask_node
mapping_live_supervisor     livox_ros_driver2_node          pgo_backend_node
pgo_node                    rosbag2_player                  ros2 bag record
rviz2
```

4. 日志 `已清理本机映射相关 ROS 节点`，状态徽标 `空闲`。

> 移植时按自家软件的进程名替换该列表。

### 6.8 结束录制（在线）

仅 live/record 模式会话运行中可用。后台执行一次服务调用，完成后把退出码与输出写入日志：

```bash
bash -lc 'source /opt/ros/humble/setup.bash && source "<setup>" && ROS_DOMAIN_ID=89 ROS_LOCALHOST_ONLY=1 ros2 service call /mapping/session/finish std_srvs/srv/Trigger "{}"'
```

日志先写 `请求结束在线录制（/mapping/session/finish）…`。后端收到后关闭原始 bag 录制并自动走 verified 导出；**无需再点停止**。

### 6.9 打开输出目录 / 打开证据包

- 输出目录：用系统默认文件管理器打开；为空时提示 `尚未设置输出目录；留空时由 CLI 自动生成时间戳目录。`
- 证据包：打开 `<package>/optimization`；不存在时提示 `尚未运行优化：证据包目录不存在。`

### 6.10 运行优化 / 停止优化

- 运行：构建参数（6.2）→ 日志追加 `$ <命令>` → 状态徽标 `优化中` → `bash -lc "<命令>"` 启动，输出实时进日志 → 禁用 `运行优化`、启用 `停止优化`。
- 停止：对优化子进程 `terminate()`，状态徽标 `正在停止优化`。
- 结束：日志追加 `[优化进程结束，退出码 N]`；恢复按钮；退出码 0 且 `<package>/optimization/eval/metrics.json` 存在 → 状态徽标 `优化完成`、阶段行显示 metrics 路径；退出码 ≠ 0 → `优化失败`；否则 `空闲`。

### 6.11 查看指标

- 读取 `<package>/optimization/eval/metrics.json`；不存在则提示 `尚未生成 eval/metrics.json；先运行优化。`
- 同时从 `<package>/optimization/manifest.yaml` 摘出以 `loops:`、`error_before`、`error_after`、`total_seconds`、`patches:` 开头的行作为摘要置于顶部。
- 弹出信息框：标题 `优化指标（eval/metrics.json）`，正文 `voxel 统一口径的 MME / 厚度 / planar：`，展开详情为摘要 + 格式化 JSON。
- 读取/解析失败弹错误框。

### 6.12 校验证据包

- 证据包或 `checksums.sha256` 不存在 → 提示 `证据包不存在或缺少 checksums.sha256。`
- 在 `<package>/optimization` 目录同步执行（超时 600 s）：

```bash
sha256sum -c checksums.sha256 --quiet
```

- 退出码 0 → 信息框 `校验通过：checksums.sha256 全部校验通过（SHA-256 一致）。`
- 否则 → 错误框显示 stdout/stderr。
- 执行异常（超时等）→ 错误框 `校验失败：{异常}`。

### 6.13 刷新话题

```bash
bash -lc 'source /opt/ros/humble/setup.bash && [source "<root>/external/fastlivo2/setup.bash" && ]source "<setup>" && ros2 topic list -t'
```

环境注入 `ROS_DOMAIN_ID=89`、`ROS_LOCALHOST_ONLY=1`。解析每行 `名称 [类型]`，只保留以 `/` 开头的话题，显示为 `名称   [类型]`，只读、不可勾选。

---

## 7. 进程与状态管理

| 项 | 规则 |
|---|---|
| 进程模型 | 每个任务一个子进程（`bash -lc "<命令>"`），stdout/stderr 合并后流式写入日志 |
| 并发 | 同一时刻最多 1 个建图进程、1 个优化进程；重复点击「开始」无效 |
| 按钮状态 | 建图：`开始` 与 `停止` 互斥；`结束录制` 仅在 live 运行中启用。优化：`运行` 与 `停止` 互斥 |
| 会话轮询 | 定时器每 1000 ms 读取 `<output>/session.json`（建图模式且输出目录非空时）；解析失败静默忽略 |
| 轮询更新 | 状态徽标 = `status`；阶段行 = `{status} · {message}`；状态栏 = `会话状态: {status} · {message[:60]}` |
| 任务边界 | UI 不解释后端日志内容，只展示；成功判定以后端退出码与产物文件为准（优化：`exit==0` 且 `eval/metrics.json` 存在） |

---

## 8. 错误处理约定

| 场景 | UI 行为 |
|---|---|
| 输入缺失/无效（未选数据集、未选 Livox 配置、包无 `patches/`） | 警告框，不启动 |
| 入口脚本不存在 | 错误框显示路径 |
| dry-run 非零退出 | 错误框显示 stderr |
| 产物缺失（metrics.json / checksums.sha256） | 信息框提示先运行优化 |
| 证据包校验失败 | 错误框显示校验输出 |
| 后端运行失败 | 只在日志显示后端错误输出；状态徽标 `空闲`（建图）或 `优化失败`（优化） |
| 破坏性操作（清理全部节点） | 必须二次确认 |

---

## 9. UI 依赖的后端 CLI 契约（其他软件按此对接）

UI 不直接依赖 ROS 消息，只依赖下列命令行与文件约定。

### 9.1 建图脚本

`scripts/run_mapping.sh`（入口 `python3 -m pipeline.mapping.cli`）

| 参数 | 含义 |
|---|---|
| `<bag>` 位置参数 / `--live [<output>]` | 输入：数据集目录，或在线模式（位置参数作输出目录） |
| `--record-only` | 与 `--live` 一起用：仅录制原始数据集到 `<output>/raw_bag`，不建图/不导出 |
| `--livox-config` `--robot` `--publish-freq` `--frame-id` `--duration` `--sensor-stall-seconds` `--record-topics` | 在线传感器参数 |
| `--rate` | 回放速率 |
| `--setup` | 工作区 `install/setup.bash` |
| `--rviz` / `--no-rviz` | 是否启动 RViz |
| `--pgo` / `--no-pgo` | 是否启用外部 PGO |
| `--lidar-mask=<a,b,c,d,e,f>` | 遮挡屏蔽（度/米）。负数方位角必须用 `=` 形式；空格形式会被 CLI 自动归一化 |
| `--dry-run` | 只输出 JSON 计划，不启动节点、不写文件 |

输出约定：

- 前置检查失败：退出码 **2**，stderr 形如 `Mapping preflight failed: {原因}`。
- dry-run 成功：stdout 为 JSON 计划，字段含 `mode`、`output`、`raw_bag`（live）、`command`、`environment`（`ROS_DOMAIN_ID`、`ROS_LOCALHOST_ONLY`）、`network_hint`（live）等。
- 会话在独立 ROS domain（默认 89）运行；输出目录必须为新/空目录。
- 会话状态文件 `<output>/session.json`：

```json
{
  "schema_version": 1, "session_id": "<hex>", "status": "replaying",
  "created_at": "<iso8601>", "updated_at": "<iso8601>",
  "bag_path": "...", "lidar_topic": "...", "imu_topic": "...",
  "options": { "...": "..." }, "message": "...",
  "history": [ { "status": "...", "time": "...", "message": "..." } ]
}
```

  状态取值（按生命周期）：`preparing` → `ready` → `replaying`（bag）/ `recording`（live）→ `finishing` → `raw_bag_closed`（live）→ `draining` → `exporting` → `verifying` → `completed`；异常：`failed`、`cancelled`。
  `completed` 时附带 `artifact_path`、`artifact_verified`、`backend_id`、`reference_type`、`keyframe_count`、`map_point_count`、`map_frame`。
- 成功产物：`<output>/map_package/`（`patches/`、`poses.txt`、`poses_timed.txt`、`map.pcd`、`calibration.yaml`、`metadata.yaml`、`manifest.yaml`、`checksums.sha256`）；live 另有 `<output>/raw_bag/`。
- 在线结束：服务 `/mapping/session/finish`（`std_srvs/srv/Trigger`），或创建 `<output>/STOP_MAPPING` 文件，或 `--duration` 到时。

### 9.2 优化脚本

`scripts/optimize_map_package.sh run`（入口 `python3 -m pipeline.optimization.cli`）

| 参数 | 含义 |
|---|---|
| `--package` | map_package 目录（必填，须含 `patches/`） |
| `--voxel` / `--eval-voxel` | 重建 / 评估体素 [m] |
| `--skip-loops` | 跳过回环补检（写空 `loops.jsonl`） |
| `--ascii` | 额外导出 `*_ascii.ply` |
| `--force` | 覆盖非空证据包 |

输出约定：

- 失败：退出码 **2**，stderr 形如 `[agt_map_optimization] FAILED: {原因}`。
- 成功：stdout 为 JSON 摘要（`bundle`、`patches`、`loops{accepted,verified}`、`pgo{error_before,error_after}`、`metrics`、`stage_seconds`、`total_seconds`、`refined_map`）。
- 证据包 `<package>/optimization/`：

```
config.yaml      hba_export/      logs/      maps/global_map_refined.ply
eval/metrics.txt eval/metrics.json manifest.yaml   checksums.sha256   README.md
```

  `eval/metrics.json` 形如 `{"map.pcd": {"points": N, "mme": x, "thickness_cm": y, "planar": z}, "global_map_refined.ply": {...}}`。
  `checksums.sha256` 行格式 `{sha256}  {相对路径}`，覆盖除自身外的全部文件，可 `sha256sum -c checksums.sha256 --quiet` 校验。

### 9.3 环境

| 变量 | 用途 |
|---|---|
| `AGT_MAP_REPOSITORY` | 仓库根（UI 与脚本共用） |
| `ROS_DOMAIN_ID=89`、`ROS_LOCALHOST_ONLY=1` | 会话与 RViz/话题查询的隔离域 |
| `DISPLAY` / `QT_QPA_PLATFORM` | 图形环境 |

---

## 10. 视觉规范

| 元素 | 颜色 / 样式 |
|---|---|
| 背景 / 文字 | `#141821` / `#d8dee9` |
| 分组 | 背景 `#1b2029`，边框 `#2c3440`，圆角 10px，标题 `#7aa2f7` 加粗 |
| 输入控件 | 背景 `#0f131a`，边框 `#2c3440`，圆角 6px；聚焦边框 `#7aa2f7` |
| 按钮（默认） | 背景 `#2c3440`，边框 `#36415a`，圆角 8px，加粗；悬停 `#36415a`；禁用文字 `#5c6472` |
| 按钮 `start`（开始/运行） | 背景 `#2a4a35`，边框 `#3f7a51`，文字 `#9ece6a` |
| 按钮 `stop`（停止） | 背景 `#4a2a2f`，边框 `#7a3f48`，文字 `#f7768e` |
| 按钮 `danger`（清理） | 背景 `#3a2a1f`，边框 `#7a5a3f`，文字 `#e0af68` |
| 按钮 `accent`（预览/RViz/查看/校验/打开） | 背景 `#22304a`，边框 `#3d5a8a`，文字 `#7aa2f7` |
| 状态徽标 | 背景 `#223042`，文字 `#9ece6a`，圆角 6px |
| 复选框指示器 | 16×16，圆角 4px；勾选 `#7aa2f7` |
| 日志 | 等宽字体，背景 `#0f131a` |
| 分隔条 | `#2c3440`，宽 4px |

配色语义：绿 = 可开始/成功；红 = 停止/失败；橙 = 破坏性；蓝 = 信息/辅助。

---

## 11. 测试与验收

自动化（无显示器）：`QT_QPA_PLATFORM=offscreen python3 -m pytest tests/unit/test_console_ui.py -p no:anyio -p no:cacheprovider`

| 用例 | 断言 |
|---|---|
| 全部按钮存在 | 17 个按钮文本齐全（§5/§6） |
| 四种模式 | 下拉数据为 `live / record / bag / optimize` |
| live 控件存在 | Livox 配置、设备、频率（4 项）、frame、时长、停摆、附加话题 |
| optimize 控件存在 | 包路径、两个 voxel、三个复选框 |
| 模式切换可见性 | live 显示 live 组、隐藏 optimize 组；optimize 反之 |
| bag 参数 | 位置参数顺序、`--rate`、`--no-pgo`、`--lidar-mask`、`--setup`；dry-run 追加在末尾 |
| live 参数 | `--live`、`--livox-config`、`--robot bunker_v1`、`--publish-freq 10`、`--duration 30`、`--sensor-stall-seconds 8`、`--record-topics /tf,/clock` |
| live 缺配置 | 构建返回 `None` |
| optimize 参数 | `run --package`、`--voxel 0.2`、`--eval-voxel 0.3`、`--skip-loops`、`--ascii`、`--force` |
| optimize 缺包 | 构建返回 `None` |

人工冒烟：
1. `bash scripts/mapping_console.sh --help` → 打印用法，退出码 0。
2. `DISPLAY=:0 bash scripts/mapping_console.sh` → 窗口标题 `AGT Map Console`，进程存活，日志无 Qt 异常。
3. 切换三模式，控件按 §4 矩阵显示/隐藏。

---

## 12. 移植清单（其他建图软件实现同类 UI 时替换什么）

| 本项目中的值 | 替换为 |
|---|---|
| `<root>/scripts/run_mapping.sh` 及其参数 | 自家建图入口及其参数 |
| `<root>/scripts/optimize_map_package.sh run` 及其参数 | 自家优化入口 |
| `<root>/install/setup.bash`、`<root>/external/fastlivo2/setup.bash` | 自家环境脚本 |
| `<root>/pipeline/mapping/rviz/mapping_v0.rviz` | 自家 RViz 配置 |
| `/mapping/session/finish` | 自家"结束采集"服务（或改为写停止文件） |
| `ROS_DOMAIN_ID=89` | 自家隔离域 |
| `ros2 topic list -t` | 自家话题枚举命令 |
| `<output>/session.json` 路径与状态取值 | 自家会话状态文件 |
| `<output>/map_package`、`<output>/raw_bag` | 自家产物目录 |
| `<package>/optimization/eval/metrics.json`、`checksums.sha256` | 自家指标与校验文件 |
| `ROS_NODE_PATTERNS`（§6.7） | 自家进程名 |
| Livox 配置/频率/设备标签等传感器字段 | 自家传感器参数 |

可原样保留的通用设计：模式切换与可见性矩阵、参数构建与校验函数（纯函数、可单测）、dry-run 预览、进程与按钮互斥、流式日志、会话状态轮询、结束采集按钮、产物查看与校验按钮、破坏性操作确认、隔离域、错误处理约定、配色语义。

---

## 附录 A：运行时导出（与 §4/§5 一致的实测清单）

窗口：`AGT Map Console`，最小 1040×700。

分组（9 个）：现有话题（ROS domain 89 视图）、会话状态与日志、运行模式、保存位置（建图输出）、在线传感器设置（livox_ros_driver2 MID360）、数据集（rosbag2 回放）、雷达遮挡屏蔽（车体/设备遮挡点云滤除，仅建图模式）、离线优化（loops → PGO → BA → 重建 → 评估）、快捷操作。

按钮（17 个，初始可用状态）：

| 分组 | 按钮 | 初始启用 |
|---|---|:--:|
| 现有话题 | 刷新话题 | ✓ |
| 保存位置 | 选择位置 | ✓ |
| 在线传感器设置 | 选择配置 | ✓ |
| 数据集 | 选择数据集 | ✓ |
| 离线优化 | 选择包 / 运行优化 / 查看指标 / 校验证据包 / 打开证据包 | ✓ |
| 离线优化 | 停止优化 | ✗ |
| 快捷操作 | 打开 RViz / 关闭所有 ROS 节点 | ✓ |
| 底部 | 预览计划（dry-run） / 开始建图 / 打开输出目录 | ✓ |
| 底部 | 停止 / 结束录制（在线） | ✗ |

数值框实测范围与默认值：

| 位置 | 范围 | 步长 | 默认 |
|---|---|---|---|
| 在线：自动结束秒 | 0–86400 | 1 | 0 |
| 在线：IMU 停摆超时 | 0–120 | 1 | 5 |
| 数据集：回放速率 | 0.1–4 | 0.1 | 1 |
| 屏蔽：方位 min / max | −180–180 | 1 | −40 / 40 |
| 屏蔽：俯仰 min / max | −90–90 | 1 | −20 / 20 |
| 屏蔽：距离 min / max | 0–100 / 0.1–100 | 0.1 | 0 / 3 |
| 优化：重建 voxel | 0.01–1 | 0.01 | 0.1 |
| 优化：评估 voxel | 0.05–2 | 0.05 | 0.2 |

模式可见性实测：

```
live     -> live_group, mask_group, output_group, rviz_check, pgo_check,
            preview_button, start_button, stop_button, finish_button, open_output_button
bag      -> bag_group, mask_group, output_group, rviz_check, pgo_check,
            preview_button, start_button, stop_button, open_output_button
optimize -> optimize_group
```

---

## 附录 B：已知限制（如实记录）

1. 输出目录留空时，后端自动生成时间戳目录，UI 无法得知该路径，**会话状态轮询不显示**（只有进程日志）。
2. 雷达屏蔽的 `min < max` 约束、以及"lio_odom 录制数据集不允许屏蔽"规则由后端校验；UI 不预检，违规时后端在启动阶段报错，日志可见。
3. 在线路径的真实传感器全链路未经实机验证（无物理 MID360）；dry-run 与单元测试已覆盖参数与计划。
4. `--pgo` 依赖外部 PGO overlay，UI 已接线但该路径未实测。
5. 「停止」发送终止信号后不等待后端清理；是否完成取消以 `session.json` 与日志为准。
