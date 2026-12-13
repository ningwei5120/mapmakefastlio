# 部署指南（在其他电脑上部署本项目）

> 本项目把算法外部化：仓库内只有契约、编排、UI 与测试；FAST-LIVO2、HBA 两个
> 外部工作区以**只读引用 + 哈希钉定**的方式依赖。在其他电脑部署 = 获取仓库 +
> 准备外部工作区 + 运行引导脚本 + 构建 + 验证。

## 1. 前置依赖（Ubuntu 22.04 参考集）

```bash
# ROS 2 Humble（官方 apt 源）与构建工具
sudo apt install ros-humble-desktop colcon cmake build-essential
# Python 依赖
sudo apt install python3-numpy python3-yaml python3-pyqt5
# 控制台/C++ 依赖（MapStudio 构建与运行）
sudo apt install qtbase5-dev libpcl-dev libeigen3-dev libyaml-cpp-dev libgl-dev
```

外部工作区（不复制进本仓库，需自行获取/构建）：

| 依赖 | 要求 | 参考布局 |
|---|---|---|
| HBA 工具链 | 含 `build/hba`、`scripts/{rebuild_dense_map,eval_map,make_cc_ascii}.py` | `~/aicode/HBA` |
| FAST-LIVO2 ROS2 工作区 | 已构建：`install/fast_livo/lib/fast_livo/fastlivo_mapping`、`local_setup.bash`；输出话题 `/aft_mapped_to_init`、`/cloud_registered_lidar`、`/path`（lidar 系） | `~/aicode/mapping`（源码 `src/FAST-LIVO2-ROS2`） |
| 归一化适配器 overlay | `agt_mapping_frontend_adapter`、`agt_lidar_mask` 已构建 | `~/aicode/mapmake` |

> 兼容性以 `configs/backends/fast_livo2_lio.yaml` 的双哈希钉定为准：
> `config_sha256`（本仓库自带原生配置）+ `source_files_sha256`（FAST-LIVO2 关键源码）。
> 新机器的 FAST-LIVO2 若来自同一上游提交，直接 `--check` 即可；若不同，
> 用引导脚本 `--repin` 重新钉定后记录到 `docs/REBUILD_REPORT.md`。

## 2. 获取项目

两种方式任选：

```bash
# A. 来自 git 服务器
git clone <远程仓库地址> mapmakefastlio && cd mapmakefastlio

# B. 来自离线压缩包（在源机器上生成，见 §6）
tar -xzf agt_map_deploy_YYYYMMDD.tar.gz && cd mapmakefastlio
```

## 3. 安装与构建

```bash
cd mapmakefastlio
pip install -e .                      # contracts / pipeline（纯 Python）
bash scripts/bootstrap_external.sh \
  --hba ~/aicode/HBA \
  --fastlivo2-install ~/aicode/mapping/install \
  --fastlivo2-src ~/aicode/mapping/src/FAST-LIVO2-ROS2 \
  --adapter-install ~/aicode/mapmake/install \
  [--repin]                           # 新机器源码不同时重钉哈希
bash scripts/bootstrap_external.sh --check     # 校验软链与哈希（应 OK）
bash scripts/build_workspace.sh               # colcon build（interfaces/节点/launch/UI）
source install/setup.bash
```

引导脚本做三件事：在 `external/` 下重建相对软链（`hba_toolkit/HBA`、
`fastlivo2/src`、`fastlivo2/bin/fastlivo_mapping`）；写机器本地
`external/fastlivo2/overlay.env`（不入库，供 `setup.bash` 读取）；`--repin`
时重算 profile 哈希。

## 4. 验证部署

```bash
python3 -m pytest tests/unit tests/contract pipeline/optimization/test \
  tests/e2e/test_synthetic_optimize.py -p no:anyio -p no:cacheprovider -q

# 建图 dry-run（把 <bag> 换成任意 rosbag2 目录、数据集描述目录或 MID360 配置）
bash scripts/run_mapping.sh <bag或描述目录> /tmp/deploy_check --dry-run --no-rviz
bash scripts/run_mapping.sh --live --livox-config <MID360_config.json> \
  /tmp/deploy_live --dry-run --no-rviz

# UI 冒烟（需要桌面）
bash scripts/mapping_console.sh --help
bash scripts/mapping_console.sh                      # 三模式控制台
bash scripts/map_studio.sh --package <map_package>   # 地图查看器
```

## 5. 机器相关事项

- **输入数据**：建图输入既接受 rosbag2 目录，也接受数据集描述目录（目录内
  `manifest.yaml` 用 `path` 指向真实 bag；`${WORKSPACE}` 占位可用环境变量
  `AGT_DATASET_WORKSPACE` 覆盖）。
- **在线传感器**：主机需持有 `MID360_config.json` 中 `host_net_info` 的 IP
  （dry-run 会输出 `network_hint`）；会话在 ROS domain 89 内隔离运行。
- **UI 环境**：Wayland 下 Qt 窗口正常（XWayland）；异常时 `QT_QPA_PLATFORM=xcb`。
- **文档中的示例路径**：`docs/` 与其他文档里出现的 `/home/hong/...`、
  `/media/hong/My Passport/...` 是原开发机的示例，替换为本机路径即可；
  代码与配置不依赖它们（profile 全部相对路径）。
- **外置盘/真机相关测试**：外置盘上的真实数据回归（规格书 §8.4）需要数据盘挂载；
  在线真机链路需要物理 MID360。

## 6. 在源机器上生成离线部署包

```bash
cd /home/hong/aicode/mapmakefastlio
git archive --format=tar.gz --prefix=mapmakefastlio/ HEAD \
  -o ~/agt_map_deploy_$(date +%Y%m%d).tar.gz
```

说明：压缩包只含已提交内容（不含 `build/ install/ log/ runs/`）；
`external/` 下的相对软链原样打包，解压后在新机器由
`scripts/bootstrap_external.sh` 重建指向本机外部工作区。外部工作区
（FAST-LIVO2、HBA、适配器）**不在**压缩包内，需在新机器单独准备。

## 7. 常见问题

| 现象 | 原因与处理 |
|---|---|
| `bootstrap_external.sh --check` 报 config_sha256 不匹配 | 原生配置被改动，`--repin` 或恢复 `external/fastlivo2/config/lio_only_mid360.yaml` |
| 报 source_files_sha256 不匹配 | 新机器 FAST-LIVO2 源码与开发机不同版本，`--repin` 后记录到报告 |
| `run_mapping.sh` 报 backend overlay 缺少 | `external/fastlivo2/setup.bash` 指向的 overlay 未构建，先构建外部工作区或改 `overlay.env` |
| colcon 找不到包 | 必须用 `scripts/build_workspace.sh`（`--base-paths`，根目录有 pip 包边界） |
| 控制台无法启动 | 缺 `python3-pyqt5` 或 `DISPLAY`；用 `--help` 先验证 |
