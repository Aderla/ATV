# 第三方组件与许可

ATV 自身代码使用 MIT License（见 `LICENSE`）。随附的可执行组件遵循其各自许可。

## FFmpeg

- 项目主页：<https://ffmpeg.org/>
- 许可说明：<https://ffmpeg.org/legal.html>
- 源码：<https://ffmpeg.org/download.html> / <https://git.ffmpeg.org/ffmpeg.git>

ATV 内置的 FFmpeg 是静态构建，包含多个第三方编解码库：

- libx264（GPL）
- libx265（GPL）
- libass / libfreetype / libharfbuzz / libfribidi（BSD 等）
- libvpx（BSD）、libaom（BSD）、libsvtav1（BSD）
- libmp3lame（LGPL）、libopus（BSD）、AAC（LGPL）
- 以及 FFmpeg 自身的 LGPL/GPL 代码

因此内置二进制整体按 **GPL** 分发。具体版本以各构建配置为准：

### macOS（Apple 芯片）

- 目录：`bin/macos-arm64/ffmpeg`
- 版本：FFmpeg 8.0，Mach-O 64-bit arm64 静态构建
- 构建来源：<https://www.osxexperts.net/>（经 npm 包
  `@drbearzay/ffmpeg-darwin-arm64@8.0.1` 分发）
- 配置包含 `--enable-gpl --enable-libx264 --enable-libx265 --enable-libass`
  等。

### macOS（Intel）

- 目录：`bin/macos-x86_64/ffmpeg`
- 版本：FFmpeg 8.0，Mach-O 64-bit x86_64 静态构建
- 构建来源：<https://www.osxexperts.net/>（经 npm 包
  `@drbearzay/ffmpeg-darwin-x64@8.0.1` 分发）

### Windows 64 位

- 目录：`bin/windows-x86_64/ffmpeg.exe`
- 版本：FFmpeg 8.0.x，PE32+ x86-64 静态构建
- 分发来源：npm 包 `@drbearzay/ffmpeg-win32-x64@8.0.1`
- 配置包含 `--enable-gpl --enable-version3 --enable-libx264 --enable-libx265
  --enable-libass --enable-libfreetype` 等，整体为 GPLv3。

> 重新分发 ATV 文件夹时，请保留本文件以及 FFmpeg 的许可与源码获取方式。
> 如果需要商用或闭源分发，请自行替换为符合你需求的 FFmpeg 构建（例如 LGPL
> 构建），并相应更新 `bin/` 与 `bin/manifest.json`。

## Python（Apple 芯片便携运行时）

`runtime/python-macos-arm64/` 内置一套可移动的 Python 与 Tk，供 Apple 芯片
Mac 直接运行，不依赖系统 Python：

- Python 3.12.16，Python Software Foundation License；
- Tcl/Tk 8.6.13，BSD 风格许可；
- OpenSSL 3.6.5，Apache License 2.0；
- 其他依赖（bzip2、readline、ncurses、sqlite、libffi、zlib、xz、tzdata 等）
  遵循各自许可。

来源与包清单：

- 构建渠道：[conda-forge](https://conda-forge.org/)
- 包元数据：`runtime/python-macos-arm64/conda-meta/`
- 该运行时只用于启动 ATV 界面，不修改系统 Python，也不要求安装 conda。

Intel Mac 与 Windows 使用用户自行安装的 Python 3.10+（Tk 8.6+），
遵循对应的 Python 与 Tcl/Tk 许可。

## Tcl/Tk

ATV 的界面使用 Python 标准库 Tkinter，底层为 Tcl/Tk（BSD 风格许可）。
Apple 芯片版本随附 Tk 8.6.13；其他平台使用 Python 自带的 Tk。

## npm 包

`bin/` 中的二进制通过 npm registry 获取，仅用于打包分发；ATV 运行时不依赖
Node.js 或 npm。各组件的构建来源与版本见 `bin/README.md` 和
`bin/manifest.json`。

## 免责声明

ATV 仅提供 FFmpeg 的图形化调用方式，不对用户处理的媒体内容、版权或输出结果
承担责任。请遵守当地法律与平台条款，仅处理你有权使用的文件。
