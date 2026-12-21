#!/usr/bin/env bash
# 外部依赖引导 / 校验。
#
# 默认（本地模式，仓库自带源码）：
#   验证 external/fastlivo2/src 源码、install/ 构建产物、HBA build、profile 双哈希，
#   创建 external/fastlivo2/bin/fastlivo_mapping 软链并写 overlay.env。
#   首次部署请先运行 scripts/setup_all.sh 完成构建。
#
# 覆盖模式（机器上已有外部工作区，不想用自带源码时）：
#   指定 --hba/--fastlivo2-install/--fastlivo2-src/--adapter-install 后，
#   在 external/ 下重建指向外部工作区的软链（--force 时替换仓库自带源码目录），
#   并按需 --repin 重钉 profile 哈希。
#
# usage: scripts/bootstrap_external.sh [--check] [--repin] [--force]
#        [--hba PATH] [--fastlivo2-install PATH] [--fastlivo2-src PATH] [--adapter-install PATH]
set -eo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
PROFILE="$ROOT/configs/backends/fast_livo2_lio.yaml"
EXE_REL="fast_livo/lib/fast_livo/fastlivo_mapping"
BIN_LINK="$ROOT/external/fastlivo2/bin/fastlivo_mapping"
SRC_DIR="$ROOT/external/fastlivo2/src"
HBA_DIR="$ROOT/external/hba_toolkit/HBA"

HBA=""
FASTLIVO2_INSTALL=""
FASTLIVO2_SRC=""
ADAPTER_INSTALL=""
REPIN=0
CHECK=0
FORCE=0

usage() { sed -n '2,20p' "$0" | sed 's/^# \{0,1\}//'; }
fail() { echo "[bootstrap] FAILED: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hba) HBA="$2"; shift 2;;
    --fastlivo2-install) FASTLIVO2_INSTALL="$2"; shift 2;;
    --fastlivo2-src) FASTLIVO2_SRC="$2"; shift 2;;
    --adapter-install) ADAPTER_INSTALL="$2"; shift 2;;
    --repin) REPIN=1; shift;;
    --check) CHECK=1; shift;;
    --force) FORCE=1; shift;;
    --help|-h) usage; exit 0;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done

real_of() { python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$1"; }

make_rel_symlink() { # <target> <link>
  local target="$1" link="$2"
  if [[ -e "$link" && ! -L "$link" ]]; then
    [[ $FORCE -eq 1 ]] || fail "已存在且不是软链，拒绝覆盖：$link（--force 强制替换）"
    rm -rf "$link"
  fi
  mkdir -p "$(dirname -- "$link")"
  python3 - "$target" "$link" <<'PY'
import os, sys
target = os.path.realpath(sys.argv[1])
link = os.path.abspath(sys.argv[2])
rel = os.path.relpath(target, os.path.dirname(link))
tmp = link + '.bootstrap_tmp'
if os.path.lexists(tmp):
    os.unlink(tmp)
os.symlink(rel, tmp)
os.replace(tmp, link)
PY
}

verify_profile_hashes() {
  python3 - "$PROFILE" <<'PY'
import hashlib, sys, yaml
from pathlib import Path
profile = Path(sys.argv[1])
doc = yaml.safe_load(profile.read_text(encoding='utf-8'))
backend = doc['backend']
base = profile.parent
def sha(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()
config = (base / backend['config_path']).resolve()
problems = []
if sha(config) != backend['config_sha256']:
    problems.append(f"config_sha256 不匹配: {config}（--repin 重钉或恢复原生配置）")
for rel, digest in backend.get('source_files_sha256', {}).items():
    path = (base / rel).resolve()
    if not path.is_file():
        problems.append(f"source_files_sha256 目标缺失: {path}")
    elif sha(path) != digest:
        problems.append(f"source_files_sha256 不匹配: {path}（--repin 重钉）")
if problems:
    print('[bootstrap] FAILED: ' + '; '.join(problems), file=sys.stderr)
    sys.exit(2)
print('[bootstrap] profile 哈希检查通过')
PY
}

repin_profile() {
  python3 - "$PROFILE" <<'PY'
import hashlib, re, sys, yaml
from pathlib import Path
profile = Path(sys.argv[1])
text = profile.read_text(encoding='utf-8')
doc = yaml.safe_load(text)
backend = doc['backend']
base = profile.parent
def sha(path):
    h = hashlib.sha256()
    h.update(Path(path).read_bytes())
    return h.hexdigest()
config = (base / backend['config_path']).resolve()
old = str(backend['config_sha256'])
new_config = sha(config)
text = re.sub(r'(config_sha256: )[0-9a-f]{64}', rf'\g<1>{new_config}', text, count=1)
print(f"[bootstrap] config_sha256: {old[:12]}… -> {new_config[:12]}…")
for rel, old_digest in backend.get('source_files_sha256', {}).items():
    path = (base / rel).resolve()
    if not path.is_file():
        print(f"[bootstrap] FAILED: source file missing: {path}", file=sys.stderr)
        sys.exit(2)
    new_digest = sha(path)
    text = re.sub(rf'({re.escape(Path(rel).name)}: )[0-9a-f]{{64}}',
                  rf'\g<1>{new_digest}', text, count=1)
    print(f"[bootstrap] source_files_sha256[{rel}]: {str(old_digest)[:12]}… -> {new_digest[:12]}…")
profile.write_text(text, encoding='utf-8')
# 重钉后必须与 YAML 解析结果一致（防止替换错位）。
yaml.safe_load(text)
print('[bootstrap] profile 已重钉')
PY
}

write_overlay_env() { # <fastlivo2_install> <adapter_install>
  cat > "$ROOT/external/fastlivo2/overlay.env" <<EOF
# 由 scripts/bootstrap_external.sh 在本机生成（不入库，见 .gitignore）
export AGT_FASTLIVO2_OVERLAY="$1"
export AGT_ADAPTER_OVERLAY="$2"
EOF
  echo "[bootstrap] wrote external/fastlivo2/overlay.env"
}

# ================= 覆盖模式：指向机器上的外部工作区 =================
if [[ -n "$HBA$FASTLIVO2_INSTALL$FASTLIVO2_SRC$ADAPTER_INSTALL" ]]; then
  [[ -n "$HBA" && -x "$HBA/build/hba" ]] || fail "HBA 不完整（--hba 后需存在 build/hba）：$HBA"
  [[ -n "$FASTLIVO2_INSTALL" && -f "$FASTLIVO2_INSTALL/local_setup.bash" ]] \
    || fail "FAST-LIVO2 overlay 不完整（--fastlivo2-install）：$FASTLIVO2_INSTALL"
  [[ -x "$FASTLIVO2_INSTALL/$EXE_REL" ]] \
    || fail "FAST-LIVO2 可执行不存在：$FASTLIVO2_INSTALL/$EXE_REL"
  if [[ -z "$FASTLIVO2_SRC" ]]; then
    ws="$(dirname -- "$FASTLIVO2_INSTALL")"
    for candidate in "$ws/src/FAST-LIVO2-ROS2" "$ws/src/fastlivo2"; do
      [[ -d "$candidate" ]] && FASTLIVO2_SRC="$candidate" && break
    done
  fi
  [[ -n "$FASTLIVO2_SRC" && -d "$FASTLIVO2_SRC" ]] \
    || fail "找不到 FAST-LIVO2 源码目录（--fastlivo2-src）"
  ADAPTER_INSTALL="${ADAPTER_INSTALL:-$FASTLIVO2_INSTALL}"

  if [[ $FORCE -eq 1 ]]; then
    [[ -d "$SRC_DIR" && ! -L "$SRC_DIR" ]] && rm -rf "$SRC_DIR"
    [[ -d "$HBA_DIR" && ! -L "$HBA_DIR" ]] && rm -rf "$HBA_DIR"
    make_rel_symlink "$HBA" "$HBA_DIR"
    make_rel_symlink "$FASTLIVO2_SRC" "$SRC_DIR"
  else
    echo "[bootstrap] 覆盖模式未指定 --force：仓库自带源码保留，仅使用外部构建产物"
  fi
  make_rel_symlink "$FASTLIVO2_INSTALL/$EXE_REL" "$BIN_LINK"
  write_overlay_env "$FASTLIVO2_INSTALL" "$ADAPTER_INSTALL"
  if [[ $CHECK -eq 1 ]]; then
    verify_profile_hashes
    echo "[bootstrap] OK (--check, 覆盖模式)"
    exit 0
  fi
  [[ $REPIN -eq 1 ]] && repin_profile
  verify_profile_hashes
  echo "[bootstrap] 完成（覆盖模式）"
  exit 0
fi

# ================= 本地模式：仓库自带源码 =================
[[ -f "$SRC_DIR/CMakeLists.txt" && -d "$SRC_DIR/src" ]] \
  || fail "缺少仓库自带源码：$SRC_DIR（应包含 FAST-LIVO2-ROS2 包）"
[[ -d "$ROOT/external/fastlivo2/deps/livox_ros_driver2" ]] \
  || fail "缺少仓库自带源码：external/fastlivo2/deps/livox_ros_driver2"
[[ -f "$ROOT/install/local_setup.bash" ]] \
  || fail "尚未构建：请先运行 bash scripts/setup_all.sh"
[[ -x "$ROOT/install/$EXE_REL" ]] \
  || fail "FAST-LIVO2 未构建出可执行：$ROOT/install/$EXE_REL（重新运行 scripts/setup_all.sh）"
[[ -x "$HBA_DIR/build/hba" ]] \
  || fail "HBA 未构建：$HBA_DIR/build/hba 不存在（重新运行 scripts/setup_all.sh 或单独 cmake 构建）"

if [[ $CHECK -eq 0 ]]; then
  make_rel_symlink "$ROOT/install/$EXE_REL" "$BIN_LINK"
  write_overlay_env "$ROOT/install" "$ROOT/install"
fi

if [[ -L "$BIN_LINK" ]]; then
  [[ "$(real_of "$BIN_LINK")" == "$(real_of "$ROOT/install/$EXE_REL")" ]] \
    || fail "软链指向不符：$BIN_LINK（重新运行 bash scripts/bootstrap_external.sh）"
else
  fail "缺少软链：$BIN_LINK（运行 bash scripts/bootstrap_external.sh）"
fi

verify_profile_hashes || { [[ $REPIN -eq 1 ]] || exit 2; repin_profile; verify_profile_hashes; }
echo "[bootstrap] OK (本地模式${CHECK:+ --check})"
