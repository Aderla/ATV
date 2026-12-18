#!/bin/bash
# ATV 启动器（macOS）：双击运行
# Apple 芯片优先使用随附的 Python 3.12 + Tk 8.6，避免系统 Tk 8.5 在新版 macOS 上无法绘制界面。
cd "$(dirname "$0")" || exit 1
ROOT="$(pwd)"

unset PYTHONHOME PYTHONPATH TCL_LIBRARY TK_LIBRARY
export PYTHONNOUSERSITE=1
export PYTHONDONTWRITEBYTECODE=1

PYTHON=""
BUNDLED="$ROOT/runtime/python-macos-arm64/bin/python3"

if [ "$(uname -m)" = "arm64" ] && [ -x "$BUNDLED" ]; then
  if "$BUNDLED" -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) and tkinter.TkVersion >= 8.6 else 1)' >/dev/null 2>&1; then
    PYTHON="$BUNDLED"
  fi
fi

if [ -z "$PYTHON" ]; then
  for candidate in python3 /opt/homebrew/bin/python3 /usr/local/bin/python3 /usr/bin/python3; do
    if command -v "$candidate" >/dev/null 2>&1; then
      if "$candidate" -c 'import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) and tkinter.TkVersion >= 8.6 else 1)' >/dev/null 2>&1; then
        PYTHON="$candidate"
        break
      fi
    fi
  done
fi

if [ -z "$PYTHON" ]; then
  osascript -e 'display dialog "没有找到可用的 Python 3 + Tk 8.6。\n\nApple 芯片版本应使用目录内 runtime/python-macos-arm64；\nIntel Mac 请从 python.org 安装 Python 3.10 或更高版本（自带 Tk 8.6）。\n\n如果随附的 runtime 目录缺失，请重新解压完整的 ATV 文件夹。" buttons {"打开下载页", "关闭"} default button "打开下载页" with title "ATV"'
  if [ $? -eq 0 ]; then
    open "https://www.python.org/downloads/macos/"
  fi
  exit 1
fi

exec "$PYTHON" -B -u atv_launcher.py
