#!/usr/bin/env bash
# MapStudio 入口（查看/标注 map_package）。
# usage: scripts/map_studio.sh --package DIR [-- studio args]
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
ROS_SETUP="${ROS_SETUP:-/opt/ros/humble/setup.bash}"
[[ -f "$ROS_SETUP" ]] || { echo "ROS setup not found: $ROS_SETUP (set ROS_SETUP)" >&2; exit 2; }
# Humble setup 脚本会读取未定义变量；不要在此启用 nounset。
set +u
# shellcheck disable=SC1090
source "$ROS_SETUP"
if [[ -f "$ROOT/install/setup.bash" ]]; then
  # shellcheck disable=SC1090
  source "$ROOT/install/setup.bash"
fi
set -u
export AGT_MAP_ROOT="${AGT_MAP_ROOT:-$ROOT/runs}"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
if ! ros2 pkg executables agt_map_studio 2>/dev/null | grep -Fqx -- "agt_map_studio map_viewer"; then
  echo "agt_map_studio 未构建（先运行: bash scripts/build_workspace.sh && source install/setup.bash）" >&2
  exit 2
fi
exec ros2 run agt_map_studio map_viewer "$@"
