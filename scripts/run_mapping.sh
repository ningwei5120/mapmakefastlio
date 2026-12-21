#!/usr/bin/env bash
# 建图入口：rosbag(MID360) -> FAST-LIVO2 LIO-only -> verified source map_package。
# usage: scripts/run_mapping.sh <bag> [output] [--rate 2.0] [--setup ...] [--backend-profile ...]
#        [--no-pgo] [--no-rviz] [--dry-run]
#        scripts/run_mapping.sh --live <output> --livox-config <JSON> [--record-only] ...
set -eo pipefail
export PYTHONDONTWRITEBYTECODE=1
ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
export AGT_MAP_REPOSITORY="$ROOT"
export PYTHONPATH="$ROOT${PYTHONPATH:+:$PYTHONPATH}"
exec "${PYTHON:-python3}" -m pipeline.mapping.cli "$@"
