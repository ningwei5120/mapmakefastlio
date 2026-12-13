#!/usr/bin/env bash
# 完整构建：从仓库内自带的外部依赖源码开始，一条命令搭好全部运行环境。
#
# 组成：
#   1) Livox-SDK2（非 ROS 包）→ 安装到 <repo>/install/livox_sdk2（驱动自动从工作区查找）
#   2) colcon build：本项目包 + 外部依赖源码（FAST-LIVO2、livox_ros_driver2、vikit、适配器、lidar_mask）
#   3) HBA 工具链（Ceres/GTSAM 依赖，源码在 external/hba_toolkit/HBA）
#   4) 写 external/fastlivo2/overlay.env（本机 overlay 路径）与 fastlivo_mapping 软链
#   5) 运行 bootstrap_external.sh --check 自检
#
# 用法：bash scripts/setup_all.sh [--skip-hba] [--jobs N]
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
SKIP_HBA=0
JOBS="$(nproc 2>/dev/null || echo 4)"
while [[ $# -gt 0 ]]; do
  case "$1" in
    --skip-hba) SKIP_HBA=1; shift;;
    --jobs) JOBS="$2"; shift 2;;
    --help|-h) sed -n '2,12p' "$0" | sed 's/^# \{0,1\}//'; exit 0;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done

# shellcheck disable=SC1091
source "${ROS_SETUP:-/opt/ros/humble/setup.bash}"

need_cmd() { command -v "$1" >/dev/null 2>&1 || { echo "[setup] 缺少命令: $1（$2）" >&2; exit 2; }; }
need_cmd cmake "sudo apt install cmake"
need_cmd colcon "sudo apt install python3-colcon-common-extensions"
need_cmd python3 "sudo apt install python3"
if ! dpkg -s libceres-dev >/dev/null 2>&1 && [[ $SKIP_HBA -eq 0 ]]; then
  echo "[setup] 缺少 libceres-dev（sudo apt install libceres-dev libgtsam——或 ros-humble-gtsam）" >&2
  exit 2
fi
if ! ls /opt/ros/humble/lib/cmake/GTSAM >/dev/null 2>&1 && ! find /usr -maxdepth 5 -name 'gtsamConfig.cmake' 2>/dev/null | grep -q .; then
  echo "[setup] 缺少 GTSAM（sudo apt install ros-humble-gtsam）" >&2
  exit 2
fi

# ---------------- 1) Livox-SDK2 ----------------
if [[ ! -f "$ROOT/install/livox_sdk2/lib/liblivox_lidar_sdk_shared.so" ]]; then
  echo "[setup] 构建 Livox-SDK2 → install/livox_sdk2"
  cmake -S "$ROOT/external/fastlivo2/deps/Livox-SDK2" \
        -B "$ROOT/external/fastlivo2/sdk2_build" \
        -DCMAKE_BUILD_TYPE=Release \
        -DCMAKE_INSTALL_PREFIX="$ROOT/install/livox_sdk2" >/dev/null
  cmake --build "$ROOT/external/fastlivo2/sdk2_build" --parallel "$JOBS" >/dev/null
  cmake --install "$ROOT/external/fastlivo2/sdk2_build" >/dev/null
fi
echo "[setup] Livox-SDK2 OK: $ROOT/install/livox_sdk2"

# ---------------- 2) colcon：本项目 + 外部源码 ----------------
echo "[setup] colcon build（interfaces / pipeline / apps / external）"
cd "$ROOT"
colcon build --symlink-install \
  --base-paths interfaces pipeline apps external/fastlivo2/src external/fastlivo2/deps external/adapter \
  --parallel-workers "$JOBS" \
  --cmake-args -DCMAKE_BUILD_TYPE=Release

# ---------------- 3) HBA ----------------
if [[ $SKIP_HBA -eq 0 && ! -x "$ROOT/external/hba_toolkit/HBA/build/hba" ]]; then
  echo "[setup] 构建 HBA 工具链"
  cmake -S "$ROOT/external/hba_toolkit/HBA" \
        -B "$ROOT/external/hba_toolkit/HBA/build" \
        -DCMAKE_BUILD_TYPE=Release >/dev/null
  cmake --build "$ROOT/external/hba_toolkit/HBA/build" --parallel "$JOBS"
fi
echo "[setup] HBA OK: $ROOT/external/hba_toolkit/HBA/build/hba"

# ---------------- 4) overlay.env + 可执行软链 ----------------
mkdir -p "$ROOT/external/fastlivo2/bin"
cat > "$ROOT/external/fastlivo2/overlay.env" <<EOF
# 由 scripts/setup_all.sh 在本机生成（不入库，见 .gitignore）
export AGT_FASTLIVO2_OVERLAY="$ROOT/install"
export AGT_ADAPTER_OVERLAY="$ROOT/install"
EOF
ln -sfn ../../../install/fast_livo/lib/fast_livo/fastlivo_mapping \
  "$ROOT/external/fastlivo2/bin/fastlivo_mapping"
echo "[setup] overlay.env 与 fastlivo_mapping 软链就绪"

# ---------------- 5) 自检 ----------------
bash "$ROOT/scripts/bootstrap_external.sh" --check
echo "[setup] 完成。后续使用前请 source install/setup.bash"
