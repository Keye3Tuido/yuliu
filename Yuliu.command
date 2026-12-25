#!/bin/bash
set -euo pipefail
cd "$(dirname "$0")"
app="$PWD/dist/Yuliu.app"
gui=false
if [ "$#" -eq 0 ] || [ "$1" = "--background" ]; then
  gui=true
fi
# Reuse the same signed bundle on each launch to preserve its privacy identity.
if ! $gui || [ ! -x "$app/Contents/MacOS/Yuliu" ]; then
  if [ ! -x .venv/bin/python ]; then
    python3 -m venv .venv
  fi
  if ! .venv/bin/python -c "import PyInstaller, yuliu.app" 2>/dev/null; then
    echo "[语流] 正在补齐本地环境依赖…"
    .venv/bin/python -m ensurepip --upgrade
    .venv/bin/python -m pip install -e . "pyinstaller>=6.10"
  fi
  if ! $gui; then
    exec .venv/bin/python -m yuliu "$@"
  fi
  echo "[语流] 正在构建独立应用，首次构建需要一些时间…"
  .venv/bin/python -m PyInstaller --noconfirm packaging/yuliu_macos.spec
fi
# Launch Services, not Terminal, must own the GUI and permission prompts.
if [ "$#" -eq 0 ]; then
  exec /usr/bin/open "$app"
fi
exec /usr/bin/open "$app" --args "$@"
