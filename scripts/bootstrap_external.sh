#!/usr/bin/env bash
# 外部依赖引导：在其他电脑重建 external/ 下的锁定软链，并按需重钉哈希。
#
# usage: scripts/bootstrap_external.sh [选项]
#   --hba PATH                 HBA 工具链根（含 build/hba 与 scripts/），默认 $AGT_HBA_TOOLKIT_PATH 或 ~/aicode/HBA
#   --fastlivo2-install PATH   FAST-LIVO2 工作区的 install 目录（含 fast_livo 与 local_setup.bash），
#                              默认 $AGT_FASTLIVO2_OVERLAY 或 ~/aicode/mapping/install
#   --fastlivo2-src PATH       FAST-LIVO2 源码目录（默认尝试 <install 上一级>/src/FAST-LIVO2-ROS2 等常见位置）
#   --adapter-install PATH     归一化适配器 overlay 的 install 目录，默认 $AGT_ADAPTER_OVERLAY 或 ~/aicode/mapmake/install
#   --repin                    重算 configs/backends/fast_livo2_lio.yaml 的 config_sha256 与 source_files_sha256
#   --check                    只检查不修改（校验软链解析与 profile 哈希一致）
#
# 说明：本项目只读引用外部 FAST-LIVO2 / HBA 工作区，不复制其源码；
# 本脚本只重建 external/ 下的软链与机器本地的 overlay.env（均为本地生成物）。
set -eo pipefail

ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/.." && pwd)"
HBA="${AGT_HBA_TOOLKIT_PATH:-$HOME/aicode/HBA}"
FASTLIVO2_INSTALL="${AGT_FASTLIVO2_OVERLAY:-$HOME/aicode/mapping/install}"
FASTLIVO2_SRC=""
ADAPTER_INSTALL="${AGT_ADAPTER_OVERLAY:-$HOME/aicode/mapmake/install}"
REPIN=0
CHECK=0
PROFILE="$ROOT/configs/backends/fast_livo2_lio.yaml"
EXE_REL="fast_livo/lib/fast_livo/fastlivo_mapping"

usage() {
  sed -n '2,15p' "$0" | sed 's/^# \{0,1\}//'
}

fail() { echo "[bootstrap] FAILED: $*" >&2; exit 2; }

while [[ $# -gt 0 ]]; do
  case "$1" in
    --hba) HBA="$2"; shift 2;;
    --fastlivo2-install) FASTLIVO2_INSTALL="$2"; shift 2;;
    --fastlivo2-src) FASTLIVO2_SRC="$2"; shift 2;;
    --adapter-install) ADAPTER_INSTALL="$2"; shift 2;;
    --repin) REPIN=1; shift;;
    --check) CHECK=1; shift;;
    --help|-h) usage; exit 0;;
    *) echo "unknown argument: $1" >&2; exit 2;;
  esac
done

[[ -x "$HBA/build/hba" ]] || fail "HBA 不完整：$HBA/build/hba 不存在或不可执行"
[[ -f "$FASTLIVO2_INSTALL/local_setup.bash" ]] \
  || fail "FAST-LIVO2 overlay 不完整：$FASTLIVO2_INSTALL/local_setup.bash 不存在"
[[ -x "$FASTLIVO2_INSTALL/$EXE_REL" ]] \
  || fail "FAST-LIVO2 可执行不存在：$FASTLIVO2_INSTALL/$EXE_REL"
if [[ -n "$ADAPTER_INSTALL" ]]; then
  [[ -f "$ADAPTER_INSTALL/local_setup.bash" ]] \
    || fail "适配器 overlay 不完整：$ADAPTER_INSTALL/local_setup.bash 不存在"
fi

if [[ -z "$FASTLIVO2_SRC" ]]; then
  ws="$(dirname -- "$FASTLIVO2_INSTALL")"
  for candidate in "$ws/src/FAST-LIVO2-ROS2" "$ws/src/fastlivo2" "$ws/src/FAST_LIVO2"; do
    if [[ -d "$candidate" ]]; then FASTLIVO2_SRC="$candidate"; break; fi
  done
fi
[[ -n "$FASTLIVO2_SRC" && -d "$FASTLIVO2_SRC" ]] \
  || fail "找不到 FAST-LIVO2 源码目录（用 --fastlivo2-src 指定）"

# 用相对路径软链（git 提交的即是相对软链；克隆/解压后由本脚本按本机路径重建）。
make_rel_symlink() { # <target> <link>
  local target="$1" link="$2"
  if [[ -e "$link" && ! -L "$link" ]]; then
    fail "已存在且不是软链，拒绝覆盖：$link（如为本机真实目录请先移走）"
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

verify_rel_symlink() { # <link> <expected real target>
  local link="$1" expected="$2"
  [[ -L "$link" ]] || fail "不是软链：$link"
  local resolved
  resolved="$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$link")"
  [[ "$resolved" == "$(python3 -c 'import os,sys; print(os.path.realpath(sys.argv[1]))' "$expected")" ]] \
    || fail "软链指向不符：$link -> $resolved（期望 $expected）"
}

LINKS=(
  "$HBA|$ROOT/external/hba_toolkit/HBA"
  "$FASTLIVO2_SRC|$ROOT/external/fastlivo2/src"
  "$FASTLIVO2_INSTALL/$EXE_REL|$ROOT/external/fastlivo2/bin/fastlivo_mapping"
)

if [[ $CHECK -eq 1 ]]; then
  for pair in "${LINKS[@]}"; do
    target="${pair%%|*}"; link="${pair##*|}"
    verify_rel_symlink "$link" "$target"
  done
  python3 - "$PROFILE" <<'PY' || exit 2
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
    problems.append(f"config_sha256 不匹配: {config}（用 --repin 重钉）")
for rel, digest in backend.get('source_files_sha256', {}).items():
    path = (base / rel).resolve()
    if not path.is_file():
        problems.append(f"source_files_sha256 目标缺失: {path}")
    elif sha(path) != digest:
        problems.append(f"source_files_sha256 不匹配: {path}（用 --repin 重钉）")
if problems:
    print('[bootstrap] FAILED: ' + '; '.join(problems), file=sys.stderr)
    sys.exit(2)
print('[bootstrap] profile 哈希与软链检查通过')
PY
  echo "[bootstrap] OK (--check)"
  exit 0
fi

for pair in "${LINKS[@]}"; do
  target="${pair%%|*}"; link="${pair##*|}"
  make_rel_symlink "$target" "$link"
  echo "[bootstrap] linked $link -> $target"
done

cat > "$ROOT/external/fastlivo2/overlay.env" <<EOF
# 由 scripts/bootstrap_external.sh 在本机生成（不入库，见 .gitignore）
export AGT_FASTLIVO2_OVERLAY="$FASTLIVO2_INSTALL"
export AGT_ADAPTER_OVERLAY="$ADAPTER_INSTALL"
EOF
echo "[bootstrap] wrote external/fastlivo2/overlay.env"

if [[ $REPIN -eq 1 ]]; then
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
old = backend['config_sha256']
backend['config_sha256'] = sha(config)
print(f"[bootstrap] config_sha256: {old[:12]}… -> {backend['config_sha256'][:12]}… ({config})")
recomputed = {}
for rel in backend.get('source_files_sha256', {}):
    path = (base / rel).resolve()
    if not path.is_file():
        print(f"[bootstrap] FAILED: source file missing: {path}", file=sys.stderr)
        sys.exit(2)
    recomputed[rel] = sha(path)
    print(f"[bootstrap] source_files_sha256[{rel}]: "
          f"{backend['source_files_sha256'][rel][:12]}… -> {recomputed[rel][:12]}…")
backend['source_files_sha256'] = recomputed
profile.write_text(yaml.safe_dump(doc, sort_keys=True, allow_unicode=True), encoding='utf-8')
print('[bootstrap] profile 已重钉：configs/backends/fast_livo2_lio.yaml')
PY
else
  echo "[bootstrap] 提示：如新机器的 FAST-LIVO2 构建与钉定哈希不同，加 --repin 重新钉定 profile。"
fi

echo "[bootstrap] done"
