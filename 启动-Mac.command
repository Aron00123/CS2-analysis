#!/bin/bash
cd "$(dirname "$0")" || exit 1
ok() { "$1" -c 'import sys;sys.exit(0 if (3,11)<=sys.version_info[:2]<=(3,14) else 1)' >/dev/null 2>&1; }
PY=""
for v in 3.13 3.12 3.14 3.11; do
  for p in "/opt/homebrew/bin/python$v" "/usr/local/bin/python$v" "/Library/Frameworks/Python.framework/Versions/$v/bin/python$v" "$(command -v python$v 2>/dev/null)"; do
    if [ -n "$p" ] && [ -x "$p" ] && ok "$p"; then PY="$p"; break 2; fi
  done
done
if [ -z "$PY" ]; then for p in python3 python; do q="$(command -v $p 2>/dev/null)"; if [ -n "$q" ] && [ "$q" != "/usr/bin/python3" ] && ok "$q"; then PY="$q"; break; fi; done; fi
if [ -z "$PY" ] && command -v uv >/dev/null 2>&1; then uv python install 3.13 && PY="$(uv python find 3.13)"; fi
if [ -z "$PY" ]; then
  echo; echo "  这台电脑还没有 Python 3.11 到 3.14。"; echo "  马上打开 Python 官网，下载安装 3.13 后再双击一次本文件。"; echo
  open "https://www.python.org/downloads/macos/"; read -r -p "  按回车关闭"; exit 1
fi
"$PY" app/launch.py || read -r -p "  按回车关闭"
