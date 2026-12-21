# UI 完整检测清单（P0–P3）与解决办法建议

> 用途：跨项目自检。把本清单交给另一个项目，按其 P0 → P1 → P2 → P3 顺序逐项核对。
> 每条都给出：**检查什么 → 怎么检测 → 典型症状 → 建议解决办法 → 本仓库参考实现**。
> 配套背景与修复明细见 [`UI_FIX_REPORT.md`](UI_FIX_REPORT.md)。
> 本仓库基线：`335c3fe`（P0 六项全部闭合，全量 107 项测试通过）。

---

## 0. 使用说明

- **优先级**：P0 = 会导致功能必然失败或完全不可用；P1 = 状态/交互缺陷，用户可感知；P2 = 稳定性与测试；P3 = 产品体验。
- **勾选方式**：把 `[ ]` 改成 `[x]`，并记录「已确认 / 已存在 / 已修复」。
- **检测方式**：每条都给出 `rg`/`grep` 搜索点与关键词；建议先全仓搜索，再逐个对照。
- **本仓库状态**：✅ = 本仓库已修复并有测试覆盖；🔶 = 本仓库已有对应设计但需按项目情况适配；⬜ = 通用建议项。

---

## 1. P0 —— 会导致功能必然失败或完全不可用

### P0-1 负值参数被 argparse 当成选项
- **检查**：所有 CLI 参数中「值可能以 `-` 开头」的（坐标、范围、角度、相对路径、负数值/负值范围），UI 拼接是否用 `=` 形式？命令行入口是否有归一化？
- **怎么检测**：
  ```bash
  rg -n "add_argument\(" <cli>.py | rg -- "--"
  rg -n "args\.extend\(\[" <ui>.py   # 看是否有 '--opt', '-1,...'
  rg -n "normalize_negative" <repo>
  ```
- **典型症状**：`error: argument --lidar-mask: expected one argument`；只要勾选屏蔽（默认方位下界 `-40`）就必然失败。
- **建议解决办法**：
  1. UI 拼接一律用 `--option=value`（`f'--lidar-mask={values}'`）；
  2. 命令行入口增加归一化：`normalize_negative_values(argv)`，把 `--opt -51,40,...` 改写成 `--opt=-51,40,...`；
  3. 用正则识别负数值（`-` 后跟数字/逗号/点/冒号/指数），**不要**误伤 `-h`/`-n` 短选项；
  4. 加单测：断言 `parser().parse_args(normalize_negative_values(['--lidar-mask', '-51,...']))` 解析正确。
- **本仓库状态**：✅ `pipeline/mapping/cli.py:107 normalize_negative_values` + `:133 _is_negative_value`（通用，不限 `--lidar-mask`）；UI 侧 `apps/console/agt_map_console/app.py` `_build_mapping_arguments` 用 `--lidar-mask=`。

### P0-2 Fixed Frame 与 TF 帧名不一致（RViz 什么都看不到）
- **检查**：RViz/可视化配置的 `Fixed Frame` 是否为**实际 TF 树的根帧**？所有被发布点云的 `frame_id` 是否都能在 TF 树中找到？
- **怎么检测**：
  ```bash
  rg -n "Fixed Frame" <repo>/**/*.rviz
  rg -n "world_frame|body_frame|lidar_frame" <repo>
  # 运行时：
  ros2 run tf2_ros tf2_echo <root> <frame>   # 逐个确认可达
  ```
- **典型症状**：Displays 面板报 `Fixed Frame [odom] does not exist`；点云/轨迹全不显示。
- **建议解决办法**：
  1. 先确认实际 TF 根帧（谁在广播 world→body，帧名叫什么）；
  2. `.rviz` 的 `Fixed Frame` 改成实际根帧；
  3. 若 profile 与原生配置的帧名不一致（如 `livox_imu` vs `livox_frame`），在快照阶段**强制对齐**，不要两头各写一份；
  4. 把「所有发布点云的 `frame_id` ⊆ TF 帧集合」做成契约测试。
- **本仓库状态**：✅ `pipeline/mapping/rviz/mapping_v0.rviz`（`Fixed Frame: camera_init`）；`pipeline/mapping/snapshot.py` 把 profile 的 map/body/lidar 帧写入原生 `frames`。

### P0-3 静态外参变换缺失（body→lidar 没有 TF）
- **检查**：body→lidar 的外参是否只作为参数用而**没发布 TF**？依赖该帧的点云（如 `/cloud_registered_lidar`，`frame_id=lidar_link`）是否因此无法显示？
- **怎么检测**：
  ```bash
  rg -n "static_transform_publisher" <repo>
  rg -n "T_body_lidar|extrinsic" <repo>
  ros2 run tf2_tools view_frames        # 看 TF 树里有没有 body→lidar
  ```
- **典型症状**：`/cloud_registered_lidar` 有数据但 RViz 不显示，报 `frame [lidar_link] does not exist`。
- **建议解决办法**：
  1. 新增静态 TF 节点发布 `body → lidar`（`tf2_ros static_transform_publisher`），平移+四元数取 profile 的 `T_body_lidar_*`；
  2. live 用墙钟、回放用 `use_sim_time=True`，两个 launch 都要接入；
  3. 节点名加入「关闭所有 ROS 节点」的清理名单（如 `mapping_sensor_extrinsic`）。
- **本仓库状态**：✅ `pipeline/mapping/frame_tf.py`（`sensor_extrinsic_tf_arguments` / `sensor_extrinsic_tf_node`）；`live_launch.py`/`session_launch.py` 均接入；`app.py` `ROS_NODE_PATTERNS` 含 `mapping_sensor_extrinsic`。

### P0-4 回放会话缺 sim time（RViz 空白 / TF 落在「未来」）
- **检查**：所有跟随 bag/回放时间轴启动的查看工具（会话自带 RViz、控制台单独开的 RViz、rqt、plotjuggler）是否设置 `use_sim_time`？
- **怎么检测**：
  ```bash
  rg -n "use_sim_time" <repo>
  rg -n "start_rviz|rviz2" <launch> <ui>
  ```
- **典型症状**：`extrapolation into the future`；回放时 RViz 一片空白，但 live 正常。
- **建议解决办法**：
  1. 会话自带 RViz 节点加 `parameters=[{'use_sim_time': True}]`；
  2. 控制台单独打开 RViz 时，仅对 `bag` 模式追加 `--ros-args -p use_sim_time:=true`（live/record 不加）；
  3. 其他查看工具（rqt/plotjuggler）同理。
- **本仓库状态**：✅ `session_launch.py` 的 RViz 带 `use_sim_time=True`；`app.py:1069 _rviz_command` 仅 `bag` 模式追加。

### P0-5 网络配置不可达（host IP 不属于本机 → bind failed）
- **检查**：网络类配置（host IP、对端 IP、端口、网卡名）是否在启动前校验「本机是否拥有该地址」，避免开箱即 `bind failed`？默认配置是否与现场配置分离？
- **怎么检测**：
  ```bash
  rg -n "host_ip|cmd_data_ip|host_net_info" <repo>
  rg -n "host_ip_owned|bind\(" <repo>
  # 运行前：ip -br addr
  ```
- **典型症状**：选官方默认模板（host `192.168.1.5` 不属于本机网卡）→ `bind failed / Init lds lidar fail`。
- **建议解决办法**：
  1. 实现 `host_ip_owned(ip)`：UDP `socket.bind((ip, 0))` 探测（无需发包/root）；
  2. 启动前调用 `require_host_ip_owned(host_ip)`：不属于本机则给出**可操作错误**（指出 host IP、提示 `sudo ip addr add …`、指向现场实机配置）；
  3. **两条启动路径都要校验**：独立「打开传感器」按钮 + 建图/录制启动（`--live`/`--record-only`）；
  4. dry-run 保持纯静态检查（不依赖本机网卡）；
  5. 默认模板（官方 IP）与实机配置（现场 IP）分文件存放，UI 按本机网卡自动预选。
- **本仓库状态**：✅ `pipeline/mapping/live_source.py:117 host_ip_owned` / `:134 require_host_ip_owned`，CLI 非 dry-run 启动前调用；`app.py:951 _sensor_command` 按钮路径；`configs/livox/MID360s_lab_config.json` 与默认模板分离。

### P0-6 非空/非法输出目录（后端拒绝的后置报错）
- **检查**：后端会拒绝的前置条件（输出目录已存在且非空、不是目录、路径含引号/反斜杠/换行、输出落在只读输入内、父路径不是目录），UI 是否**提前拦截**并给出可操作提示？
- **怎么检测**：
  ```bash
  rg -n "Output is not empty|check_output|_output_dir_problem" <repo>
  ```
- **典型症状**：要等 CLI preflight 才报 `Output is not empty`；或输出落在只读 bag 内才被后端拒绝。
- **建议解决办法**：
  1. UI 侧实现与后端 preflight **同规则**的预检 `_output_dir_problem()`；逐条对齐：非空/非目录、含引号/反斜杠/换行、落在输入内、父路径非目录；
  2. 「输出不得落在输入内」需要拿到当前模式的只读输入路径（如 `_input_path()`）；
  3. 提示语要**可操作**：留空自动生成时间戳目录，或换新目录；
  4. 预览（dry-run）与开始两处都要拦截。
- **本仓库状态**：✅ `app.py:735 _output_dir_problem` + `:768 _input_path`，已与 `preflight.check_output` 全规则对齐。

---

## 2. P1 —— 状态/交互缺陷，用户可感知

### P1-1 清理/停止动作不复位 UI 状态
- **检查**：「关闭所有 ROS 节点」是否复位了全部 UI 状态（按钮文案、控件启用、模式下拉、状态/阶段标签、进程引用）？对 launcher 型进程是否用 SIGINT？
- **怎么检测**：`rg -n "def _kill_ros_nodes|terminate\(\)" <ui>`；对照 `_start` 里改过的状态逐项核对。
- **典型症状**：点了清理，rviz 按钮仍显示「关闭 RViz」、模式下拉仍禁用、优化按钮状态错乱、阶段行还显示上一状态。
- **建议解决办法**：清理函数里**同时**复位：进程引用置 `None`、按钮文案复位、控件启用复位、`mode_combo.setEnabled(True)`、状态/阶段标签复位；对建图进程用 `os.kill(pid, SIGINT)`（SIGTERM 会杀 `ros2 launch` 留孤儿）。
- **本仓库状态**：✅ `app.py:1121 _kill_ros_nodes`；新增测试 `test_kill_ros_nodes_resets_ui_state`。

### P1-2 进程包装器导致关闭留孤儿
- **检查**：启动外部工具是否经过会 fork 一层子进程的包装器（`ros2 run`、shell 脚本、`npx` 等）？信号能否直达本体？是否都加了 `exec`？
- **怎么检测**：`rg -n "ros2 run|bash', \['-lc'|npx" <ui>`；看 `QProcess.start` 的 argv 里有没有 `exec`。
- **典型症状**：关闭 RViz 后窗口还在；停止优化后 python 子进程残留；`terminate()` 只杀掉包装器。
- **建议解决办法**：能直连就直连（`exec rviz2` 而非 `exec ros2 run rviz2 rviz2`）；所有 `bash -lc` 启动一律加 `exec`；对 SDK 级驱动用 `SIGINT → SIGTERM → SIGKILL` 分级兜底。
- **本仓库状态**：✅ `app.py:1069 _rviz_command` 直接 `exec rviz2`；`_start_optimize` 用 `exec`；`_sensor_force_stop` 分级兜底。

### P1-3 互斥操作无前置检查、运行中可切模式
- **检查**：建图与优化等互斥动作是否有前置检查？运行期间是否锁定模式下拉？独立开关（如传感器开关）与主流程是否互斥并有分级兜底？
- **怎么检测**：`rg -n "def _start\(|def _start_optimize|mode_combo.setEnabled" <ui>`。
- **典型症状**：会话运行中切到优化模式会隐藏「停止」按钮无法停止；建图与优化可同时启动。
- **建议解决办法**：`_start` 检查 `optimize_process`、`_start_optimize` 检查 `process`，互相排他并弹警告；运行期间 `mode_combo.setEnabled(False)`，完成/停止/清理后 `setEnabled(True)`；传感器按钮在会话运行中禁用。
- **本仓库状态**：✅ `app.py:840 _start`、`:1169 _start_optimize`、`_finished`/`_optimize_finished` 解锁。

### P1-4 用户主动取消被显示为「失败」
- **检查**：用户主动停止是否被显示为「失败」？是否有取消标记？
- **怎么检测**：`rg -n "_cancelled|cancel" <ui>`；看 `_optimize_finished` 的退出码分支。
- **典型症状**：点「停止优化」后状态显示「优化失败」。
- **建议解决办法**：加 `_cancelled` 标记，`_stop` 时置位；`_finished` 里先判断 `_cancelled` 再判断退出码；重置标记。
- **本仓库状态**：✅ `app.py` `_optimize_cancelled` 标记；`test_stop_optimize_reports_stopped_not_failed`。

### P1-5 隐藏控件的勾选状态泄漏进命令行
- **检查**：被隐藏的控件其勾选值是否仍会被拼进命令行（「隐藏」≠「未勾选」）？
- **怎么检测**：`rg -n "isChecked\(\)|isVisible" <ui>`；检查参数构建里是否按模式门控。
- **典型症状**：录制/优化模式下仍带上 `--lidar-mask` / `--rviz` / `--pgo`。
- **建议解决办法**：参数构建按模式显式门控（`if mode != 'record':`）；后端对「无意义的选项组合」显式报错（如 `--record-only` 拒绝 `--pgo`/`--lidar-mask`）。
- **本仓库状态**：✅ `app.py` `_build_mapping_arguments`；`cli.py` `_run_record_only` 拒绝组合。

### P1-6 自动生成路径无法反查
- **检查**：后端自动生成的路径（时间戳目录等），UI 能否从日志/状态文件反查？
- **怎么检测**：`rg -n "_detected_output|Output:" <ui>`。
- **典型症状**：输出留空后建图完成，点「打开输出目录」仍提示「尚未设置输出目录」。
- **建议解决办法**：`_open_output` 在输入框为空时回退到 `_detected_output()`（从日志 `Output: …` 或 `session.json` 解析）。
- **本仓库状态**：✅ `app.py` `_open_output` + `_detected_output`；`test_open_output_falls_back_to_detected_timestamp_dir`。

### P1-7 新增模式的分支适配不完整
- **检查**：新增模式时，可见性矩阵、状态栏字典、按钮启用条件、文案、参数构建是否都枚举了？
- **怎么检测**：`rg -n "_update_mode|_update_status_bar|mode ==|in \('live'" <ui>`。
- **典型症状**：`_update_status_bar` 的模式字典缺新 key → `KeyError`；`finish_button` 只对 live 启用。
- **建议解决办法**：所有按模式分支的地方统一枚举；状态栏字典保证覆盖全部模式取值；按钮启用条件按模式集合判断。
- **本仓库状态**：✅ `app.py` `_update_mode`/`_update_status_bar`/`_start` 覆盖四种模式。

### P1-8 模式分支用 `else` 兜底
- **检查**：模式分支是否用 `else` 兜底导致新模式/未知模式误入旧分支？
- **怎么检测**：`rg -n "if mode ==|else:" <ui>`。
- **建议解决办法**：每个模式显式分支，未知模式返回 `None`（或直接报错）。
- **本仓库状态**：✅ `_build_mapping_arguments` 显式 `if mode == 'optimize': return None`。

### P1-9 shell 选项污染调用方
- **检查**：被 `source` 的脚本是否恢复调用方 shell 选项（如 `set -u`），避免后续 command 链在未绑定变量上报错？
- **怎么检测**：`rg -n "set -u|set \+u|source " <scripts>`。
- **典型症状**：`$COLCON_TRACE: unbound variable`。
- **建议解决办法**：每次 `source` 前显式 `set +u`；被 source 的脚本在结束时恢复调用方原有选项；命令链加防御性 `set +u`。
- **本仓库状态**：✅ `scripts/mapping_launch_env.sh`、控制台命令链均有 `set +u`。

### P1-10 错误提示不可执行
- **检查**：失败提示是否给出「字段级改法 + 候选值」而非只描述症状？网络类故障是否有自诊断入口？
- **怎么检测**：`rg -n "QMessageBox|raise PreflightError" <repo>`，看提示文本。
- **建议解决办法**：错误信息给出「打开哪个文件 → 改哪个字段 → 从旧值改成什么 → 重新检测」；提供「检测传感器 IP」这类自诊断按钮。
- **本仓库状态**：✅ `pipeline/mapping/livox_probe.py`（配置解析/网卡定位/ARP 邻居）+ 控制台「检测传感器 IP」按钮。

---

## 3. P2 —— 稳定性与测试

### P2-1 UI 测试依赖真实硬件/网络、按索引选控件
- **检查**：UI 测试是否依赖真实硬件/网卡/IP？是否按索引选控件？模态弹窗是否会导致 offscreen 测试挂起？
- **怎么检测**：`rg -n "setCurrentIndex\(|192\.168\.|host_ip_owned" tests/`。
- **典型症状**：网卡离线时模态 `QMessageBox.warning` 让 offscreen 测试永久阻塞；新增模式后按索引选错控件。
- **建议解决办法**：用 `findData('bag')` 按语义选控件；对硬件相关判定用 monkeypatch 确定性化；测试固定 `QT_QPA_PLATFORM=offscreen`。
- **本仓库状态**：✅ 全部测试已改用 `findData` + 确定性 mock。

### P2-2 默认配置混入现场值
- **检查**：仓库内默认/样例配置是否混入现场值？是否有契约测试守着？不支持的配置段是否给出明确原因而非笼统报错？
- **怎么检测**：`rg -n "192\.168\." configs/ tests/`；对比默认模板 IP。
- **建议解决办法**：默认模板用官方 IP；实机值单独文件（如 `MID360s_lab_config.json`）；契约测试断言默认 IP；不支持的配置段（如 `Avia2`）给出明确驱动限制提示。
- **本仓库状态**：✅ `configs/livox/MID360_config.json` 等为官方默认 IP；`test_repo_default_livox_configs_are_preflighted`。

### P2-3 新节点未纳入清理名单
- **检查**：所有新启动的节点是否都加入了「关闭所有 ROS 节点」的进程模式列表？
- **怎么检测**：`rg -n "ROS_NODE_PATTERNS" <ui>`；对照 launch 里的 `Node(...)`。
- **建议解决办法**：每新增一个节点，同步把节点名/可执行名加进清理列表。
- **本仓库状态**：✅ `app.py` `ROS_NODE_PATTERNS` 含 `mapping_sensor_extrinsic` 等。

---

## 4. P3 —— 产品体验

### P3-1 建图与采集混为一个动作
- **检查**：UI 是否把「建图」和「采集/录制」混为一个动作？是否需要独立的采集模式？
- **建议解决办法**：增加独立的「录制数据集（仅采集）」模式，录出的 bag 可在「数据集建图」模式回放。
- **本仓库状态**：✅ `record` 模式 + `--record-only` + `mapping_record_only.launch.py` + `record_launch.py`。

### P3-2 文案不随模式变化
- **检查**：弹窗标题、日志文案是否随模式变化？
- **建议解决办法**：预览标题/按钮文案按模式切换（「录制数据集计划」/「建图计划」）。
- **本仓库状态**：✅ `_preview_plan`、`_update_mode` 文案随模式切换。

### P3-3 默认输入不预选「本机可用」
- **检查**：配置类输入框是否按「本机可用」自动预选（如 host IP 属于本机网卡的配置），避免用户一上来就 bind failed？
- **建议解决办法**：`_default_livox_config()` 遍历候选配置，选第一个 `host_ip_owned` 为真的。
- **本仓库状态**：✅ `app.py:1053 _default_livox_config`。

### P3-4 已知退出码无友好说明
- **检查**：驱动/子进程的非正常退出码（如 11/-11）是否在日志加友好说明，避免用户误判故障？
- **建议解决办法**：`_sensor_finished` 对 `code in (11, -11)` 追加「驱动关闭时的已知退出崩溃，不影响录制/建图流程」。
- **本仓库状态**：✅ `app.py` `_sensor_finished`。

---

## 5. 一键自查命令（复制到另一个项目执行）

```bash
# ---- P0 ----
rg -n "add_argument\(" <cli>.py                       # 看 --xxx 后是否跟负值参数
rg -n "args\.extend\(\[" <ui>.py                       # 看是否 '--opt', '-1,...'
rg -n "Fixed Frame" **/*.rviz                          # Fixed Frame 是否 TF 根帧
rg -n "static_transform_publisher|T_body_lidar" <repo> # 外参 TF 是否发布
rg -n "use_sim_time" <repo>                            # sim time 是否设置
rg -n "host_ip_owned|require_host_ip_owned" <repo>     # host IP 归属是否校验
rg -n "Output is not empty|_output_dir_problem" <repo> # 输出目录预检
# ---- P1 ----
rg -n "def _kill_ros_nodes|mode_combo.setEnabled" <ui>
rg -n "ros2 run|bash', \['-lc'" <ui>                   # 是否有包装器/未加 exec
rg -n "_cancelled|cancel" <ui>                         # 取消 vs 失败
# ---- P2 ----
rg -n "setCurrentIndex\(|192\.168\." tests/            # 测试依赖索引/真实网卡
# ---- P3 ----
rg -n "record|--record-only" <repo>                    # 是否有独立录制模式
```

---

## 6. 修复建议速查（反模式 → 正确模式）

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
| 只校验「打开传感器」的 host IP | 建图/录制启动路径同样 `require_host_ip_owned` |
| UI 输出预检只查非空 | 与 `preflight.check_output` 全规则对齐（引号/落在输入内/父路径非目录） |
| 测试 `setCurrentIndex(1)` | `findData('bag')` 按语义选控件 |
| 测试依赖真实网卡 IP | monkeypatch 确定性判定 |
| 默认配置写现场 IP | 默认官方 IP + 实机配置独立文件 + 自动预选 |

---

## 7. 本仓库 P0–P3 现状汇总

| 级别 | 条目数 | 本仓库状态 |
|---|---|---|
| P0 | 6 | ✅ 6/6 已修复并测试覆盖 |
| P1 | 10 | ✅ 10/10 已修复并测试覆盖 |
| P2 | 3 | ✅ 3/3 已修复/守住 |
| P3 | 4 | ✅ 4/4 已实现 |

> 全量测试：`QT_QPA_PLATFORM=offscreen python3 -m pytest tests/unit tests/contract -p no:anyio -p no:cacheprovider` → **107 passed**。
