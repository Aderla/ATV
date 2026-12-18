@echo off
chcp 65001 >nul
setlocal EnableExtensions
cd /d "%~dp0"
set "PYTHONDONTWRITEBYTECODE=1"

set "PY="
where py >nul 2>nul
if not errorlevel 1 set "PY=py -3"
if not defined PY (
  where python >nul 2>nul
  if not errorlevel 1 set "PY=python"
)
if not defined PY goto :nopython

%PY% -c "import sys, tkinter; sys.exit(0 if sys.version_info >= (3, 8) and tkinter.TkVersion >= 8.6 else 1)" >nul 2>nul
if errorlevel 1 goto :notk

where pyw >nul 2>nul
if not errorlevel 1 (
  start "" pyw -3 atv_launcher.py
  exit /b 0
)
where pythonw >nul 2>nul
if not errorlevel 1 (
  start "" pythonw atv_launcher.py
  exit /b 0
)
%PY% -u atv_launcher.py
if errorlevel 1 pause
exit /b 0

:nopython
echo.
echo 未找到 Python 3。
echo 请先安装 Python 3.10 或更高版本（安装时勾选 "Add Python to PATH" 和 "tcl/tk"）。
echo 下载地址：https://www.python.org/downloads/windows/
echo.
pause
exit /b 1

:notk
echo.
echo 当前 Python 缺少 tkinter，或 Tk 版本低于 8.6，无法启动 ATV。
echo 请安装 python.org 的完整版 Python 3.10 或更高版本（自带 Tk 8.6，不要使用 Microsoft Store 版）。
echo.
pause
exit /b 1
