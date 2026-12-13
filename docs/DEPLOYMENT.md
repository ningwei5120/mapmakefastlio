# 部署指南（其他电脑上的完整部署）

> 本项目**自带全部算法依赖源码**（FAST-LIVO2、livox 驱动、Livox-SDK2、vikit、
> 归一化适配器、HBA 工具链），克隆后一条命令即可完成完整构建；
> 构建产物不入库，只依赖系统级依赖（ROS 2 / 系统库）。

## 1. 系统依赖（Ubuntu 22.04 参考集）

```bash
# ROS 2 Humble（官方 apt 源）
sudo apt install ros-humble-desktop
# 构建工具与 Python
sudo apt install python3-colcon-common-extensions cmake build-essential \
                 python3-numpy python3-yaml python3-scipy python3-pyqt5
# HBA 工具链依赖（Ceres / GTSAM）
sudo apt install libceres-dev ros-humble-gtsam
# FAST-LIVO2 / 驱动 / MapStudio 依赖
sudo apt install libboost-all-dev libfmt-dev libapr1-dev \
                 libeigen3-dev libpcl-dev libyaml-cpp-dev qttools5-dev qtbase5-dev libgl-dev
```

| 依赖 | 用途 |
|---|---|
| `ros-humble-desktop` | rclcpp、cv_bridge、image_transport、pcl_ros、rviz2、rosbag2 |
| `libceres-dev` + `ros-humble-gtsam` | HBA 的 BA/PGO 后端 |
| `libapr1-dev` + `libfmt-dev` + `libboost-all-dev` | livox 驱动 / FAST-LIVO2 编译 |
| `libpcl-dev` + `libeigen3-dev` + `libyaml-cpp-dev` + Qt5 | FAST-LIVO2 / MapStudio / 控制台 |
| `python3-scipy` | HBA 稠密重建脚本 |

## 2. 获取与安装

```bash
git clone https://github.com/ningwei5120/mapmakefastlio.git
cd mapmakefastlio
pip install -e .          # contracts / pipeline（纯 Python）
```

## 3. 一条命令完整构建

```bash
bash scripts/setup_all.sh
```

依次完成：

1. **Livox-SDK2** → 安装到 `install/livox_sdk2`（驱动构建时自动从工作区查找）；
2. **colcon build**（`--symlink-install`）：本项目全部包 + 仓库内外部源码
   （`external/fastlivo2/src`、`external/fastlivo2/deps/*`、`external/adapter/*`）；
3. **HBA**：`external/hba_toolkit/HBA/build/hba`（Ceres/GTSAM 链接）；
4. 写 `external/fastlivo2/overlay.env` 与 `fastlivo_mapping` 软链；
5. 运行 `scripts/bootstrap_external.sh --check` 自检（软链 + profile 双哈希）。

构建完成后：

```bash
source install/setup.bash
```

## 4. 验证部署

```bash
# 单元 / 契约 / UI / 合成数据 E2E
python3 -m pytest tests/unit tests/contract pipeline/optimization/test \
  tests/e2e/test_synthetic_optimize.py -p no:anyio -p no:cacheprovider -q

# 建图 dry-run（任意 rosbag2 目录 / 数据集描述目录 / MID360 配置）
bash scripts/run_mapping.sh <bag或描述目录> /tmp/deploy_check --dry-run --no-rviz
bash scripts/run_mapping.sh --live --livox-config <MID360_config.json> \
  /tmp/deploy_live --dry-run --no-rviz

# UI
bash scripts/mapping_console.sh --help        # 三模式控制台
bash scripts/map_studio.sh --package <map_package>
```

## 5. 覆盖模式（机器上已有外部工作区）

不想用仓库自带源码时（例如复用已验证的外部构建）：

```bash
bash scripts/bootstrap_external.sh \
  --hba ~/aicode/HBA \
  --fastlivo2-install ~/aicode/mapping/install \
  --fastlivo2-src ~/aicode/mapping/src/FAST-LIVO2-ROS2 \
  --adapter-install ~/aicode/mapmake/install
```

覆盖模式下 `overlay.env` 指向外部工作区；仓库自带源码保留（`--force` 才替换为软链）。
FAST-LIVO2 版本与钉定哈希不同时用 `--repin` 重钉 profile，并在
`docs/REBUILD_REPORT.md` 记录。

## 6. 机器相关事项

- **输入数据**：建图输入接受 rosbag2 目录或数据集描述目录（`manifest.yaml`
  的 `path` 指向真实 bag；`${WORKSPACE}` 占位可用 `AGT_DATASET_WORKSPACE` 覆盖）。
- **在线传感器**：主机需持有 `MID360_config.json` 中 `host_net_info` 的 IP
  （dry-run 输出 `network_hint`）；会话在 ROS domain 89 内隔离。
- **UI**：Wayland 下走 XWayland；异常时 `QT_QPA_PLATFORM=xcb`。
- **示例路径**：文档中的 `/home/hong/...`、`/media/hong/My Passport/...`
  是原开发机示例，替换为本机路径即可；代码与配置不依赖它们。
- **真机/外置盘测试**：在线链路需要物理 MID360；规格书 §8.4 的真实数据回归需要数据盘。

## 7. 常见问题

| 现象 | 处理 |
|---|---|
| `setup_all.sh` 报缺少 GTSAM/Ceres | `sudo apt install ros-humble-gtsam libceres-dev` |
| 报缺少 `liblivox_lidar_sdk_*` | 重新运行 `setup_all.sh`（SDK2 在 colcon 前单独构建） |
| `bootstrap_external.sh --check` 哈希不匹配 | 改过 `external/fastlivo2/config/` 或源码 → `--repin` 重钉 |
| colcon 找不到包 | 必须经 `scripts/setup_all.sh` / `scripts/build_workspace.sh`（`--base-paths`，根目录有 pip 包边界） |
| 控制台无法启动 | 缺 `python3-pyqt5` 或 `DISPLAY`；先 `--help` 冒烟 |
| RMU/lidar 驱动找不到 SDK | 确认 `install/livox_sdk2` 存在，或重新 `setup_all.sh` |
