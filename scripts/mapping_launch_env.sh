#!/usr/bin/env bash
# 建图会话的 launch 环境（由 pipeline/mapping/cli.py 以 argv 转发调用，绝不 eval）。
# usage: mapping_launch_env.sh <ros_setup> <backend_setup> <repo_setup> <command...>
set -eo pipefail
ros_setup="$1"; backend_setup="$2"; repo_setup="$3"; shift 3
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
# 外部 overlay 可能以 set -u 结尾，每次 source 前都显式关闭 nounset。
set +u
# shellcheck disable=SC1090
source "$ros_setup"
set +u
# --record-only 仅录制数据集时不需要 FAST-LIVO2 overlay（backend_setup 为空）。
if [[ -n "$backend_setup" ]]; then
  # shellcheck disable=SC1090
  source "$backend_setup"
fi
set +u
# shellcheck disable=SC1090
source "$repo_setup"
set -u
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "$@"
