#!/usr/bin/env bash
# 构建 ROS2 overlay 包（interfaces / exporters / mapping launch / console / studio）。
# 注意：仓库根目录含 pip 包 setup.py，colcon 会把它当作根包而不再递归子目录，
# 因此这里用 --base-paths 显式指定包搜索根。
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
source "${ROS_SETUP:-/opt/ros/humble/setup.bash}"
cd "$ROOT"
exec colcon build --symlink-install \
  --base-paths interfaces pipeline apps \
  --cmake-args -DCMAKE_BUILD_TYPE=Release "$@"
