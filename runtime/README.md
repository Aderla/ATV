# 便携 Python 运行时（Apple 芯片）

`python-macos-arm64/` 是为 ATV 准备的便携 Python，和程序放在同一个文件夹里，
不写入系统 Python，也不依赖 Homebrew、pyenv 或 Xcode 命令行工具。

| 组件 | 版本 | 说明 |
| --- | --- | --- |
| Python | 3.12.16 | conda-forge 构建，可整体移动 |
| Tcl/Tk | 8.6.13 | Aqua 版本，界面渲染正常 |
| 平台 | macOS arm64 | Apple 芯片（M1/M2/M3/M4…） |

## 为什么内置

macOS 自带的 `/usr/bin/python3` 是 Python 3.9 + **Tk 8.5.9**（2010 年）。
在新版 macOS 上，Tk 8.5 可能只绘制窗口背景和滚动条，控件不可见。
ATV 启动器会优先使用这里的 Python 3.12 + Tk 8.6；Tk 版本低于 8.6 时会拒绝启动
并提示，避免出现空白窗口。

## 使用

一般不需要手动调用。`启动 ATV (macOS).command` 会自动执行：

```bash
runtime/python-macos-arm64/bin/python3 atv_launcher.py
```

也可以手动验证：

```bash
runtime/python-macos-arm64/bin/python3 -c \
  "import tkinter; print(tkinter.TkVersion, tkinter.Tcl().eval('info patchlevel'))"
```

应输出 `8.6 8.6.13`（或更高）。

## 目录来源

- 基础环境由 [conda-forge](https://conda-forge.org/) 的 `python=3.12`、`tk=8.6.13`
  及依赖包创建；
- 已整体复制进 ATV，运行时不需要 conda / micromamba；
- 包清单与来源记录在 `conda-meta/` 中；
- 目录可以整体移动，`sys.prefix` 会跟随可执行文件位置变化。

## 许可

- Python：Python Software Foundation License；
- Tcl/Tk：BSD 风格许可；
- OpenSSL：Apache License 2.0；
- 其他依赖（bzip2、readline、ncurses、sqlite、libffi、zlib、xz 等）遵循各自许可，
  详见 `conda-meta/` 中每个包的 `info/licenses` 或 `info/about.json`。

这些组件仅用于运行 ATV，不修改系统环境。

## 注意

- 这是 **arm64** 运行时，不能在 Intel Mac 上运行；Intel 请安装 python.org 的
  Python 3.10+（Tk 8.6）。
- 不要删除 `bin/python3`、`lib/libtcl8.6.dylib`、`lib/libtk8.6.dylib` 或
  `lib/python3.12/tkinter/`，否则界面无法启动。
- 如需安装第三方 Python 包，可以使用目录内的 `bin/pip`，但 ATV 本身不依赖任何
  第三方 pip 包。
