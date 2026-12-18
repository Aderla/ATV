# ATV 额外功能开发说明

ATV 的“额外功能”列表由 `plugins/` 目录中的 Python 文件动态加载。
新增功能不需要修改主程序，也不会影响内置功能。

- 文件名以 `_` 开头的文件会被忽略（例如 `_template.py`）；
- 每个 `.py` 文件通过模块级 `FEATURES = [...]` 或 `get_features()` 暴露一个或多个
  `Feature` 实例；
- 加载失败时，侧边栏会显示“N 个扩展加载失败”，点击可查看完整异常；
- 修改后点击界面左下角 **重新加载扩展** 即可生效。

---

## 最小插件

```python
from atv.api import Feature, FileField, Section, build_task, output_for

API_VERSION = 1


class MuteFeature(Feature):
    id = "extra_mute"              # 全局唯一
    name = "批量静音"
    summary = "删除视频音轨"
    category = "extra"             # 额外功能固定为 extra
    group = "额外功能"
    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", multiple=True, required=True),
        FileField("out_dir", "输出文件夹", mode="dir"),
    ]

    def build_tasks(self, ctx, values):
        tasks = []
        for src in values["inputs"]:
            out = output_for(src, values.get("out_dir", ""), "_mute", "mp4")
            tasks.append(build_task(
                ["-i", src, "-map", "0:v:0", "-c:v", "copy", "-an"],
                out, title=src, duration=ctx.duration(src),
            ))
        return tasks


FEATURES = [MuteFeature()]
```

---

## 表单字段

所有字段都在 `atv.api` 中。字段只负责生成界面，取值在 `build_tasks()` 的
`values` 字典里，类型已经转换好（`IntField` → `int`，`BoolField` → `bool`，
多文件 → `list[str]`）。

| 类型 | 主要参数 | 说明 |
| --- | --- | --- |
| `Section(title, help="")` | — | 分组标题，不是输入项 |
| `TextField(key, label, default="", help="")` | — | 单行文本 |
| `TextAreaField(key, label, default="", height=4)` | `height` | 多行文本，值是 `str` |
| `IntField(key, label, default, min, max)` | `min/max` | 整数 |
| `FloatField(key, label, default, min, max)` | `min/max` | 小数 |
| `BoolField(key, label, default=False)` | — | 勾选框 |
| `ChoiceField(key, label, choices, default)` | `choices` | 下拉框，值为内部值 |
| `FileField(key, label, mode="open", multiple=False, filetypes=None)` | `mode` | 文件/目录选择 |

`ChoiceField` 的 `choices` 推荐写成 `[("value", "显示文字"), ...]`。
`FileField.mode`：

- `"open"`：选择已有文件（`multiple=True` 时为多选列表）；
- `"save"`：另存为；
- `"dir"`：选择文件夹。

`filetypes` 使用 Tkinter 格式，例如：

```python
filetypes=[("视频", "*.mp4 *.mov *.mkv"), ("所有文件", "*.*")]
```

`required=True` 的字段会在 `Feature.validate()` 基类中被检查。

---

## Feature 基类

```python
class Feature:
    id: str                  # 全局唯一
    name: str                # 侧边栏显示名
    summary: str             # 副标题
    category = "extra"       # 额外功能固定为 extra
    group = "额外功能"
    order = 100              # 越小越靠前
    notes = ""               # 页面顶部说明
    fields = []              # 字段列表

    def validate(self, values) -> Optional[str]:
        """返回错误文字；None 表示通过。"""

    def build_tasks(self, ctx, values) -> list[TaskSpec]:
        """返回任务列表；可以返回空列表。"""

    def on_activate(self, ctx) -> None:
        """插件加载时调用，可选。"""
```

`values` 中只会包含 `fields` 里声明过的键。不要假设用户已经填了可选字段。

---

## 运行上下文 FeatureContext

`build_tasks(ctx, values)` 里的 `ctx` 提供：

| 成员 | 说明 |
| --- | --- |
| `ctx.ffmpeg` | 当前 FFmpeg 可执行文件路径 |
| `ctx.ffprobe` | ffprobe 路径，可能为空 |
| `ctx.probe(path)` | 返回 `MediaInfo`，失败不抛异常，用 `.ok` 判断 |
| `ctx.duration(path)` | 时长（秒）或 `None` |
| `ctx.out_dir(chosen, source)` | 计算输出目录：用户选择 → 设置默认 → 源文件旁 |
| `ctx.temp_path(name, suffix)` | 生成临时文件路径（不会创建文件） |
| `ctx.settings` | 程序设置字典 |
| `ctx.log(message)` | 写入运行日志 |

`MediaInfo` 常用属性：`ok`、`duration`、`has_video`、`has_audio`、`width`、`height`、
`fps`、`vcodec`、`acodec`、`sample_rate`、`channels`、`size`、`error`。

---

## TaskSpec 与执行

```python
@dataclass
class TaskSpec:
    args: list[str]          # 传给 ffmpeg 的参数（不含 ffmpeg 本身）
    output: str | None       # 输出文件/目录，用于定位结果
    title: str               # 进度中显示的任务名
    duration: float | None   # 预期时长，用于进度条
    writes: dict[str, str]   # 运行前写入的临时文件 {路径: 内容}
    auto_output: bool = True # 自动把 output 追加到 args 末尾
    cleanup_on_failure: bool = True  # 失败时删除未完成的 output
    action: callable | None  # 非 FFmpeg 的 Python 文件操作
    preview: str             # action 任务在命令预览中显示的文字
```

`build_task(args, output=None, title="", duration=None, writes=None)` 是便捷构造器，
用于普通 FFmpeg 任务。

- 如果 `args` 的最后一项已经是 `output`，不会重复追加；
- 自定义命令可设置 `auto_output=False`，自己把输出路径写进参数；
- 输出是目录（例如抽帧）时，设置 `auto_output=False`，并把 `output` 设为目录，
  这样“打开输出目录”按钮能正确定位；
- `writes` 中的临时文件由主程序在任务开始前写入、结束（成功或失败）后删除。

任务会**顺序执行**；单个任务失败不会中断后续任务，最后会汇总成功/失败数量。
取消时正在运行的 ffmpeg 会被终止，未完成的输出文件会被删除。

### Python 文件操作任务

有些补丁不是调用 FFmpeg，而是直接处理文件（例如 MP4 急救）。使用
`build_python_task()`：

```python
from atv.api import TaskCancelled, build_python_task


def action(task, progress, log, is_cancelled):
    log("开始处理")
    for i in range(10):
        if is_cancelled():
            raise TaskCancelled()
        # ... 写文件 ...
        progress((i + 1) / 10, f"处理中 {i + 1}/10")
    log("完成")


return [build_python_task(
    action,
    output="/path/to/out.mp4",
    title="我的文件任务",
    preview="[ATV 文件操作] 我的文件任务",
)]
```

- `progress(fraction, message="")`：`fraction` 为 0~1，会映射到整条进度条；
  `message` 会显示在进度文字位置。
- `log(message)`：写入运行日志。
- `is_cancelled()`：用户点击“停止”后返回 `True`。
- 取消时抛出 `TaskCancelled`；主程序会删除未完成的 `output` 文件。
- 异常会被捕获并显示在日志中，同样会清理输出。
- `preview` 用于底部“命令预览”，因为这类任务没有 FFmpeg 命令。
- 示例实现见 `plugins/mp4_rescue.py`。

---

## 常用辅助函数

```python
from atv.api import (
    add_video_encode,   # 追加 -c:v libx264 -crf ... 等
    add_audio_encode,   # 追加 -c:a aac -b:a ... 等
    output_for,         # 自动避让重名：源目录/输出目录 + 后缀 + 扩展名
    claim_output,       # 批量任务内预留输出路径，避免互相覆盖
    unique_path,        # 若存在则追加 (2)
    ensure_dir,
    list_media,         # 扫描文件夹中的音视频/图片
    human_duration,
)
```

`add_video_encode(args, codec, crf=23, preset="medium")` 支持 `h264`、`h265`、
`vp9`、`prores`、`copy`。
`add_audio_encode(args, codec, bitrate="192k")` 支持 `aac`、`mp3`、`opus`、
`flac`、`pcm_s16le`、`copy`、`none`。

---

## 批量任务示例

“音频 + 图片 → 批量视频”是完整示例，见 `plugins/audio_image_batch.py`：

- 扫描文件夹或手动多选；
- 为每首音频创建一个 `TaskSpec`；
- 用 `ctx.probe()` 读时长并传给进度条；
- 使用 `TaskSpec.output` 自动追加输出路径；
- 用 `skip_existing` 控制是否跳过已有文件。

MP4 急救是另一种示例：`plugins/mp4_rescue.py` 先用 Python 分析 MP4 box 结构，
再通过 `build_python_task()` 克隆/重建文件，并报告进度。

---

## 调试

1. 把插件文件放到 `plugins/`；
2. 点击侧边栏“重新加载扩展”；
3. 看底部“运行日志”和“命令预览”；
4. 加载失败会弹出异常堆栈，修正后再次刷新；
5. 也可以直接运行 `python3 tools/selftest.py` 检查 FFmpeg 环境。

插件代码在主进程中执行，拥有完整权限。只安装你信任的补丁。
