#!/usr/bin/env bash
# FAST-LIVO2 + 归一化适配器外部 overlay（只读引用，见 README.md）。
# 用法：source external/fastlivo2/setup.bash
# 本机路径可用 scripts/bootstrap_external.sh 写入 overlay.env（不入库）覆盖。
# 被 source 时必须恢复调用方的 shell 选项（不得把 nounset 留给调用方）。
_AGT_CALLER_OPTS="$-"
_AGT_CALLER_PIPEFAIL=0
shopt -qo pipefail && _AGT_CALLER_PIPEFAIL=1
set -eo pipefail

_FASTLIVO2_DIR="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")" && pwd)"
if [[ -f "$_FASTLIVO2_DIR/overlay.env" ]]; then
  # shellcheck disable=SC1091
  source "$_FASTLIVO2_DIR/overlay.env"
fi
unset _FASTLIVO2_DIR

AGT_ROS_SETUP="${AGT_ROS_SETUP:-/opt/ros/humble/setup.bash}"
AGT_FASTLIVO2_OVERLAY="${AGT_FASTLIVO2_OVERLAY:-$HOME/aicode/mapping/install}"
AGT_ADAPTER_OVERLAY="${AGT_ADAPTER_OVERLAY:-$HOME/aicode/mapmake/install}"

# ROS setup 脚本读取未定义变量；不要在此启用 nounset。
set +u
# shellcheck disable=SC1090
source "$AGT_ROS_SETUP"
# shellcheck disable=SC1090
source "$AGT_FASTLIVO2_OVERLAY/local_setup.bash"
# shellcheck disable=SC1090
source "$AGT_ADAPTER_OVERLAY/local_setup.bash"

export AGT_FASTLIVO2_OVERLAY AGT_ADAPTER_OVERLAY

case "$_AGT_CALLER_OPTS" in *u*) set -u ;; *) set +u ;; esac
case "$_AGT_CALLER_OPTS" in *e*) ;; *) set +e ;; esac
[[ $_AGT_CALLER_PIPEFAIL -eq 1 ]] || set +o pipefail
unset _AGT_CALLER_OPTS _AGT_CALLER_PIPEFAIL
