#!/bin/bash
# Never replace a trusted application until the candidate satisfies its code requirement.
set -euo pipefail
cd "$(dirname "$0")/.."

fail() { echo "[语流] $*" >&2; exit 1; }

check_app() {
  /usr/bin/codesign --verify --deep --strict -R='identifier "io.yuliu.app" and anchor apple generic' "$1" ||
    fail "应用不是由 Apple 证书签署的语流，不能保证沿用授权。旧版已保留。"
}

requirement() {
  local rule
  rule=$(/usr/bin/codesign -d -r- "$1" 2>&1 | sed -n 's/^designated => //p')
  [[ -n "$rule" && "$rule" != *cdhash* ]] || fail "应用签名未指定稳定的跨版本身份。"
  printf '%s' "$rule"
}

check_update() {
  local before after
  check_app "$1"
  check_app "$2"
  before=$(requirement "$1")
  after=$(requirement "$2")
  /usr/bin/codesign --verify --strict -R="$before" "$2" &&
    /usr/bin/codesign --verify --strict -R="$after" "$1" ||
    fail "新旧应用的签名身份不兼容，请使用原身份重建。旧版已保留。"
}

if [[ $# == 3 && $1 == --check ]]; then
  check_update "$2" "$3"
  exit 0
fi
[[ $# == 0 ]] || fail "用法：bash packaging/macos_update.sh [--check 旧应用 新应用]"
app="$PWD/dist/Yuliu.app"
[[ -d "$app" && ! -L "$app" ]] || fail "当前目录没有已安装的独立应用。"
check_app "$app"
[[ -x .venv/bin/python ]] || fail "请先准备本地构建环境。"
if pgrep -x Yuliu >/dev/null; then fail "请先从菜单栏完全退出语流再更新。"; fi

# Match the public leaf certificate, never guess between local keychain identities.
stage=$(mktemp -d "$PWD/dist/.yuliu-update.XXXXXXXX")
trap 'rm -rf -- "${stage:?}"' EXIT
if [[ -z "${YULIU_CODESIGN_IDENTITY:-}" ]]; then
  (cd "$stage" && /usr/bin/codesign -d --extract-certificates "$app")
  fp=$(shasum -a 1 "$stage/codesign0" | awk '{print toupper($1)}')
  [[ "$fp" =~ ^[0-9A-F]{40}$ ]] || fail "无法确认旧签名。"
  /usr/bin/security find-identity -v -p codesigning | awk -v fp="$fp" '$2 == fp {ok=1} END {exit !ok}' ||
    fail "原签名不可用，更新已取消。不会退回临时签名。"
  export YULIU_CODESIGN_IDENTITY="$fp"
fi
export PYINSTALLER_STRICT_BUNDLE_CODESIGN_ERROR=1
.venv/bin/python -m PyInstaller --noconfirm --clean --distpath "$stage/out" --workpath "$stage/work" packaging/yuliu_macos.spec
new="$stage/out/Yuliu.app"
check_update "$app" "$new"
"$new/Contents/MacOS/Yuliu" --version
if pgrep -x Yuliu >/dev/null; then fail "更新期间语流已启动，保留旧版。"; fi

# Keep the backup outside the cleanup directory even if the install is interrupted.
backup=$(mktemp -d "$PWD/dist/.yuliu-backup.XXXXXXXX")
mv "$app" "$backup/previous.bundle"
if ! mv "$new" "$app"; then
  mv "$backup/previous.bundle" "$app"
  fail "安装失败，已还原旧版。"
fi
echo "[语流] 已原位更新，旧版备份：$backup/previous.bundle"
