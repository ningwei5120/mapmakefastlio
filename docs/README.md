# AGT Map — 用户手册（建图 / 优化 / UI 三入口）

> 本项目是 AGT LIO–PGO Mapping 的独立重构部署：rosbag(MID360) → verified source
> `map_package`（建图），`map_package` → export → 回环补检 → PGO → 点面 BA →
> 稠密重建 → 定量评估并归档证据包（离线优化）。算法本体（FAST-LIVO2、HBA、
> 稠密重建、评估）全部外部化，本项目只做编排与契约校验。

## 1. 环境与初始构建

- Ubuntu 22.04 + ROS 2 Humble（`/opt/ros/humble/setup.bash`），python3 + numpy + PyYAML，colcon。
- 外部工具链：
  - FAST-LIVO2 overlay：`external/fastlivo2/`（setup.bash 依次 source
    `~/aicode/mapping/install` 与 `~/aicode/mapmake/install`，只读引用；
    可用 `AGT_FASTLIVO2_OVERLAY` / `AGT_ADAPTER_OVERLAY` 覆盖，见其 README）。
  - HBA toolkit：`external/hba_toolkit/HBA`（软链 `~/aicode/HBA`；可用
    `AGT_HBA_TOOLKIT` 覆盖）。

```bash
# 一次性初始化
pip install -e .                      # 安装 contracts / pipeline（纯 Python）
bash scripts/build_workspace.sh       # colcon build（interfaces/导出节点/launch/控制台/studio）
source install/setup.bash
```

测试（注意 anysio 插件兼容问题，必须带 `-p no:anyio`）：

```bash
python3 -m pytest tests/unit tests/contract pipeline/optimization/test \
  tests/e2e/test_synthetic_optimize.py -p no:anyio -p no:cacheprovider -q
```

## 2. 建图入口（rosbag → map_package）

```bash
bash scripts/run_mapping.sh <rosbag2目录> [输出目录] --rate 2.0 \
  --setup "$PWD/install/setup.bash" \
  --backend-profile "$PWD/configs/backends/fast_livo2_lio.yaml" \
  [--no-pgo] [--no-rviz] [--dry-run]
```

- bag 为只读输入；输出目录必须为新/空目录，绝不覆盖。
- 建图输入既接受 rosbag2 目录（含 `metadata.yaml`），也接受**数据集描述目录**
  （目录内 `manifest.yaml` 用 `path`/`bag_path` 字段指向真实 bag；支持
  `${WORKSPACE}` 占位符与 `AGT_DATASET_WORKSPACE` 环境变量覆盖，
  解析结果记入 dry-run 计划的 `dataset_descriptor`/`dataset_manifest`）。
- 自动识别两种来源：`livox CustomMsg + Imu`（LIO 前端）与
  `PointCloud2 + Odometry`（`lio_odom` 回放直通，帧数容差建议 ±2%）。
- `--dry-run` 输出与源仓库同格式的 JSON 计划（无需 ROS）。
- 成功标志：`<输出>/map_package/` 通过 `contracts.map_package.verify_map_package`
  （`checksums.sha256` 存在且全部通过），`session.json` 状态 `completed`。
- 会话运行在独立 ROS domain（默认 89，`ROS_LOCALHOST_ONLY=1`），不干扰机器人。

## 3. 优化入口（map_package → 证据包）

```bash
bash scripts/optimize_map_package.sh run \
  --package "<...>/map_package" [--ascii] [--skip-loops] [--force] \
  [--toolkit ~/aicode/HBA] [--voxel 0.1] [--eval-voxel 0.2]
```

- 产出 `<map_package>/optimization/`：`config.yaml`、`hba_export/`、`logs/`、
  `maps/global_map_refined.ply`、`eval/metrics.{txt,json}`、`manifest.yaml`、
  `checksums.sha256`、`README.md`（布局见规格书 §4.3）。
- `--skip-loops` 会写空 `loops.jsonl`（否则 pgo 失败）。
- `checksums.sha256` 覆盖除自身外的全部文件（行数 = 文件数 − 1），可
  `sha256sum -c checksums.sha256` 自校验。

## 4. 全流程入口

```bash
bash scripts/run_complete_mapping.sh <bag> <output> <mapping 选项...> [--skip-optimization]
# 优化参数经环境变量传递：AGT_OPT_ARGS="--ascii"
```

## 5. UI 入口

```bash
bash scripts/map_studio.sh --package "<...>/map_package"   # MapStudio（PCL/Qt5 查看器）
bash scripts/mapping_console.sh                            # 建图/优化控制台（PyQt5，需 DISPLAY）
```

- MapStudio：`--package` 打开 map_package（`map_viewer -k/--package`）；PCD/PLY 浏览。
  CloudCompare 2.11.3（`cloudcompare`）原生支持 PLY、不支持 PCD；如需在
  CloudCompare 中查看，可用优化器的 `--ascii` 生成 `*_ascii.ply`，或先转换格式。

### 建图/优化控制台（四种模式，全部按钮）

模式下拉切换：**在线传感器建图（live）** / **录制数据集（record）** / **数据集建图（bag）** / **离线优化（optimize）**。

通用按钮：

| 按钮 | 作用 |
|---|---|
| 预览计划（dry-run） | 调用 CLI `--dry-run`，弹窗显示完整命令与计划 JSON，不启动任何节点 |
| 开始建图（record 模式文案为「开始录制数据集」） / 停止 | 启动/中止 `scripts/run_mapping.sh` 会话（独立 ROS domain 89） |
| 结束录制（在线） | 在线建图/录制数据集模式专用，调用 `/mapping/session/finish` 关闭 raw_bag（在线建图随后自动导出） |
| 打开输出目录 | 打开建图输出目录（留空时自动识别 CLI 生成的时间戳目录） |
| 刷新话题 | 查询 domain 89 的话题列表（只读视图） |
| 打开 RViz / 关闭 RViz | 以 domain 89 启动/关闭 RViz（显示建图话题） |
| 关闭所有 ROS 节点 | 清理本机映射相关进程（含 rosbag2、驱动、RViz）并复位界面状态 |

录制数据集（record）模式：复用在线传感器设置与输出目录，仅录制 `/livox/lidar`、`/livox/imu`
（及附加录制话题）到 `<输出>/raw_bag`，不启动 FAST-LIVO2 建图、不导出 map_package；
结束方式与在线建图相同（按钮调用 `/mapping/session/finish`、停止文件或自动结束秒数）。
该模式不显示屏蔽/RViz/PGO 控件，开始按钮文案为「开始录制数据集」。

在线传感器模式控件：Livox 配置 JSON（选择配置）、设备标签（bunker_v1/yhs_v1）、
发布频率（5/10/20/50 Hz）、frame_id、自动结束秒数（0=手动）、IMU 停摆超时、
附加录制话题（雷达/IMU 始终录制）。原始 bag 始终写入 `<输出>/raw_bag`。

数据集模式控件：数据集目录（选择数据集）、回放速率。

共用：输出目录、RViz 勾选、PGO 勾选、雷达遮挡屏蔽（方位/俯仰/距离 + 扇形预览）。

离线优化模式控件与按钮：map_package 目录（选择包）、重建/评估 voxel、
跳过回环补检、同时导出 ascii、覆盖已有证据包；**运行优化 / 停止优化 /
查看指标 / 校验证据包 / 打开证据包**。完成后状态栏显示"优化完成"，
「查看指标」展示 `eval/metrics.json`，「校验证据包」执行
`sha256sum -c checksums.sha256` 并报告结果。

## 6. 已验证基线（回归对照用，见规格书 §8.4）

参考包 `/media/hong/My Passport/data/2/mapmake_run2/map_package`（1433 帧）：

| 指标 | 基线 |
|---|---|
| 回环 | 39 accepted（663 verified） |
| PGO | 5924.73 → 585.363 |
| BA | 239 窗口 × 2 层 |
| 评估（voxel 0.2）基线/精化 | MME -1.561/-1.358，厚 4.27/4.43 cm，planar 0.13/0.10 |

## 7. 已知坑（务必注意）

1. `~/aicode/mapmake`、`~/aicode/HBA`、`~/aicode/mapping` 均为只读引用，不得修改。
2. profile 中所有路径相对 profile 文件所在目录解析；`source_files_sha256`
   兜底无 git 历史的来源固定；`config_sha256` 必须与实际原生配置哈希一致。
3. float32 校验用尺度相关容差 `tol = max(5e-6, 4·ulp_f32(max|coord|))`
   （1433 帧包实测最大重投影偏差 1.47e-5 m，不是几何错误）。
4. pytest 必须 `-p no:anyio`。
5. 回放 ≥2× 时 QoS 可能丢帧；lio_odom 帧数建议 ±2% 容差。
6. `--skip-loops` 必须产生空 `loops.jsonl`。
7. 外置盘 `/media/hong/My Passport/data/2` 未挂载时，真实数据测试一律 BLOCKED。
8. 本机为 Wayland+GNOME：Qt 应用直接跑在 `DISPLAY=:0`（XWayland）即可；
   `QT_QPA_PLATFORM=wayland` 可切换原生 Wayland。
9. CloudCompare（Ubuntu/Debian 的 2.11.x 包）**不带 qPCL 插件**，`.pcd` 会报
   `Can't guess file format: unhandled file extension 'pcd'`，这不是点云坏。
   用 `scripts/pcd_to_ply.py <map.pcd>` 转成 `.ply`（内置 Core I/O 直接可开），
   或改用带 qPCL 的 CloudCompare（自行编译/AppImage）。

## 8. 入口脚本一览

| 脚本 | 用途 |
|---|---|
| `scripts/run_mapping.sh` | 建图（bag → map_package） |
| `scripts/optimize_map_package.sh` | 离线优化（map_package → 证据包） |
| `scripts/run_complete_mapping.sh` | 全流程（建图 + 优化） |
| `scripts/map_studio.sh` | UI：MapStudio 查看器 |
| `scripts/mapping_console.sh` | UI：建图控制台 |
| `scripts/pcd_to_ply.py` | 点云格式转换（PCD → PLY，供 CloudCompare） |
| `scripts/build_workspace.sh` | colcon 构建工作区 overlay |
| `scripts/mapping_launch_env.sh` | launch 环境（ROS/外部 overlay/本仓库 overlay 顺序 source） |

## 9. UI 检测与修复文档

- [`UI_FIX_REPORT.md`](UI_FIX_REPORT.md)：UI 修复说明与跨项目检查清单（改动明细、问题域分类、前后对照）。
- [`UI_QA_CHECKLIST.md`](UI_QA_CHECKLIST.md)：UI 完整检测清单（P0–P3）与解决办法建议（每条含检查/检测方法/症状/解决办法/本仓库状态）。
