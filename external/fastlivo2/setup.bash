#!/usr/bin/env bash
# FAST-LIVO2 + 归一化适配器外部 overlay（只读引用，见 README.md）。
# 用法：source external/fastlivo2/setup.bash
set -eo pipefail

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
set -u

export AGT_FASTLIVO2_OVERLAY AGT_ADAPTER_OVERLAY
