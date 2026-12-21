# AGT Map（mapmakefastlio）— FAST-LIVO2 LIO 建图 + 离线 PGO/BA 优化

AGT LIO–PGO Mapping 的独立重构部署：

- **建图**：rosbag(MID360) → verified source `map_package`
  （FAST-LIVO2 LIO-only 前端，或 `lio_odom` 回放直通）
- **离线优化**：`map_package` → export → 回环补检 → PGO → 点面 BA →
  稠密重建 → 定量评估，并归档 sha256 证据包

算法依赖（FAST-LIVO2、livox 驱动、适配器、HBA）**源码已纳入本仓库**，
构建产物不入库；一条命令完成全部构建。本项目本身只做编排与契约校验。

## 快速开始

```bash
# 依赖：ROS 2 Humble + 见 docs/DEPLOYMENT.md 的 apt 清单
pip install -e .                      # contracts / pipeline（纯 Python，numpy + PyYAML）
bash scripts/setup_all.sh             # 一键完整构建：Livox-SDK2 → colcon(本项目+外部源码) →
                                      # HBA → overlay.env → 自检
source install/setup.bash

bash scripts/run_mapping.sh <bag> <output> --rate 2.0 --no-pgo --no-rviz
bash scripts/optimize_map_package.sh run --package "<output>/map_package" --ascii
```

完整用户手册见 [`docs/README.md`](docs/README.md)；部署指南见
[`docs/DEPLOYMENT.md`](docs/DEPLOYMENT.md)；迁移映射与验收记录（含真实数据回归对比）
见 [`docs/REBUILD_REPORT.md`](docs/REBUILD_REPORT.md)；UI 修复说明见
[`docs/UI_FIX_REPORT.md`](docs/UI_FIX_REPORT.md)；**UI 完整检测清单（P0–P3）与解决办法建议**见
[`docs/UI_QA_CHECKLIST.md`](docs/UI_QA_CHECKLIST.md)。

## 目录

| 路径 | 内容 |
|---|---|
| `contracts/` | map_package 读写/校验、backend profile、FAST-LIVO2 原生配置（纯 Python） |
| `pipeline/mapping/` | 建图编排（preflight / registry / snapshot / session_launch / CLI） |
| `pipeline/exporters/` | ROS2 导出节点（frontend_map_exporter / wait_ready / export_verified） |
| `pipeline/optimization/` | 离线优化编排（loops/PGO/BA/rebuild/eval + 证据包） |
| `external/` | 锁定外部依赖（fastlivo2 overlay、HBA toolkit，只读引用） |
| `interfaces/` | 消息契约（KeyframeArray 等） |
| `apps/` | studio（PCL/Qt5 查看器）、console（PyQt5 建图控制台） |
| `configs/` | 默认后端与 profile 模板（全部相对路径）；`configs/livox/` 保留 MID360、AVIA、MID360s 三种机型的 Livox 驱动默认配置 JSON |
| `scripts/` | 五个入口脚本 + 构建/launch 环境脚本 |
| `tests/` | unit / contract / e2e（合成 + 真实数据） |
| `docs/` | 用户手册与 REBUILD_REPORT |

## 测试

```bash
python3 -m pytest tests/unit tests/contract pipeline/optimization/test \
  tests/e2e/test_synthetic_optimize.py -p no:anyio -p no:cacheprovider -q
```
