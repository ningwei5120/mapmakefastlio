# external/fastlivo2 —— FAST-LIVO2 锁定依赖（源码已纳入仓库）

为保证「克隆即可完整部署」，FAST-LIVO2 及其依赖源码已纳入本仓库；
构建产物（`build/ install/ sdk2_build/ bin/fastlivo_mapping overlay.env`）不入库，
由 `scripts/setup_all.sh` 在本机生成。

## 目录布局

| 路径 | 内容 |
|---|---|
| `src/` | **FAST-LIVO2-ROS2 包源码本体**（`package.xml`、`CMakeLists.txt`、`src/` …），即 backend profile 的 `source_path` |
| `deps/livox_ros_driver2/` | Livox ROS2 驱动源码（CustomMsg 输入契约） |
| `deps/Livox-SDK2/` | Livox SDK2 源码（构建为 `livox_sdk2` 包/静态库，驱动依赖） |
| `deps/vikit_common/`、`deps/vikit_ros/` | FAST-LIVO2 依赖的 vikit 工具包源码 |
| `config/lio_only_mid360.yaml` | 固化的原生 LIO-only 参数（`config_sha256` 钉定） |
| `setup.bash` | 外部 overlay 入口：跑过 `setup_all.sh` 后指向本仓库 `install/`（经 `overlay.env`） |
| `bin/fastlivo_mapping` | 由 `setup_all.sh` 生成 → `install/fast_livo/lib/fast_livo/fastlivo_mapping`（相对软链） |
| `overlay.env` | 本机生成（不入库），记录 `AGT_FASTLIVO2_OVERLAY` / `AGT_ADAPTER_OVERLAY` |

## 构建

```bash
bash scripts/setup_all.sh          # Livox-SDK2 → colcon（本项目 + 本目录源码）→ HBA → 自检
bash scripts/bootstrap_external.sh --check   # 校验软链与 profile 双哈希
```

## 版本钉定（profile 双哈希）

`configs/backends/fast_livo2_lio.yaml` 绑定：

- `config_sha256`：`config/lio_only_mid360.yaml` 的实际哈希（改动原生配置必须重钉）；
- `source_files_sha256`：`src/src/LIVMapper.cpp`、`src/src/main.cpp`、`src/CMakeLists.txt`、
  `src/package.xml` —— 无 git 历史的来源固定手段。

升级 FAST-LIVO2：替换 `src/`（及相应 `deps/`）源码 → `bash scripts/bootstrap_external.sh --repin`
→ 在 `docs/REBUILD_REPORT.md` 记录新哈希与来源提交。

## 覆盖模式（使用机器上已有的外部工作区）

```bash
bash scripts/bootstrap_external.sh --hba ~/aicode/HBA \
  --fastlivo2-install ~/aicode/mapping/install \
  --fastlivo2-src ~/aicode/mapping/src/FAST-LIVO2-ROS2 \
  --adapter-install ~/aicode/mapmake/install
```

覆盖模式下 `overlay.env` 指向外部工作区，不改动仓库自带源码（`--force` 才替换为软链）。

## 约束

- 本目录源码视为只读依赖：除接线（`config/`）与 `--repin` 哈希流程外不修改上游代码。
- 端口/域隔离：会话经 `ROS_DOMAIN_ID=89` 与本机其他 ROS 流量隔离。
