"""ATV 扩展 API。

插件作者只需要导入本模块中的 Field / Feature / TaskSpec 等类型：

    from atv.api import Feature, FileField, TextField, ChoiceField, TaskSpec

然后在 plugins/ 目录中创建 .py 文件，暴露 FEATURES = [MyFeature()]，重启
（或在界面中点击“重新加载扩展”）即可出现在“额外功能”列表中。

API_VERSION 会在加载时校验，保证后续版本兼容。
"""
from __future__ import annotations

import math
import os
import re
import time
import uuid
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Dict, Iterable, List, Optional, Sequence

from .ffmpeg import MediaInfo, probe
from .util import (
    API_VERSION, app_dir, ensure_dir, ffmpeg_time, human_duration, human_size,
    is_audio_file, is_image_file, is_video_file, list_media, natural_key,
    output_for, parse_timecode, quote_cmd, safe_stem, temp_dir, unique_path,
)

__all__ = [
    "API_VERSION", "Field", "TextField", "IntField", "FloatField", "BoolField",
    "ChoiceField", "FileField", "TextAreaField", "Section", "TaskSpec",
    "Feature", "FeatureContext", "ValidationError", "VIDEO_CODEC_CHOICES",
    "AUDIO_CODEC_CHOICES", "add_video_encode", "add_audio_encode",
    "build_task", "build_python_task", "TaskCancelled", "resolve_out_dir",
    "claim_output", "escape_filter_path",
    "atempo_chain", "probe", "parse_timecode", "ffmpeg_time", "human_duration",
    "human_size", "output_for", "unique_path", "safe_stem", "list_media",
    "natural_key", "is_video_file", "is_audio_file", "is_image_file", "ensure_dir",
]


class ValidationError(ValueError):
    """参数不合法，界面会直接显示 message。"""


class TaskCancelled(Exception):
    """Python 文件操作任务被用户取消时抛出。"""


# --------------------------------------------------------------------------
# 表单字段（声明式 UI）
# --------------------------------------------------------------------------

class Field:
    kind = "text"

    def __init__(self, key: str, label: str, default: Any = "",
                 help: str = "", required: bool = False, width: int = 0,
                 enabled: bool = True) -> None:
        self.key = key
        self.label = label
        self.default = default
        self.help = help
        self.required = required
        self.width = width
        self.enabled = enabled


class TextField(Field):
    kind = "text"

    def __init__(self, key: str, label: str, default: str = "", help: str = "",
                 required: bool = False, placeholder: str = "", width: int = 0) -> None:
        super().__init__(key, label, default, help, required, width)
        self.placeholder = placeholder


class IntField(Field):
    kind = "int"

    def __init__(self, key: str, label: str, default: int = 0, min: int = 0,
                 max: int = 100, help: str = "", required: bool = False,
                 width: int = 0) -> None:
        super().__init__(key, label, default, help, required, width)
        self.min = min
        self.max = max


class FloatField(Field):
    kind = "float"

    def __init__(self, key: str, label: str, default: float = 0.0,
                 min: float = 0.0, max: float = 100.0, step: float = 0.1,
                 help: str = "", required: bool = False, width: int = 0) -> None:
        super().__init__(key, label, default, help, required, width)
        self.min = min
        self.max = max
        self.step = step


class BoolField(Field):
    kind = "bool"

    def __init__(self, key: str, label: str, default: bool = False,
                 help: str = "") -> None:
        super().__init__(key, label, default, help, False)


class ChoiceField(Field):
    kind = "choice"

    def __init__(self, key: str, label: str, choices: Sequence[Any],
                 default: Any = None, help: str = "", editable: bool = False,
                 width: int = 0) -> None:
        self.choices = list(choices)
        if default is None and self.choices:
            first = self.choices[0]
            default = first[0] if isinstance(first, (tuple, list)) else first
        super().__init__(key, label, default, help, False, width)
        self.editable = editable

    def labels(self) -> List[str]:
        out = []
        for c in self.choices:
            out.append(str(c[1]) if isinstance(c, (tuple, list)) else str(c))
        return out

    def values(self) -> List[str]:
        return [str(c[0]) if isinstance(c, (tuple, list)) else str(c)
                for c in self.choices]

    def label_for(self, value: Any) -> str:
        for c in self.choices:
            if isinstance(c, (tuple, list)):
                if str(c[0]) == str(value):
                    return str(c[1])
            elif str(c) == str(value):
                return str(c)
        return str(value)


class FileField(Field):
    kind = "file"

    def __init__(self, key: str, label: str, mode: str = "open",
                 filetypes: Optional[Sequence[tuple]] = None, multiple: bool = False,
                 help: str = "", required: bool = False,
                 placeholder: str = "") -> None:
        assert mode in ("open", "save", "dir")
        super().__init__(key, label, [] if multiple else "", help, required)
        self.mode = mode
        self.filetypes = list(filetypes) if filetypes else None
        self.multiple = multiple
        self.placeholder = placeholder


class TextAreaField(Field):
    kind = "textarea"

    def __init__(self, key: str, label: str, default: str = "", help: str = "",
                 height: int = 4, required: bool = False,
                 placeholder: str = "") -> None:
        super().__init__(key, label, default, help, required)
        self.height = height
        self.placeholder = placeholder


class Section:
    """表单分组标题（不是输入项）。"""

    def __init__(self, title: str, help: str = "") -> None:
        self.title = title
        self.help = help


# --------------------------------------------------------------------------
# 任务
# --------------------------------------------------------------------------

@dataclass
class TaskSpec:
    """一条 ffmpeg 任务。

    args      : 传给 ffmpeg 的参数（不含 ffmpeg 可执行文件本身）
    output    : 预期输出文件（用于“打开输出目录”）；可以是目录
    duration  : 预期输出时长（秒），用于整体进度条
    writes    : 运行前需要写入的临时文件 {路径: 内容}，运行后自动删除
    auto_output: 为 True 时自动把 output 追加到命令末尾（自定义命令可关闭）
    """
    args: List[str]
    output: Optional[str] = None
    title: str = ""
    duration: Optional[float] = None
    writes: Dict[str, str] = field(default_factory=dict)
    meta: Dict[str, Any] = field(default_factory=dict)
    auto_output: bool = True
    cleanup_on_failure: bool = True
    # 可选：非 FFmpeg 的 Python 文件操作。签名见 build_python_task()。
    action: Optional[Callable[..., None]] = None
    preview: str = ""

    def full_args(self) -> List[str]:
        args = [str(a) for a in self.args]
        if self.auto_output and self.output and (not args or args[-1] != self.output):
            args.append(self.output)
        return args

    def command(self, ffmpeg: str = "ffmpeg") -> List[str]:
        if self.action is not None:
            return [self.preview or f"[ATV 文件操作] {self.title}"]
        return [ffmpeg, "-hide_banner", "-y", *self.full_args()]


def build_task(args: Sequence[str], output: Optional[str] = None,
               title: str = "", duration: Optional[float] = None,
               writes: Optional[Dict[str, str]] = None,
               auto_output: bool = True,
               cleanup_on_failure: bool = True) -> TaskSpec:
    return TaskSpec(args=[str(a) for a in args], output=output, title=title,
                    duration=duration, writes=writes or {},
                    auto_output=auto_output,
                    cleanup_on_failure=cleanup_on_failure)


def build_python_task(action: Callable[..., None], output: Optional[str] = None,
                      title: str = "", preview: str = "",
                      duration: Optional[float] = None,
                      cleanup_on_failure: bool = True) -> TaskSpec:
    """创建一个由 Python 代码执行的任务（非 FFmpeg）。

    action(task, progress, log, is_cancelled) 中：
      progress(fraction: float, message: str = "")
      log(message: str)
      is_cancelled() -> bool
    取消时请抛出 TaskCancelled，让主程序清理未完成的输出文件。
    """
    return TaskSpec(args=[], output=output, title=title, duration=duration,
                    auto_output=False, cleanup_on_failure=cleanup_on_failure,
                    action=action, preview=preview)


# --------------------------------------------------------------------------
# 运行上下文
# --------------------------------------------------------------------------

@dataclass
class FeatureContext:
    ffmpeg: str
    ffprobe: str = ""
    settings: Dict[str, Any] = field(default_factory=dict)
    root: Path = field(default_factory=app_dir)
    logger: Callable[[str], None] = lambda message: None

    @property
    def default_output_dir(self) -> str:
        return str(self.settings.get("default_output_dir") or "")

    def probe(self, path: str) -> MediaInfo:
        return probe(path, self.ffprobe, self.ffmpeg)

    def log(self, message: str) -> None:
        try:
            self.logger(message)
        except Exception:
            pass

    def temp_path(self, name: str = "task", suffix: str = "") -> str:
        token = uuid.uuid4().hex[:8]
        filename = f"{safe_stem(name)}_{token}{suffix}"
        return str(temp_dir() / filename)

    def out_dir(self, chosen: str, source: Optional[str] = None) -> str:
        chosen = (chosen or "").strip()
        if chosen:
            return str(ensure_dir(Path(chosen).expanduser()))
        if self.default_output_dir:
            return str(ensure_dir(Path(self.default_output_dir).expanduser()))
        if source:
            return str(Path(source).expanduser().parent)
        return str(ensure_dir(Path.home() / "Movies" / "ATV"))

    def duration(self, path: str) -> Optional[float]:
        info = self.probe(path)
        return info.duration if info.ok else None


# --------------------------------------------------------------------------
# 功能基类
# --------------------------------------------------------------------------

class Feature:
    id: str = ""
    name: str = ""
    summary: str = ""
    category: str = "basic"       # basic / extra
    group: str = "常用"            # 侧边栏分组
    order: int = 100
    version: str = "1.0"
    author: str = ""
    notes: str = ""               # 显示在页面顶部
    fields: Sequence[Any] = ()

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        """返回错误字符串，或 None。基类只检查必填项。"""
        for f in self.fields:
            if not isinstance(f, Field) or not f.required:
                continue
            value = values.get(f.key)
            if value is None or (isinstance(value, str) and not value.strip()) \
                    or (isinstance(value, (list, tuple)) and not value):
                return f"请填写“{f.label}”"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        raise NotImplementedError

    def defaults(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        for f in self.fields:
            if isinstance(f, Field):
                out[f.key] = list(f.default) if isinstance(f.default, list) else f.default
        return out

    def on_activate(self, ctx: FeatureContext) -> None:
        """页面被打开时调用（可选）。"""


# --------------------------------------------------------------------------
# 编码参数辅助
# --------------------------------------------------------------------------

VIDEO_CODEC_CHOICES = [
    ("h264", "H.264 / AVC（兼容性最好）"),
    ("h265", "H.265 / HEVC（体积更小）"),
    ("vp9", "VP9（WebM）"),
    ("prores", "ProRes（剪辑中间格式）"),
    ("copy", "不重编码（直接复制）"),
]

VIDEO_CODECS_SIMPLE = [
    ("h264", "H.264 / AVC（兼容性最好）"),
    ("h265", "H.265 / HEVC（体积更小）"),
    ("copy", "不重编码（直接复制）"),
]

AUDIO_CODEC_CHOICES = [
    ("aac", "AAC（推荐，MP4/MKV）"),
    ("mp3", "MP3"),
    ("opus", "Opus（WebM/MKV）"),
    ("flac", "FLAC（无损）"),
    ("pcm_s16le", "WAV / PCM（无损）"),
    ("copy", "不重编码（直接复制）"),
    ("none", "不要音轨"),
]

PRESET_CHOICES = [
    ("ultrafast", "ultrafast（最快，体积大）"),
    ("superfast", "superfast"),
    ("veryfast", "veryfast"),
    ("faster", "faster"),
    ("fast", "fast"),
    ("medium", "medium（推荐）"),
    ("slow", "slow（更小）"),
    ("slower", "slower"),
    ("veryslow", "veryslow（最慢）"),
]


def add_video_encode(args: List[str], codec: str, crf: int = 23,
                     preset: str = "medium", pix_fmt: str = "yuv420p",
                     tag_hvc1: bool = True) -> List[str]:
    codec = (codec or "h264").lower()
    if codec == "copy":
        args += ["-c:v", "copy"]
        return args
    if codec == "h265":
        args += ["-c:v", "libx265", "-preset", preset or "medium",
                 "-crf", str(int(crf)), "-pix_fmt", pix_fmt]
        if tag_hvc1:
            args += ["-tag:v", "hvc1"]
    elif codec == "vp9":
        args += ["-c:v", "libvpx-vp9", "-crf", str(int(crf)), "-b:v", "0",
                 "-row-mt", "1"]
    elif codec == "prores":
        args += ["-c:v", "prores_ks", "-profile:v", "3", "-pix_fmt", "yuv422p10le"]
    elif codec in ("h264_nvenc", "hevc_nvenc"):
        args += ["-c:v", codec, "-cq", str(int(crf)), "-preset", "p5"]
    else:
        args += ["-c:v", "libx264", "-preset", preset or "medium",
                 "-crf", str(int(crf)), "-pix_fmt", pix_fmt]
    return args


def add_audio_encode(args: List[str], codec: str, bitrate: str = "192k",
                     channels: str = "", sample_rate: str = "") -> List[str]:
    codec = (codec or "aac").lower()
    if codec == "none":
        args.append("-an")
        return args
    if codec == "copy":
        args += ["-c:a", "copy"]
        return args
    if codec == "flac":
        args += ["-c:a", "flac"]
    elif codec == "pcm_s16le":
        args += ["-c:a", "pcm_s16le"]
    elif codec == "mp3":
        args += ["-c:a", "libmp3lame", "-b:a", bitrate or "192k"]
    elif codec == "opus":
        args += ["-c:a", "libopus", "-b:a", bitrate or "160k"]
    else:
        args += ["-c:a", "aac", "-b:a", bitrate or "192k"]
    if channels:
        args += ["-ac", str(channels)]
    if sample_rate:
        args += ["-ar", str(sample_rate)]
    return args


def escape_filter_path(path: str) -> str:
    """把路径转义为可以安全嵌入 filtergraph 的字符串。"""
    p = str(path)
    if os.name == "nt":
        # Windows 下统一使用正斜杠，避免反斜杠与滤镜转义冲突
        p = p.replace("\\", "/")
    p = p.replace("\\", "\\\\").replace(":", "\\:")
    p = p.replace("'", "\\'").replace("[", "\\[").replace("]", "\\]")
    p = p.replace(",", "\\,").replace(";", "\\;")
    return "'" + p + "'"


def atempo_chain(speed: float) -> str:
    speed = max(0.01, float(speed))
    factors: List[float] = []
    while speed < 0.5 - 1e-9:
        factors.append(0.5)
        speed /= 0.5
    while speed > 2.0 + 1e-9:
        factors.append(2.0)
        speed /= 2.0
    factors.append(speed)
    return ",".join(f"atempo={f:.6f}".rstrip("0").rstrip(".") for f in factors)


def resolve_out_dir(ctx: FeatureContext, values: Dict[str, Any],
                    source: Optional[str] = None, key: str = "out_dir") -> str:
    return ctx.out_dir(str(values.get(key) or ""), source)


def claim_output(path: str, used: set) -> str:
    """在一批任务内预留输出路径，避免同名源文件互相覆盖。"""
    first = Path(path)
    candidate = first
    index = 2
    while str(candidate) in used or candidate.exists():
        candidate = first.with_name(f"{first.stem} ({index}){first.suffix}")
        index += 1
    used.add(str(candidate))
    return str(candidate)



def _even(n: int) -> int:
    return int(n) if int(n) % 2 == 0 else max(2, int(n) - 1)
