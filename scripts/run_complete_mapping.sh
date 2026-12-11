#!/usr/bin/env bash
# 全流程入口：建图（FAST-LIVO2 LIO-only verified source map package）+ 离线优化
# （loops/PGO/BA/rebuild/eval evidence bundle）。
#
# usage: run_complete_mapping.sh <bag> <output> [mapping options...] [--skip-optimization]
# 其余选项原样转发给 run_mapping.sh。
# 额外优化选项可通过环境变量传递：
#   AGT_OPT_ARGS="--ascii --skip-loops" scripts/run_complete_mapping.sh <bag> <out>
set -eo pipefail
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"

if [[ "${1:-}" == "--help" || "${1:-}" == "-h" ]]; then
  echo "usage: $0 <bag> <output> [mapping options...] [--skip-optimization]"
  echo "  其余选项原样转发给 scripts/run_mapping.sh（--rate/--setup/--backend-profile/--no-pgo/--no-rviz/--dry-run 等）。"
  echo "  额外优化选项通过环境变量 AGT_OPT_ARGS 传递，例如 AGT_OPT_ARGS=\"--ascii --skip-loops\"。"
  exit 0
fi

if [[ $# -lt 2 ]]; then
  echo "usage: $0 <bag> <output> [mapping options...] [--skip-optimization]" >&2
  exit 2
fi
bag="$1"; output="$2"; shift 2
skip_optimization=0
mapping_args=()
for arg in "$@"; do
  if [[ "$arg" == "--skip-optimization" ]]; then
    skip_optimization=1
  else
    mapping_args+=("$arg")
  fi
done

echo "[complete] stage 1/2: mapping"
bash "$ROOT/scripts/run_mapping.sh" "$bag" "$output" "${mapping_args[@]}"

if [[ $skip_optimization -eq 1 ]]; then
  echo "[complete] optimization skipped by request"
  exit 0
fi

resolved="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$output")"
package="$(find "$resolved" -maxdepth 3 -type d -name map_package -print -quit)"
if [[ -z "$package" ]]; then
  echo "[complete] FAILED: map_package not found under $resolved" >&2
  exit 1
fi

echo "[complete] stage 2/2: optimization ($package)"
# shellcheck disable=SC2086  # AGT_OPT_ARGS 有意按词切分
bash "$ROOT/scripts/optimize_map_package.sh" run --package "$package" ${AGT_OPT_ARGS:-}
echo "[complete] done"
