# external/fastlivo2 —— FAST-LIVO2 锁定 overlay（只读引用）

本目录不复制 FAST-LIVO2 源码，只提供**启动覆盖 + 原生配置 + 可执行入口**，
把本机已构建、已验证的外部工作区钉死为一个稳定的 overlay。

## 组件来源（全部只读，禁止改动）

| 项 | 路径 | 说明 |
|---|---|---|
| FAST-LIVO2 源码 | `~/aicode/mapping/src/FAST-LIVO2-ROS2` | 上游 FAST-LIVO2 ROS2 port，`src/` 软链到本目录 `src/` |
| FAST-LIVO2 构建 overlay | `~/aicode/mapping/install` | `fast_livo`、`livox_ros_driver2`（只读引用） |
| 归一化适配器 | `~/aicode/mapmake/install` | `agt_mapping_frontend_adapter`、`agt_lidar_mask`（只读引用） |
| 原生 LIO-only 配置基线 | `~/aicode/mapping/install/fast_livo/share/fast_livo/config/mid360_lio_only.yaml` | sha256 `64536dc5…25627`，本目录 `config/lio_only_mid360.yaml` 基于它固化 |

版本钉死方式：本目录 `config/lio_only_mid360.yaml` 的 sha256 记录在
`configs/backends/fast_livo2_lio.yaml` 的 `backend.config_sha256`；
`backend.source_files_sha256` 钉住源码关键文件哈希（无 git 历史时的兜底，
对应规格书 §4.2 与 §9.2）。

## setup.bash

`setup.bash` 依次 source：

1. `/opt/ros/humble/setup.bash`（可用 `AGT_ROS_SETUP` 覆盖）
2. `$AGT_FASTLIVO2_OVERLAY/local_setup.bash`（默认 `~/aicode/mapping/install`）
3. `$AGT_ADAPTER_OVERLAY/local_setup.bash`（默认 `~/aicode/mapmake/install`）

产物在本仓库 `install/` overlay 之下（scripts 负责 source 顺序：外部 overlay 在前，
本仓库 overlay 在后）。

## 约束

- 不修改上述任何只读工作区（规格书 §9.1）。
- 升级 FAST-LIVO2 时：更新 `bin/fastlivo_mapping` 软链目标、`config_sha256` 与
  `source_files_sha256`，并在 `docs/REBUILD_REPORT.md` 记录新哈希。
