#!/usr/bin/env python3
"""ATV 启动入口。确保从任意工作目录启动都能找到 atv 包与资源。"""
from __future__ import annotations

import os
import sys
import traceback
from pathlib import Path

ROOT = Path(__file__).resolve().parent
os.chdir(ROOT)
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# pythonw 下 stdout/stderr 为 None：重定向到日志，避免 print/Tk 回调异常静默丢失
if sys.stdout is None or sys.stderr is None:
    try:
        _log = open(ROOT / "ATV.log", "a", encoding="utf-8", buffering=1)
        if sys.stdout is None:
            sys.stdout = _log
        if sys.stderr is None:
            sys.stderr = _log
    except Exception:
        pass
sys.path.insert(0, str(ROOT))


def _fail(message: str) -> None:
    try:
        stream = sys.stderr or sys.stdout
        if stream is not None:
            print(message, file=stream)
    except Exception:
        pass
    try:
        import tkinter as tk
        from tkinter import messagebox
        root = tk.Tk()
        root.withdraw()
        messagebox.showerror("ATV 无法启动", message)
        root.destroy()
    except Exception:
        pass


if sys.version_info < (3, 8):
    _fail("ATV 需要 Python 3.8 或更高版本。\n当前版本：%s" % sys.version.split()[0])
    raise SystemExit(1)

try:
    import tkinter
except Exception as exc:
    _fail("当前 Python 缺少 tkinter，无法显示图形界面。\n\n"
          "macOS：请双击“启动 ATV (macOS).command”使用内置 Python。\n"
          f"Windows：重新安装 Python 时勾选 tcl/tk。\n\n详细错误：{exc}")
    raise SystemExit(1)

if tkinter.TkVersion < 8.6:
    message = ("检测到旧版 Tk %s。新版 macOS 可能只显示空白窗口。\n\n"
               "请双击“启动 ATV (macOS).command”使用内置 Python 3.12 + Tk 8.6；\n"
               "或安装 python.org 的 Python 3.10 或更高版本。" % tkinter.TkVersion)
    if sys.platform == "darwin":
        try:
            import subprocess
            subprocess.run([
                "osascript", "-e",
                'display dialog "检测到旧版 Tk，界面可能无法显示。请双击 启动 ATV (macOS).command 使用内置 Python。" '
                'buttons {"好"} default button "好" with title "ATV"'
            ], timeout=20)
        except Exception:
            pass
    if sys.platform != "darwin":
        _fail(message)
    else:
        try:
            print(message, file=sys.stderr or sys.stdout)
        except Exception:
            pass
    raise SystemExit(1)

try:
    from atv.app import main
    main()
except Exception:
    detail = traceback.format_exc()
    try:
        with open(ROOT / "ATV-error.log", "w", encoding="utf-8") as fh:
            fh.write(detail)
    except Exception:
        pass
    _fail("ATV 启动失败，详细信息已写入 ATV-error.log。\n\n" + detail[-2000:])
    raise
