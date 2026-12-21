# UI 修复说明与跨项目检查清单

> 适用项目：AGT Map（`apps/console/agt_map_console`、`pipeline/mapping`、`scripts/run_mapping.sh`）
> 覆盖范围：**整个 UI 的历次修改**（按时间顺序，从早期功能建设到两轮集中修复）
> 用途：本文档面向「需要检查是否有类似问题的另一个项目」，按「问题 → 根因 → 修复 → 通用检查要点」组织，最后一节给出可直接勾选的自查清单。

---

## 0. 修改时间线（全部 UI 相关提交）

| 提交 | 日期 | 类型 | 内容摘要 |
|---|---|---|---|
| `1fe5e6a` | 12-21 | feat | 项目内固化 MID360/AVIA/MID360s 三种机型 Livox 默认配置；Avia2 段显式驱动限制提示 |
| `9ec4186` | 12-21 | feat | 增加「打开/关闭传感器」独立开关（Livox 驱动）；互斥处理；直接 exec 驱动；驱动关闭崩溃友好说明 |
| `d80f8b4` | 12-21 | fix | 打开传感器前校验 Livox host IP 归属，避免 `bind failed`；新增 `MID360s_lab_config.json` |
| `e13aa05` | 12-21 | feat | 新增「检测传感器 IP」按钮与 `livox_probe` 探测模块（配置解析/UDP 绑定/网卡定位/ARP 邻居） |
| `39faeaa` | 12-21 | feat | IP 检测失败时生成「如何修改配置文件」指引（推荐候选地址 + 字段级改法） |
| `24b014f` | 12-21 | fix | 启动前拦截非空输出目录；传感器退出码 11/-11 友好说明；恢复默认配置 IP |
| `d5031a8` | 12-21 | fix | **RViz 不显示数据/点云**（Fixed Frame 与 TF 链对齐、静态外参 TF、话题补全、sim time） |
| `23d0134` | 12-22 | fix | **旧 UI 全部问题**（负值掩码解析、录制数据集模式、进程/状态/互斥/适配、测试稳定性） |

> 说明：`1fe5e6a → 24b014f` 是「UI 功能建设与早期缺陷修补」；`d5031a8`、`23d0134` 是两轮集中修复。本文档第 3 节按问题域分类，覆盖全部八个提交（第 3.F 之前为后期修复，第 7 节汇总早期功能建设的问题与修复）。

---

## 1. 背景与范围

真机使用中，建图控制台（PyQt5 GUI）先后暴露两类问题：

1. **RViz 打开后既没有点云也没有轨迹**（可视化链路）；
2. **UI 交互 / 参数 / 状态管理的一系列 bug**，其中 `--lidar-mask` 负值解析会让「勾选雷达屏蔽」必然启动失败。

此外还做了传感器独立开关、IP 探测、输出目录拦截等补偿性功能。修复覆盖四个层面：

| 层面 | 文件 |
|---|---|
| 控制台 UI | `apps/console/agt_map_console/app.py` |
| CLI 入口 | `pipeline/mapping/cli.py`、`scripts/run_mapping.sh`、`scripts/mapping_launch_env.sh` |
| 会话 launch / 节点 | `pipeline/mapping/{snapshot,live_launch,session_launch,live_supervisor,frame_tf,record_launch}.py`、`pipeline/mapping/launch/mapping_record_only.launch.py` |
| 配置与测试 | `pipeline/mapping/rviz/mapping_v0.rviz`、`configs/livox/MID360s_config.json`、`tests/unit/test_{console_ui,rviz_visualization,cli_live}.py` |

---

## 2. 改动文件清单

### 2.1 提交 `d5031a8`（RViz 显示修复）

| 文件 | 改动 |
|---|---|
| `pipeline/mapping/snapshot.py` | 把 profile 的 `map/body/lidar` 帧写入原生 FAST-LIVO2 的 `frames` 段 |
| `pipeline/mapping/frame_tf.py` | **新增**：静态外参 TF（body→lidar）参数构造与 `static_transform_publisher` 节点 |
| `pipeline/mapping/live_launch.py` | 接入静态 TF 节点 |
| `pipeline/mapping/session_launch.py` | 接入静态 TF 节点（`use_sim_time=True`） |
| `pipeline/mapping/rviz/mapping_v0.rviz` | 重写：Fixed Frame 改为 `camera_init`，补全显示话题，QoS 统一 Reliable |
| `apps/console/agt_map_console/app.py` | ① 回放（bag）模式下 RViz 追加 `-p use_sim_time:=true`；② 启动时自动选中 host IP 属于本机网卡的 Livox 配置；③ 清理名单加入 `mapping_sensor_extrinsic` |
| `tests/unit/test_rviz_visualization.py` | **新增** 7 条可视化契约测试 |
| `docs/UI_CONSOLE_SPEC.md` | 补充 RViz sim time 与显示话题说明 |

### 2.2 提交 `23d0134`（旧 UI 全部问题 + 仅录制数据集模式）

| 文件 | 改动 |
|---|---|
| `apps/console/agt_map_console/app.py` | 新增 `record` 模式；屏蔽参数改用 `=` 形式；清理节点状态复位；打开输出回退；RViz 直接 exec；优化取消标记；建图/优化互斥；模式切换锁定 |
| `pipeline/mapping/cli.py` | 新增 `normalize_negative_values()`（负值掩码归一化）；新增 `--record-only` 分支与 `_run_record_only()`；`_launch`/`_require_environment` 兼容空 backend overlay |
| `pipeline/mapping/record_launch.py` | **新增**：仅录制会话 launch 组合（驱动 + rosbag2 录制 + supervisor） |
| `pipeline/mapping/launch/mapping_record_only.launch.py` | **新增**：仅录制 launch 入口 |
| `pipeline/mapping/live_supervisor.py` | 新增 `session_label` 参数（监督器文案适配录制/建图模式） |
| `scripts/mapping_launch_env.sh` | `backend_setup` 为空时跳过 source（仅录制不依赖 FAST-LIVO2 overlay） |
| `scripts/run_mapping.sh` | 用法注释补充 `--live ... --record-only` |
| `configs/livox/MID360s_config.json` | 恢复为仓库默认 IP（实机值保留在 `MID360s_lab_config.json`） |
| `tests/unit/test_console_ui.py` | 修复测试对模式索引/真实网卡的依赖；新增录制模式、掩码归一化、清理复位、打开输出回退、优化取消等测试 |
| `tests/unit/test_cli_live.py` | 新增 `--record-only`、异常参数拒绝、负值掩码测试 |
| `tests/unit/test_rviz_visualization.py` | 测试改为不依赖模式索引与本机网卡 |
| `docs/README.md`、`docs/UI_CONSOLE_SPEC.md`、`docs/UI_CONSOLE_REQUIREMENTS.md` | 同步为四种模式与 CLI 参数表 |

---

## 3. 问题与修复明细

### A. RViz 可视化链路（5 项）

#### A1. RViz 什么都不显示 —— Fixed Frame 与实际 TF 不一致
- **现象**：控制台「打开 RViz」后，点云、轨迹、TF 全部不显示，Displays 面板报 `Fixed Frame [odom] does not exist`。
- **根因**：`mapping_v0.rviz` 的 Fixed Frame 写死 `odom`，而 FAST-LIVO2 实际广播的 TF 是 `camera_init → livox_frame`。
- **修复**：Fixed Frame 改为 `camera_init`。
- **落点**：`pipeline/mapping/rviz/mapping_v0.rviz`。
- **通用检查**：RViz 配置的 `Fixed Frame` 是否是实际 TF 树的根帧？TF 树根由谁发布、帧名从哪来？

#### A2. 归一化点云无法显示 —— profile 与原生配置帧名不一致
- **现象**：`/mapping/frontend/cloud` 的 `frame_id=livox_imu`，但 TF 树里只有 `livox_frame`。
- **根因**：profile 里 `body_frame: livox_imu`，原生 FAST-LIVO2 配置里 `frames.body_frame: livox_frame`，两边不一致。
- **修复**：`prepare_backend_snapshot()` 把 profile 的 `map/body/lidar` 帧写进原生 `frames`，使 FAST-LIVO2 广播的 TF 与适配器输出点云的帧名完全一致。
- **落点**：`pipeline/mapping/snapshot.py`（`prepare_backend_snapshot`）。
- **通用检查**：是否存在两份独立的帧名配置（profile / 原生 yaml）？运行时以哪份为准？能否在快照阶段强制对齐？

#### A3. 雷达系点云无法显示 —— `lidar_link` 没有任何 TF
- **现象**：`/cloud_registered_lidar` 的 `frame_id=lidar_link`，TF 树里没有这个帧。
- **根因**：FAST-LIVO2 只广播 world→body，不广播 body→lidar；外参只作为参数使用。
- **修复**：新增 `pipeline/mapping/frame_tf.py`，用 `tf2_ros static_transform_publisher` 发布 `livox_imu → lidar_link`（平移 0.011/0.02329/-0.04412，四元数 0,0,0,1）；live 与 session（`use_sim_time=True`）两个 launch 均接入；并把节点名 `mapping_sensor_extrinsic` 加入「关闭所有 ROS 节点」清理名单。
- **落点**：`pipeline/mapping/frame_tf.py`、`live_launch.py`、`session_launch.py`、`app.py` 的 `ROS_NODE_PATTERNS`。
- **通用检查**：所有被发布的点云/里程计 `frame_id` 是否都能在 TF 树中找到（含外参静态变换）？新增节点是否都纳入清理名单？

#### A4. 实际有数据的话题没进 RViz 配置
- **现象**：`/cloud_registered`、`/path`、`/aft_mapped_to_init` 等有数据，但 RViz 里没有对应 Display。
- **修复**：重写 `mapping_v0.rviz`，补全：`/cloud_registered`、`/cloud_registered_lidar`、`/mapping/frontend/cloud`、`/mapping/frontend/path`、`/mapping/frontend/odometry`、`/path`、`/aft_mapped_to_init`、`/livox/mask_markers`、`/pgo/loop_markers`、`/mapping/backend/map_pose`；所有 Display 的 QoS 统一 `Reliable`。
- **通用检查**：RViz 配置里的话题是否覆盖了全部「实际发布且有用」的话题？QoS 订阅策略是否兼容发布端（Reliable 订阅兼容 reliable 与 best_effort 发布者，反之不成立）？

#### A5. 回放时单独开的 RViz 空白 —— 缺 sim time
- **现象**：bag 回放会话中，用控制台单独打开的 RViz 一片空白，TF 报 `extrapolation into the future`。
- **根因**：bag 会话运行在 bag 时间轴上，RViz 用墙钟时间查 TF 必然全落在「未来」。
- **修复**：控制台在 `bag` 模式打开 RViz 时自动追加 `--ros-args -p use_sim_time:=true`；另两模式（live/record）不加。
- **落点**：`app.py` 的 `_rviz_command()`。
- **通用检查**：所有「外部启动的查看工具」（RViz、rqt、plotjuggler）是否都跟随会话的模拟时钟？

### B. 功能缺失（1 项）

#### B1. 没有「录制数据集」入口
- **现象**：UI 只能「开始建图」（必然连带 FAST-LIVO2 与导出），无法只采集原始传感器数据。
- **修复**：新增第 4 个模式 `record`「录制数据集（仅采集原始 Livox，不建图）」，开始按钮文案变「开始录制数据集」，复用在线传感器设置与输出目录；不显示屏蔽/RViz/PGO 控件；「结束录制（在线）」对 live 与 record 均启用。
- **落点**：`app.py`（`_mode_group`、`_update_mode`、`_build_mapping_arguments`、`_start`）、`cli.py`（`--record-only`、`_run_record_only`）、`record_launch.py`、`mapping_record_only.launch.py`、`live_supervisor.py`（`session_label`）、`mapping_launch_env.sh`（空 backend overlay）。
- **通用检查**：UI 是否把「建图」和「采集」混为一个动作？是否有独立的采集/录制模式？录制产物能否被回放模式直接消费？

### C. 参数与命令构建 Bug（4 项）

#### C1. `--lidar-mask` 负值被 argparse 当成选项（最致命）
- **现象**：勾选雷达屏蔽后点「开始建图」/「预览」，报 `run_mapping.sh: error: argument --lidar-mask: expected one argument`。
- **根因**：控制台拼出 `--lidar-mask -51,40,-20,20,0,3`（值为空格分隔），argparse 把以 `-` 开头的值当选项。**默认方位角下界就是 `-40`，所以只要勾选屏蔽就必然失败**。
- **修复**：
  1. 控制台改用 `=` 形式：`--lidar-mask={values}`；
  2. CLI 新增 `normalize_negative_values(argv)`：把 `--lidar-mask -51,...` 归一为 `--lidar-mask=-51,...`，手工命令行同样可用。
- **落点**：`app.py` 的 `_build_mapping_arguments()`（注释写明原因）；`cli.py` 的 `normalize_negative_values()` 与 `main()`。
- **通用检查**：**所有「数值/坐标/范围可以用负数开头」的 CLI 参数，控制台是否用了 `=` 形式？** 命令行入口是否对这类值做了归一化？这是最容易复发的坑。

#### C2. optimize 模式误入 bag 参数分支
- **现象**：`_build_mapping_arguments` 用 `if mode == 'live' ... else:` 兜底，优化模式会落入 bag 分支（因按钮隐藏未暴露，但属逻辑缺陷）。
- **修复**：显式 `if mode == 'optimize': return None`。
- **落点**：`app.py` 的 `_build_mapping_arguments()`。
- **通用检查**：模式分支是否用 `else` 兜底？新增模式时是否会误入旧分支？

#### C3. 屏蔽参数泄漏进录制模式
- **现象**：`mask_check.isChecked()` 即追加 `--lidar-mask`，但「隐藏」≠「未勾选」；record 模式也会带上屏蔽/RViz/PGO 参数。
- **修复**：只在 `live/bag` 模式追加 rviz/pgo/mask；record 模式完全不传；CLI 对 `--record-only` 配 `--pgo`/`--lidar-mask` 明确报错。
- **落点**：`app.py` 的 `_build_mapping_arguments()`；`cli.py` 的 `_run_record_only()`。
- **通用检查**：UI 隐藏的控件其勾选状态是否仍会被拼进命令行？后端是否对「无意义的选项组合」做了显式拒绝？

#### C4. 预览弹窗标题写死「建图计划」
- **修复**：标题随模式变化为「录制数据集计划」/「建图计划」。
- **落点**：`app.py` 的 `_preview_plan()`。
- **通用检查**：弹窗/日志文案是否随模式变化，避免误导？

### D. 进程与状态管理 Bug（4 项）

#### D1. 「关闭所有 ROS 节点」不复位界面
- **现象**：点了之后 rviz 按钮仍显示「关闭 RViz」、进程引用未清、优化按钮状态/模式下拉/阶段标签都未复位；且对建图进程用 `SIGTERM` 会直接杀 `ros2 launch`，把子节点留成孤儿。
- **修复**：建图进程改 `os.kill(pid, SIGINT)` 优雅退出；复位 rviz/传感器/优化进程引用、rviz 按钮文案、优化启停按钮、`mode_combo`、状态与阶段标签；优化取消标记同步置位。
- **落点**：`app.py` 的 `_kill_ros_nodes()`。
- **通用检查**：清理/停止动作是否同时复位了全部 UI 状态？对「launcher 型进程」是否用 SIGINT 而非 SIGTERM？

#### D2. 「打开输出目录」留空时误报
- **现象**：输出目录留空时 CLI 会自动生成时间戳目录并打印 `Output: <dir>`，但点按钮仍提示「尚未设置输出目录」。
- **修复**：留空时回退 `_detected_output()`（从日志 + `session.json` 识别自动目录）再打开。
- **落点**：`app.py` 的 `_open_output()`。
- **通用检查**：UI 依赖的「路径」是否有可能由后端生成？UI 能否从日志/状态文件反查？

#### D3. 关闭 RViz 可能留下孤儿窗口
- **现象**：启动命令是 `exec ros2 run rviz2 rviz2 ...`，`ros2 run` 是 Python 包装器（内部 `subprocess.Popen`），`QProcess.terminate()` 只杀包装器，真正的 `rviz2` 窗口残留。
- **修复**：改为直接 `exec rviz2 -d <config>`，`terminate()` 直达 rviz2 本体。
- **落点**：`app.py` 的 `_rviz_command()`。
- **通用检查**：启动外部工具时是否经过会 fork 一层子进程的包装器（`ros2 run`、shell 脚本、`npx` 等）？信号是否能直达真正的进程？

#### D4. 停止优化不彻底且误报失败
- **现象**：`_start_optimize` 用 `bash -lc shlex.join(args)` 未加 `exec`，`terminate()` 只杀 bash、python 子进程残留；退出码非 0 时统一显示「优化失败」。
- **修复**：启动加 `exec`；新增 `_optimize_cancelled` 标记，用户主动停止后显示「已停止优化」。
- **落点**：`app.py` 的 `_start_optimize()`、`_stop_optimize()`、`_optimize_finished()`。
- **通用检查**：所有子进程启动命令是否都加了 `exec`？「用户主动取消」与「真实失败」是否区分显示？

### E. UI 交互与逻辑一致性（3 项）

#### E1. 运行中可切模式、建图与优化可交叉启动
- **现象**：会话运行中切到优化模式会隐藏「停止」按钮导致无法停止；`_start` 与 `_start_optimize` 互不检查，两者可同时运行。
- **修复**：建图/优化运行期间锁定 `mode_combo`（完成/停止/清理后解锁）；`_start` 与 `_start_optimize` 互相排他并弹警告。
- **落点**：`app.py` 的 `_start()`、`_start_optimize()`、`_finished()`、`_optimize_finished()`、`_kill_ros_nodes()`。
- **通用检查**：互斥的操作是否有前置检查？运行期间是否锁定会改变含义的控件（模式下拉）？

#### E2. 新模式适配缺失
- **现象**：`_update_mode` 只认 live/bag/optimize；`_update_status_bar` 的字典缺 record 会 KeyError；`finish_button` 仅 live 启用；开始按钮文案固定。
- **修复**：record 模式可见性/状态栏/按钮全量适配；「结束录制（在线）」对 live/record 都启用（共用 `/mapping/session/finish`）；开始按钮文案按模式动态切换。
- **落点**：`app.py` 的 `_update_mode()`、`_update_status_bar()`、`_start()`。
- **通用检查**：新增模式时是否枚举了所有「按模式分支」的地方（可见性矩阵、状态栏字典、按钮启用条件、文案）？

#### E3. 完成/停止/清理路径的状态解锁缺失
- **修复**：统一在 `_finished`、`_optimize_finished`、`_kill_ros_nodes` 恢复 `mode_combo` 等状态。
- **通用检查**：每个「启动」路径是否有对应的「结束」路径把状态复位？异常退出路径是否也会走到？

### F. 测试与配置契约问题（2 项）

#### F1. 测试依赖真实网卡与模式索引，导致挂起/失败
- **现象**：① `_host_ip_owned` 依赖本机 192.168.1.50 在线，网卡离线时触发模态 `QMessageBox.warning`，offscreen 测试永久阻塞；② 新增第 4 个模式后，旧测试按 `setCurrentIndex(1/2)` 选模式错位，`test_bag_arguments` 落到 record 模式并弹窗卡住。
- **修复**：测试改用 `findData('bag'/'optimize')` 选模式；网卡相关用例改确定性 monkeypatch；测试固定 `QT_QPA_PLATFORM=offscreen`。
- **落点**：`tests/unit/test_console_ui.py`、`test_rviz_visualization.py`。
- **通用检查**：UI 测试是否依赖真实硬件/网络？是否按索引而非语义选控件？模态弹窗是否会让自动化测试挂死？

#### F2. 仓库默认 Livox 配置被本地改成实机 IP
- **现象**：`configs/livox/MID360s_config.json` 的 host/lidar IP 被改为 192.168.1.50/179，与仓库「默认 IP」契约测试冲突。
- **修复**：恢复官方默认 IP；实机值保留在 `MID360s_lab_config.json`；控制台启动时按本机网卡自动选中它。
- **落点**：`configs/livox/MID360s_config.json`、`app.py` 的 `_default_livox_config()`。
- **通用检查**：仓库内「默认/样例配置」是否混入了现场值？是否有契约测试守着？

---

## 4. 给另一个项目的检查清单（可直接勾选）

按优先级从高到低。每项都可以在代码里直接搜对应模式。

### P0 —— 会导致功能必然失败或完全不可用

> 标注 ✅ 的是本轮（`<!-- followup -->` 追加修改）已在本仓库补齐并测试覆盖的项。

- [x] **负值参数** ✅：所有 CLI 参数中「值可能以 `-` 开头」的（坐标、范围、角度、相对路径），UI 拼接是否用 `=` 形式？命令行入口是否有归一化？
  - 搜索点：`args.extend([`--xxx`` 后跟数值/坐标的处理；`argparse` 的 `add_argument`
  - 本轮改进：`normalize_negative_values()` 已从「硬编码 `--lidar-mask`」升级为**通用**——任何 `--option -负值/负值范围` 都归一为 `--option=value`（`_is_negative_value` 用正则 `-[0-9][0-9.,:\-eE+]*` 识别，不误伤 `-h`/`-n` 短选项）。
- [x] **Fixed Frame 与 TF 帧名** ✅：RViz/可视化配置的 Fixed Frame 是否为实际 TF 根帧？所有被发布点云的 `frame_id` 是否都能在 TF 树中找到？
  - 搜索点：`.rviz` 的 `Fixed Frame`；`frames:` 配置项；TF 广播代码
- [x] **静态外参变换** ✅：body→lidar 的外参是否只作为参数用而没发布 TF？点云的 `frame_id` 是否依赖这一变换？
- [x] **sim time** ✅：所有跟随 bag/回放时间轴启动的查看工具（RViz、rqt、plotjuggler）是否设置 `use_sim_time`？
- [x] **网络配置可达性** ✅：网络类配置（host IP、对端 IP、端口）是否在启动前校验「本机是否拥有该地址」，避免开箱即 `bind failed`？默认配置是否与现场配置分离？
  - 本轮补齐：此前**只有「打开传感器」按钮**校验了 host IP 归属；建图/录制启动路径（`--live` / `--record-only`）没有。现新增 `live_source.host_ip_owned()` + `require_host_ip_owned()`，并在 CLI 非 dry-run 启动前调用（dry-run 不依赖本机网卡，保持纯静态检查）。
- [x] **非空输出目录** ✅：后端会拒绝的前置条件（输出目录已存在且非空等），UI 是否提前拦截并给出可操作提示？
  - 本轮补齐：`_output_dir_problem()` 与 `preflight.check_output()` 的全部拒绝规则对齐——新增「路径含引号/反斜杠/换行」「输出落在只读输入 bag 内」「父路径不是目录」三类预检（此前只有「非空/非目录」）。

### P1 —— 状态/交互缺陷，用户可感知

- [ ] **清理/停止动作**：是否复位了全部 UI 状态（按钮文案、控件启用、模式下拉、状态标签、进程引用）？launcher 型进程是否用 SIGINT？
- [ ] **进程包装器**：启动外部工具是否经过 `ros2 run` / shell 脚本 / npx 等会 fork 子进程的包装器？信号能否直达本体？是否都加了 `exec`？
- [ ] **互斥操作**：建图与优化等互斥动作是否有前置检查？运行期间是否锁定模式下拉？独立开关（如传感器开关）与主流程是否互斥并有分级兜底？
- [ ] **取消 vs 失败**：用户主动停止是否被显示为「失败」？是否有取消标记？
- [ ] **隐藏控件的状态**：被隐藏的控件其勾选值是否仍会被拼进命令行？
- [ ] **自动生成路径**：后端自动生成的路径（时间戳目录等），UI 能否从日志/状态文件反查？
- [ ] **模式分支完整性**：新增模式时，可见性矩阵、状态栏字典、按钮启用条件、文案、参数构建是否都枚举了？
- [ ] **模式分支兜底**：是否用 `else` 兜底导致新模式误入旧分支？
- [ ] **shell 选项污染**：被 source 的脚本是否恢复调用方 shell 选项（如 `set -u`），避免后续 command 链在未绑定变量上报错？
- [ ] **错误提示可执行**：失败提示是否给出「字段级改法 + 候选值」而非只描述症状？网络类故障是否有自诊断入口？

### P2 —— 稳定性与测试

- [ ] **UI 测试**：是否依赖真实硬件/网卡/IP？是否按索引选控件？模态弹窗是否会导致 offscreen 测试挂起？
- [ ] **默认配置**：仓库内默认/样例配置是否混入现场值？是否有契约测试守着？不支持的配置段是否给出明确原因而非笼统报错？
- [ ] **清理名单**：所有新启动的节点是否都加入了「关闭所有 ROS 节点」的进程模式列表？

### P3 —— 产品体验

- [ ] **功能入口**：UI 是否把「建图」和「采集/录制」混为一个动作？是否需要独立的采集模式？
- [ ] **文案一致性**：弹窗标题、日志文案是否随模式变化？
- [ ] **默认预选**：配置类输入框是否按「本机可用」自动预选（如 host IP 属于本机网卡的配置），避免用户一上来就 bind failed？
- [ ] **已知退出码**：驱动/子进程的非正常退出码（如 11/-11）是否在日志加友好说明，避免用户误判故障？

---

## 5. 验证方法与结果

- **自动化测试**：`QT_QPA_PLATFORM=offscreen python3 -m pytest tests/unit tests/contract -p no:anyio -p no:cacheprovider` → **107 passed**（P0 继续修改前为 101，新增 6 项 P0 护栏测试）。
- **端到端 dry-run**：
  - `run_mapping.sh ... --lidar-mask -51,40,-20,20,0,3 --dry-run` → `lidar_mask:=-51,40,-20,20,0,3`（旧报错场景已修复）
  - `run_mapping.sh --live <out> --record-only --livox-config ... --dry-run` → `record_only: True`、`mapping_record_only.launch.py`
  - `ros2 launch agt_map_mapping mapping_record_only.launch.py --show-args` 正常加载
- **真机会话验证（RViz 链路）**：live 会话运行中实测
  - `tf2_echo camera_init livox_imu` 可达（动态）
  - `tf2_echo livox_imu lidar_link` 可达（静态外参）
  - 话题帧：`/mapping/frontend/cloud → livox_imu`、`/cloud_registered_lidar → lidar_link`、`/cloud_registered → camera_init`、`/path → camera_init`、`/mapping/frontend/odometry → camera_init`
- **数据验证**：`~/aicode/fastlivo2/mid360_mapping_20260603_195044`（1.7 GB，196 s，47k 消息，`lio_odom` 直通模式）全链路通过：181 关键帧、3.6M 点、两级校验和通过、优化 PGO 误差 25.52 → 4.32（降 83%）。

---

## 7. 早期功能建设与缺陷修补（`1fe5e6a` ~ `24b014f`）

这些提交发生在两轮集中修复之前，既有新增能力，也有暴露出的早期问题。同样值得另一个项目对照。

### 7.1 项目内固化 Livox 默认配置（`1fe5e6a`）
- 在 `configs/livox/` 内置三种机型的官方默认模板：`MID360_config.json`（`MID360` 段，`host_net_info` 为对象）、`AVIA_config.json`（`Avia2` 段）、`MID360s_config.json`（`Mid360s` 段），IP 均为官方 `192.168.1.5 / 192.168.1.12`。
- `live_source.preflight` 遇到 `Avia2` 段时给出**显式驱动限制提示**（内置 SDK2 解析器只支持 HAP/MID360/Mid360s），而不是泛化的 `neither` 报错。
- 通用检查：不支持的配置是否给出「明确原因 + 下一步」而不是笼统报错？默认配置是否与现场配置分离？

### 7.2 「打开/关闭传感器」独立开关（`9ec4186`）
- 新增快捷操作按钮：用当前 Livox 配置在 domain 89 单独起停 `livox_ros_driver2_node`，用于不开建图时检查数据流；状态栏显示 `传感器开/关`。
- **互斥**：建图会话运行中禁用传感器按钮；独立传感器运行中启动建图会先自动关闭它（`SIGINT → SIGTERM → SIGKILL` 分级兜底）；「关闭所有 ROS 节点」同步终止。
- **直接 exec 驱动**（不经 `ros2 run`），QProcess pid 即节点进程，信号可直达；`publish_freq` 以 float 传参。
- 修复 `external/fastlivo2/setup.bash` 把 `set -u` 留给调用方导致后续 `source install/setup.bash` 在 `$COLCON_TRACE` 报未绑定变量的问题；控制台命令链加防御性 `set +u`。
- 通用检查：多入口（独立开关 vs 会话）是否有互斥与分级兜底？source 链是否会污染调用方 shell 选项？

### 7.3 打开传感器前校验 host IP 归属（`d80f8b4`）
- 真机现象：选官方默认模板（host `192.168.1.5` 不属于本机网卡）→ 驱动 `bind failed / Init lds lidar fail`。
- 修复：`_sensor_command` 解析配置 host IP（兼容对象段/列表段），用 UDP 绑定探测验证是否属于本机网卡；不属于则明确提示并拒绝启动。
- 新增实机配置 `MID360s_lab_config.json`（host `192.168.1.50` / lidar `192.168.1.179`），与默认模板分离。
- 通用检查：网络类配置是否在启动前做「本机是否拥有该地址」的探测？默认值是否会导致开箱即 bind failed？

### 7.4 「检测传感器 IP」按钮与探测模块（`e13aa05`）
- 新增 `pipeline/mapping/livox_probe.py`（无 ROS 依赖）：解析配置 → 校验 host IP 归属 → 定位持有该 IP 的网卡（`ip -o -4 addr show`）→ ping 触发 ARP → 查邻居表确认雷达在线（MAC/状态），未发现时列出该网卡上的其他设备作线索。
- 控制台按钮把结果写入日志并弹窗（通过 → information，有问题 → warning）。
- 通用检查：网络故障是否有「自诊断」入口，而不是只报错误码？

### 7.5 IP 检测失败时给出「如何修改配置文件」指引（`39faeaa`）
- `build_edit_guide` / `parse_local_addresses`：host IP 不属于本机时按雷达网段挑本机候选地址，给出**字段级改法**（对象段列全 4 个字段 / 列表段 `Mid360s.host_net_info[0].host_ip`）与从旧值到新值的具体建议；雷达未发现时指向邻居表中的设备，给出 `lidar_configs[0].ip` 改法（含 MAC）；邻居表为空时提示查供电/网线。
- 通用检查：错误提示是否给出「可直接执行的修复步骤」而非仅描述症状？

### 7.6 启动前拦截非空输出目录（`24b014f`）
- 新增 `_output_dir_problem`：输出目录已存在且非空（或不是目录）时，在「开始建图」与 dry-run 预览前即弹窗拦截（此前要等 CLI preflight 才报 `Output is not empty`）。
- 通用检查：凡后端会拒绝的前置条件，UI 是否提前拦截并给出可操作提示？

---

## 8. 修改前后对照速查（最容易被另一个项目复用的点）

| 反模式（改前） | 正确模式（改后） |
|---|---|
| `args.extend(['--lidar-mask', '-51,40,...'])` | `args.append(f'--lidar-mask={values}')` + CLI `normalize_negative_values()` |
| `if mode == 'live' ... else:` 兜底 | 每个模式显式分支，未知返回 `None` |
| `exec ros2 run rviz2 rviz2`（包装器） | `exec rviz2`（直连本体） |
| `bash -lc 'cmd'`（未 exec） | `bash -lc 'exec cmd'` |
| `process.terminate()` 清理建图 | `os.kill(pid, SIGINT)` 优雅退出 |
| 关闭所有节点只改状态标签 | 进程引用 + 按钮文案 + 控件启用 + 模式下拉 + 状态/阶段标签全复位 |
| 隐藏控件后仍读其 `isChecked()` | 按模式决定是否参与参数构建 |
| RViz `Fixed Frame: odom`（帧不存在） | `Fixed Frame: camera_init`（实际 TF 根帧） |
| RViz 不设 `use_sim_time` | 回放模式自动追加 `-p use_sim_time:=true` |
| 点云 `frame_id=lidar_link` 但无 TF | 发布静态外参 TF `body → lidar` |
| 测试 `setCurrentIndex(1)` | `findData('bag')` 按语义选控件 |
| 测试依赖真实网卡 IP | monkeypatch 确定性判定 |
| 默认配置写现场 IP | 默认官方 IP + 实机配置独立文件 + 自动预选 |

---

## 9. 未改动 / 已知取舍

- **`_finished` 不重置阶段行文案**（保留上次会话状态）：属展示取舍，不是缺陷。
- **`/mavros/vision_pose/pose` 等外部话题**：不在控制台职责范围。
- **真机录制实跑**：本机雷达网卡当时不在线（192.168.1.50 未绑定接口），`--record-only` 仅通过 `--dry-run`、launch 加载、单测验证；网卡就绪后控制台会自动选中 `MID360s_lab_config.json`。
- **`--record-only` 拒绝 `--pgo`/`--lidar-mask`**：录制不建图，屏蔽只作用于建图输入，后端显式报错而非静默忽略。
