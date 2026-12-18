# 内置组件

`bin/` 中按“平台-架构”放置 FFmpeg 可执行文件，程序启动时自动选择：

| 目录 | 平台 | 文件 | 版本 |
| --- | --- | --- | --- |
| `macos-arm64/` | macOS 11+，Apple 芯片 | `ffmpeg` | 8.0 |
| `macos-x86_64/` | macOS 10.13+，Intel | `ffmpeg` | 8.0 |
| `windows-x86_64/` | Windows 10/11 64 位 | `ffmpeg.exe` | 8.0.x |

程序查找顺序：

1. 设置中指定的 `ffmpeg_path`；
2. 环境变量 `ATV_FFMPEG`；
3. `bin/<当前平台>/ffmpeg`；
4. `bin/ffmpeg`；
5. 系统 `PATH` 中的 `ffmpeg`。

## 其他平台

Linux 等没有内置，可运行：

```bash
python3 tools/fetch_ffmpeg.py
```

脚本会从 npm 静态构建镜像下载到 `bin/<平台>/`，并写入 `SOURCE.txt`。
也可以自行下载 FFmpeg 静态构建，按上表命名后放入对应目录。

## 验证

```bash
# macOS
./bin/macos-arm64/ffmpeg -version

# Windows（在 ATV 目录）
bin\windows-x86_64\ffmpeg.exe -version
```

## 完整性

`manifest.json` 记录了内置二进制的大小、SHA-256 和来源。重新分发或替换组件时
请同步更新该文件。

## 许可

内置 FFmpeg 为 GPL 授权的静态构建，包含 libx264、libx265、libass 等组件。
详见项目根目录 `THIRD_PARTY.md`。FFmpeg 源码与许可：

- <https://ffmpeg.org/>
- <https://ffmpeg.org/legal.html>

本工具只调用 FFmpeg 命令行，不修改 FFmpeg 本身。
