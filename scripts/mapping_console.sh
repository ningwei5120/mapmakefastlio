#!/usr/bin/env bash
# 建图控制台入口（PyQt5）。控制台启动已验证的 CLI 管线，绝不绕过 preflight、
# 会话锁或 artifact 校验。
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "usage: mapping_console.sh [--package <dir>]"
  echo "  AGT Mapping Console（PyQt5）：rosbag2 数据集回放建图的图形前端。"
  echo "  无参数时打开控制台窗口（需要 DISPLAY）；它调用 scripts/run_mapping.sh。"
  exit 0
fi
export AGT_MAP_REPOSITORY="$ROOT"
export PYTHONPATH="$ROOT/apps/console:$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python3}" -m agt_map_console.app "$@"
