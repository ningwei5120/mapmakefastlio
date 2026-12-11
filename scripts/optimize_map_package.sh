#!/usr/bin/env bash
# 离线优化入口：map_package -> export -> loops -> PGO -> BA -> 稠密重建 -> 评估（证据包）。
# usage: scripts/optimize_map_package.sh run --package <map_package> [--out DIR]
#        [--toolkit ~/aicode/HBA] [--voxel 0.1] [--eval-voxel 0.2]
#        [--ascii] [--skip-loops] [--force]
set -eo pipefail
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export AGT_MAP_REPOSITORY="$ROOT"
# 默认使用仓库内锁定的 toolkit 软链（external/hba_toolkit/HBA）。
if [[ -z "${AGT_HBA_TOOLKIT:-}" && -x "$ROOT/external/hba_toolkit/HBA/build/hba" ]]; then
  export AGT_HBA_TOOLKIT="$ROOT/external/hba_toolkit/HBA"
fi
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python3}" -m pipeline.optimization.cli "$@"
