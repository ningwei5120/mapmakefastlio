# external/hba_toolkit —— HBA 优化工具链（源码已纳入仓库）

离线优化的重算法（loops 回环补检 / PGO / 点面 BA / 稠密重建 / 量化评估）全部来自
本工具链。为保证「克隆即可完整部署」，源码已纳入本仓库；构建产物 `build/` 不入库。

## 目录布局

| 路径 | 内容 |
|---|---|
| `HBA/CMakeLists.txt`、`HBA/src/` | `hba` 二进制源码（loops / pgo / ba 子命令） |
| `HBA/scripts/` | Python 脚本：`rebuild_dense_map.py`、`eval_map.py`、`make_cc_ascii.py` 等 |
| `HBA/build/hba` | 由 `scripts/setup_all.sh`（或单独 cmake）构建，产物不入库 |
| `HBA/README.md` | 上游说明 |

## 构建

```bash
bash scripts/setup_all.sh                       # 推荐：随完整构建一起
# 或单独构建：
cmake -S external/hba_toolkit/HBA -B external/hba_toolkit/HBA/build -DCMAKE_BUILD_TYPE=Release
cmake --build external/hba_toolkit/HBA/build --parallel
```

系统依赖（Ubuntu 22.04 + ROS Humble）：

```bash
sudo apt install cmake build-essential libeigen3-dev libpcl-dev libceres-dev ros-humble-gtsam python3-scipy
```

## 运行时接口（编排器只经 subprocess 调用）

| 命令 | 输出契约 |
|---|---|
| `build/hba loops --dir <export>` | stdout 含 `loops: N accepted (M verified)`，产物 `loops.jsonl` |
| `build/hba pgo --dir <export>` | stdout 含 `error A -> B`，产物 `pose_pgo.json` |
| `build/hba ba --dir <export> --poses <in> --out <out>` | 写 `pose_ba.json`；日志含每层窗口数 |
| `scripts/rebuild_dense_map.py --pcd-dir ... --poses ... --voxel X --out map.ply` | stdout 末行 `points: N` |
| `scripts/eval_map.py --voxel V <baseline> <refined>` | 表头 + 每行 `name points MME thick[cm] planar` |
| `scripts/make_cc_ascii.py --ply-only <map>` | 生成 `<stem>_ascii.ply` |

编排入口：`scripts/optimize_map_package.sh run --package <map_package>`（UI 同源）。
可用环境变量 `AGT_HBA_TOOLKIT` 指向其他工具链根目录（默认即本目录）。

## 版本说明

源码随本仓库提交，锁定在迁移时的上游快照（原开发机 `~/aicode/HBA`，无 git 历史，
commit 无法追溯，属已知 UNKNOWN）。升级时整体替换 `HBA/src` 与 `HBA/scripts`，
重新构建后在 `docs/REBUILD_REPORT.md` 记录，并回归 `tests/e2e` 与真实数据基线。
