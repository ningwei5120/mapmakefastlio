# AGT Map（mapmakefastlio）— FAST-LIVO2 LIO 建图 + 离线 PGO/BA 优化

AGT LIO–PGO Mapping 的独立重构部署：

- **建图**：rosbag(MID360) → verified source `map_package`
  （FAST-LIVO2 LIO-only 前端，或 `lio_odom` 回放直通）
- **离线优化**：`map_package` → export → 回环补检 → PGO → 点面 BA →
  稠密重建 → 定量评估，并归档 sha256 证据包

算法一律外部化（FAST-LIVO2 / HBA / 重建 / 评估），本项目只做编排与契约校验。

## 快速开始

```bash
pip install -e .                      # contracts / pipeline（纯 Python，numpy + PyYAML）
bash scripts/build_workspace.sh       # colcon build（interfaces / 节点 / launch / UI）
source install/setup.bash

bash scripts/run_mapping.sh <bag> <output> --rate 2.0 \
  --setup "$PWD/install/setup.bash" \
  --backend-profile "$PWD/configs/backends/fast_livo2_lio.yaml" --no-pgo --no-rviz
bash scripts/optimize_map_package.sh run --package "<output>/map_package" --ascii
```

完整用户手册见 [`docs/README.md`](docs/README.md)；
迁移映射与验收记录（含真实数据回归对比）见 [`docs/REBUILD_REPORT.md`](docs/REBUILD_REPORT.md)。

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
| `configs/` | 默认后端与 profile 模板（全部相对路径） |
| `scripts/` | 五个入口脚本 + 构建/launch 环境脚本 |
| `tests/` | unit / contract / e2e（合成 + 真实数据） |
| `docs/` | 用户手册与 REBUILD_REPORT |

## 测试

```bash
python3 -m pytest tests/unit tests/contract pipeline/optimization/test \
  tests/e2e/test_synthetic_optimize.py -p no:anyio -p no:cacheprovider -q
```
