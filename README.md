# ATV · FFmpeg 工具箱

把 FFmpeg 的常用操作做成可视化界面：格式转换、压缩、裁剪、拼接、提取音频、音视频合并、
缩放裁剪旋转、水印、字幕、GIF、抽帧、图片幻灯片、音量/响度、变速，以及可扩展的
“额外功能”列表。

整个工具就是一个文件夹（约 330 MB）：

- 内置 **macOS（Apple 芯片 / Intel）** 与 **Windows 64 位** 的 FFmpeg 8.0；
- Apple 芯片额外内置 **便携 Python 3.12 + Tk 8.6**，无需安装 Python；
- 界面使用 Python 标准库 Tkinter，不需要 pip 安装任何依赖；
- 任务在后台线程运行，实时显示 FFmpeg 命令、进度、速度和日志；
- 额外功能通过 `plugins/` 目录中的补丁增加，界面里可即时“重新加载扩展”。

> 当前版本：**1.0.0** · 扩展 API：**v1**

![ATV 界面](docs/screenshot.png)

---

## 快速开始

### macOS（Apple 芯片，推荐）

1. 双击 `启动 ATV (macOS).command`。
2. 如果系统提示“无法打开，因为无法验证开发者”：右键该文件 →“打开”→“打开”。
3. **无需安装 Python**：自动使用随附的 `runtime/python-macos-arm64`
   （Python 3.12 + Tk 8.6），不会再出现系统 Python 3.9 / Tk 8.5 的空白界面问题。
4. 右上角状态变为“FFmpeg 8.0 已就绪”即可使用。

> 不要用终端里的 `python3 atv_launcher.py` 启动 Apple 芯片版本：
> 系统自带的 Python 3.9 使用 Tk 8.5，在新版 macOS 上可能只显示深色背景和滚动条。
> 请始终双击 `.command`，它会优先使用内置 Python。

### macOS（Intel）

1. 内置 Python 只适用于 Apple 芯片。Intel Mac 请安装
   [python.org](https://www.python.org/downloads/macos/) 的 Python 3.10 或更高版本
   （自带 Tk 8.6，不要使用只有 Tk 8.5 的系统 Python）。
2. 双击 `启动 ATV (macOS).command`；启动器会自动寻找可用的 Python 3 + Tk 8.6。
3. 如果提示找不到 Python，请确认安装的是 python.org 的完整版，而不是命令行工具自带的
   `/usr/bin/python3`。

### Windows 10 / 11（64 位）

1. 安装 Python 3.10 或更高版本：<https://www.python.org/downloads/windows/>
   - 安装时勾选 **Add Python to PATH**；
   - 保持 **tcl/tk and IDLE** 勾选（ATV 的界面依赖 Tk 8.6）。
2. 双击 `Start ATV (Windows).bat`。
3. 右上角显示 FFmpeg 版本后即可使用。

> Windows 版不需要安装 FFmpeg，`bin\windows-x86_64\ffmpeg.exe` 已内置。
> 如果双击后闪退，请先打开命令行在该目录运行 `Start ATV (Windows).bat` 查看提示，
> 或运行 `python tools\selftest.py` 做一次环境自检。
> 本次打包环境为 macOS，Windows 二进制未在实机运行；自检会用内置 FFmpeg 生成
> 一段测试视频，建议首次使用时执行。

### 第一次使用建议

1. 点击右上角 **设置**，确认 FFmpeg 路径与“默认输出目录”；
2. 在左侧选一个功能，填入文件；
3. 底部会实时显示将要执行的 FFmpeg 命令；
4. 点击 **开始执行**，完成后点 **打开输出目录**。

---

## 内置功能

| 分组 | 功能 | 说明 |
| --- | --- | --- |
| 常用 | 格式转换 | MP4 / MKV / MOV / WebM / AVI，批量，可只换封装或重编码 |
| 常用 | 视频压缩 | 按 CRF 画质或目标体积（MB）压缩，支持 H.264 / H.265 |
| 常用 | 裁剪片段 | 按开始时间 + 时长/结束时间截取，可快速复制或精确重编码 |
| 常用 | 拼接合并 | 多视频首尾拼接，快速模式或统一参数重编码 |
| 常用 | 提取音频 | 从视频导出 MP3 / M4A / AAC / WAV / FLAC / Opus，支持批量 |
| 常用 | 音视频合并 | 替换原音轨，或保留原音轨并追加新音轨 |
| 画面 | 画面调整 | 缩放、加黑边、裁剪、旋转 90°/180°/270°、水平/垂直翻转 |
| 画面 | 水印 | 文字水印或 PNG Logo 水印，九宫格位置、边距、透明度 |
| 画面 | 字幕 | 硬字幕烧录，或软字幕封装为 MKV / MP4 |
| 画面 | GIF 制作 | 截取片段转 GIF，可调帧率、宽度、抖动与循环 |
| 画面 | 视频抽帧 | 按秒、按帧、按间隔或单帧导出 JPG / PNG |
| 画面 | 图片合成视频 | 图片文件夹按自然顺序做幻灯片，可配背景音乐 |
| 音频 | 音频调整 | 音量 dB、EBU R128 响度标准化、采样率、声道、转格式 |
| 音频 | 视频变速 | 0.1×–10× 慢放/快放，可保持音调 |
| 工具 | 自定义命令 | 直接输入 FFmpeg 参数，支持 `{input}` / `{output}` 占位符 |

右上角的 **媒体信息** 可以查看任意音视频的时长、封装、编码、分辨率、帧率、
采样率、声道与码率。

---

## 额外功能（单独列表）

左侧边栏底部的 **额外功能** 与内置功能分开显示，顶部也有“额外功能 (N)”快捷入口。当前内置 2 个：

### 音频 + 图片 → 批量视频

把一批音频和同一张封面图，批量合成为一一对应的 MP4 视频，适合上传到视频网站。

使用步骤：

1. 打开“额外功能 → 音频 + 图片 → 批量视频”；
2. 选择音频来源：
   - **扫描文件夹**：自动找出文件夹内所有常见音频（可勾选包含子文件夹）；
   - **手动选择文件**：一次选多首；
3. 选择封面图片（JPG / PNG / WebP 等）；
4. 选择输出文件夹（留空则输出到每个音频旁边）；
5. 选择尺寸（横屏 1080p / 竖屏 1080×1920 / 方形等）、图片适配方式、帧率；
6. 需要的话设置文件名后缀、是否跳过已存在的文件；
7. 点击 **开始执行**。

默认输出规格（为上传兼容性优化）：

- 容器：MP4，`+faststart`（网页可边下边播）；
- 视频：H.264 / `yuv420p` / 30 fps / 可调 CRF；
- 音频：AAC 192 kbps / 48 kHz / 立体声；
- 时长与音频完全一致，画面为静态封面。

> 这只是本地生成视频，不会上传到任何网站。

### 额外功能 2：MP4 急救

专门处理 **下载/复制中断导致 MP4 尾部索引被截断** 的文件。典型报错：

```text
stream 1, contradictionary STSC and STCO
error reading header
Invalid data found when processing input
```

使用步骤：

1. 打开“额外功能 → MP4 急救”；
2. 选择损坏的 MP4；
3. 选择模式：
   - **只保留完整轨道，生成修复副本**：索引完整、数据完整的轨道会保留；损坏轨道被丢弃；
   - **只诊断，不写文件**：只分析结构和缺失字节数；
4. 设置输出文件夹和后缀（原文件不会被修改）；
5. 点击“开始执行”。

说明：

- 只支持 **moov 在文件末尾** 的普通 MP4（非 faststart、非分片 MP4）；
- 只能恢复索引完整的轨道。比如视频索引完整、音频索引被截断时，输出是 **无声视频**；
- 在 macOS 上优先使用 APFS 克隆（`cp -c`），复制 6 GB 文件通常只需几秒，且不会立即占用双倍空间；
- 其他平台会完整复制源文件，需要预留约等于源文件大小的磁盘空间；
- 修复后会解码 1 秒做验证（可关闭）。

后续增加额外功能：见下文“增加额外功能”。每个补丁是一个 `.py` 文件，不需要改主程序。

---

## 目录结构

```text
ATV/
├── 启动 ATV (macOS).command     # macOS 双击启动
├── Start ATV (Windows).bat      # Windows 双击启动
├── atv_launcher.py              # Python 入口（检查环境后启动 GUI）
├── runtime/
│   └── python-macos-arm64/      # 便携 Python 3.12 + Tk 8.6（Apple 芯片）
├── atv/                         # 主程序
│   ├── app.py                   # 主窗口、任务调度、设置/媒体信息
│   ├── api.py                   # ★ 扩展 API（字段、Feature、TaskSpec）
│   ├── ffmpeg.py                # FFmpeg 定位、媒体探测
│   ├── jobs.py                  # 后台任务、进度解析、取消
│   ├── widgets.py               # 表单、命令预览、日志等控件
│   ├── theme.py                 # 深色主题
│   └── features/                # 内置功能（每个功能一个模块）
├── plugins/
│   ├── audio_image_batch.py     # 额外功能 1
│   ├── mp4_rescue.py            # 额外功能 2：MP4 急救
│   ├── _template.py             # 额外功能模板（下划线开头，不自动加载）
│   └── README.md                # 扩展开发说明
├── bin/
│   ├── macos-arm64/ffmpeg       # 内置 macOS Apple 芯片 FFmpeg
│   ├── macos-x86_64/ffmpeg      # 内置 macOS Intel FFmpeg
│   ├── windows-x86_64/ffmpeg.exe
│   └── README.md
├── tools/
│   ├── fetch_ffmpeg.py          # 为 Linux 等平台下载 FFmpeg
│   └── selftest.py              # 无界面自检
├── docs/screenshot.png          # 界面截图
├── config.json                  # 首次运行后生成（可删除重置）
└── README.md
```

---

## 增加额外功能（补丁接口）

1. 复制 `plugins/_template.py` 为 `plugins/我的功能.py`；
2. 修改 `id`、`name`、`fields` 和 `build_tasks()`；
3. 在 ATV 左下角点击 **重新加载扩展**（或重启程序）；
4. 新功能会出现在“额外功能”列表中，自动获得表单、命令预览、进度和日志。

最小示例：

```python
from atv.api import Feature, FileField, TaskSpec, build_task, output_for

class MyFeature(Feature):
    id = "extra_my_feature"        # 全局唯一
    name = "我的功能"
    summary = "一句话说明"
    category = "extra"
    group = "额外功能"
    fields = [
        FileField("input", "输入文件", mode="open", required=True),
    ]

    def build_tasks(self, ctx, values):
        src = values["input"]
        out = output_for(src, "", "_out", "mp4")
        return [build_task(["-i", src, "-c", "copy"], out, "我的任务")]

FEATURES = [MyFeature()]
```

要点：

- 只依赖 `atv.api` 中的公开类型；`API_VERSION = 1`。
- `fields` 支持 `Section`、`FileField`、`TextField`、`TextAreaField`、`IntField`、
  `FloatField`、`BoolField`、`ChoiceField`。
- `build_tasks()` 返回 `TaskSpec` 列表；主程序会顺序执行，支持批量。
- `TaskSpec.args` 只写参数，`output` 会自动追加到命令末尾；如果参数里已经包含
  输出路径，设置 `auto_output=False`。
- 需要临时文件（如 concat 列表、drawtext 文本）时使用 `TaskSpec.writes`，
  运行结束会自动清理。
- 需要执行非 FFmpeg 的文件操作时，使用 `build_python_task()`；
- 插件是本地 Python 代码，拥有与 ATV 相同的权限；只加载你信任的补丁。

完整的字段说明、示例和调试方法见 [`plugins/README.md`](plugins/README.md)。

---

## 常见问题

**找不到 FFmpeg / Linux**

macOS 的 Apple 芯片与 Intel 版本都已内置，程序会按架构自动选择。
Linux 可以在终端运行：

```bash
python3 tools/fetch_ffmpeg.py
```

脚本会把对应平台的 FFmpeg 下载到 `bin/<平台>/`。

**macOS 提示“无法打开”或没有执行权限**

```bash
chmod +x "启动 ATV (macOS).command" \
         runtime/python-macos-arm64/bin/python3 \
         bin/macos-arm64/ffmpeg
```

然后右键 `.command` →“打开”。

**打开后只有深色背景和滚动条，没有界面**

这是系统 Python 3.9 / Tk 8.5 在新版 macOS 上的渲染问题（Tk 8.5 是 2010 年的版本）。
请确认：

- 双击的是 `启动 ATV (macOS).command`，不是直接运行 `python3 atv_launcher.py`；
- Apple 芯片的 `runtime/python-macos-arm64` 目录存在且可执行；
- Intel Mac / Windows 使用 python.org 的 Python 3.10+（Tk 8.6），不要用 Microsoft Store 版。

启动器会主动拒绝 Tk < 8.6，并弹出提示，避免进入空白界面。

**Windows 双击没有反应**

- 确认安装的是 python.org 的 64 位 Python（不是 Microsoft Store 版）；
- 打开命令行，在 ATV 目录运行 `Start ATV (Windows).bat`，查看错误；
- 运行 `python tools\selftest.py` 检查 FFmpeg 是否能工作。

**任务失败 / 输出文件被删除**

失败时 ATV 会删除没有写完的输出文件，避免留下损坏文件。请切到“运行日志”
查看 FFmpeg 的最后几行错误；常见原因是磁盘空间不足、路径没有写权限、
或输入文件本身损坏。

**转码很慢**

- H.265 比 H.264 慢很多；把“编码速度”改为 `veryfast` 或 `ultrafast`；
- 分辨率越高越慢；可以先压缩到 1080p/720p；
- “视频压缩 → 按体积”是单遍码率估算，速度与普通重编码相同。

**中文路径 / 文件名**

已做路径转义处理，支持中文、空格和常见符号。如果某个滤镜仍报错，试着把文件
放到较短的英文路径下再处理。

**我想修改默认输出位置**

右上角 **设置 → 默认输出目录**。各功能的“输出文件夹”留空时会使用它；
仍为空则输出到源文件旁边。

---

## 组件与许可

- **ATV 代码**：MIT License，见 `LICENSE`。
- **便携 Python**（Apple 芯片）：Python 3.12.16 + Tcl/Tk 8.6.13，来自 conda-forge，
  遵循 PSF License 与 Tcl/Tk 的 BSD 风格许可；详见 `runtime/README.md`。
- **FFmpeg**：内置的是 GPL 授权的静态构建，版权归 FFmpeg 项目及构建者所有。
  - macOS（Apple 芯片 / Intel）：FFmpeg 8.0，[osxexperts.net](https://www.osxexperts.net/) 构建；
  - Windows 64 位：FFmpeg 8.0.x 静态构建（GPL，含 libx264/libx265/libass 等），
    通过 npm 包 `@drbearzay/ffmpeg-win32-x64` 获取；
  - FFmpeg 源码：<https://ffmpeg.org/>，许可文本：<https://ffmpeg.org/legal.html>。
- 重新分发本文件夹时，请同时保留 `THIRD_PARTY.md` 与 FFmpeg 的 GPL 信息，
  并遵守 FFmpeg 及各编解码库的许可。

---

## Git 版本控制

ATV 目录本身就是一个 Git 仓库（默认分支 `main`）。`config.json`、`ATV.log`、
`ATV-error.log`、`__pycache__` 和 `.DS_Store` 已写入 `.gitignore`，不会被提交。

```bash
git status
git log --oneline -5
git diff
```

- `.gitattributes` 固定了换行：`.bat` 为 CRLF，`.command` / `.py` / `.md` 为 LF，
  二进制文件不做文本转换。
- FFmpeg 与 Apple 芯片便携 Python 运行时（约 334 MB）直接包含在初始提交中，
  仓库自包含；不依赖 Git LFS。
- 以后频繁更新 FFmpeg / Python 二进制时，建议改用 Git LFS 或把二进制放到
  Release 附件，避免仓库持续膨胀。
- 推送到远程仓库前，把仓库本地的提交身份改成自己的：

```bash
git config user.name "你的名字"
git config user.email "you@example.com"
git remote add origin <你的远程仓库地址>
git push -u origin main
```

> 仓库位于 iCloud Drive 目录下。在多台 Mac 上同时编辑同一份工作区可能导致
> `.git` 索引同时变化，建议只在单机操作，或先把仓库克隆到本地非同步目录再开发。

---

## 自检

```bash
python3 tools/selftest.py
```

会检查 FFmpeg 是否能执行，并用临时生成的图片和音频跑一次“音频 + 图片 → 视频”，
验证探测、任务执行和输出文件。Windows 使用 `python tools\selftest.py`。
