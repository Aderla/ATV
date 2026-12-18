"""内置功能共用的字段与滤镜构造函数。"""
from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from ..api import (
    AUDIO_CODEC_CHOICES, PRESET_CHOICES, VIDEO_CODECS_SIMPLE, ChoiceField,
    FeatureContext, FileField, IntField, Section, TaskSpec, build_task,
    claim_output, human_duration, output_for, parse_timecode, safe_stem,
)
from ..util import ensure_dir, is_audio_file, is_video_file, unique_path

RESOLUTION_CHOICES = [
    ("source", "保持原始尺寸"),
    ("1920x1080", "1080p · 1920×1080"),
    ("1280x720", "720p · 1280×720"),
    ("854x480", "480p · 854×480"),
    ("1080x1920", "竖屏 · 1080×1920"),
    ("720x1280", "竖屏 · 720×1280"),
    ("1080x1080", "方形 · 1080×1080"),
]

FIT_CHOICES = [
    ("crop", "等比填满并裁剪（无黑边）"),
    ("pad", "等比缩放并加黑边"),
    ("stretch", "拉伸到目标尺寸"),
]

FPS_CHOICES = [
    ("source", "保持原始帧率"),
    ("24", "24 fps"),
    ("25", "25 fps"),
    ("30", "30 fps"),
    ("60", "60 fps"),
]

BITRATE_CHOICES = [
    ("96k", "96 kbps"),
    ("128k", "128 kbps"),
    ("160k", "160 kbps"),
    ("192k", "192 kbps（推荐）"),
    ("256k", "256 kbps"),
    ("320k", "320 kbps"),
]


def out_dir_field() -> FileField:
    return FileField("out_dir", "输出文件夹", mode="dir",
                     help="留空时：若设置里有默认输出目录则用之，否则输出到源文件旁边。")


def video_fields(crf: int = 23, codec: str = "h264",
                 allow_copy: bool = True, section: bool = True) -> List[Any]:
    codecs = list(VIDEO_CODECS_SIMPLE)
    if not allow_copy:
        codecs = [c for c in codecs if c[0] != "copy"]
    fields: List[Any] = []
    if section:
        fields.append(Section("视频编码"))
    fields += [
        ChoiceField("vcodec", "视频编码", codecs, codec,
                    help="H.264 兼容性最好；H.265 体积更小但部分旧设备不支持。"),
        IntField("crf", "质量 CRF", crf, 0, 51,
                 help="0-51，数字越小画质越好、体积越大。常用 18（高）~28（小）。"),
        ChoiceField("preset", "编码速度", PRESET_CHOICES, "medium"),
    ]
    return fields


def audio_fields(codec: str = "aac", bitrate: str = "192k",
                 allow_copy: bool = True, allow_none: bool = True,
                 section: bool = True) -> List[Any]:
    choices = [c for c in AUDIO_CODEC_CHOICES
               if (allow_copy or c[0] != "copy") and (allow_none or c[0] != "none")]
    fields: List[Any] = []
    if section:
        fields.append(Section("音频编码"))
    fields += [
        ChoiceField("acodec", "音频编码", choices, codec),
        ChoiceField("abitrate", "音频码率", BITRATE_CHOICES, bitrate,
                    help="选择“不重编码”时会忽略此项。"),
    ]
    return fields


def resolution_field(key: str = "resolution", label: str = "分辨率") -> ChoiceField:
    return ChoiceField(key, label, RESOLUTION_CHOICES, "source",
                       help="保持原始尺寸可避免不必要的重缩放。")


def resolution_size(values: Dict[str, Any], key: str = "resolution") -> Optional[Tuple[int, int]]:
    value = str(values.get(key) or "source")
    if value == "source" or "x" not in value:
        return None
    try:
        w, h = value.split("x", 1)
        return int(w), int(h)
    except Exception:
        return None


def fit_filter(width: int, height: int, mode: str = "crop",
               color: str = "black") -> str:
    width = max(2, int(width))
    height = max(2, int(height))
    if width % 2:
        width -= 1
    if height % 2:
        height -= 1
    if mode == "stretch":
        return f"scale={width}:{height},setsar=1"
    if mode == "pad":
        return (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color={color},setsar=1")
    return (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
            f"crop={width}:{height},setsar=1")


def fps_value(values: Dict[str, Any], key: str = "fps") -> Optional[str]:
    value = str(values.get(key) or "source")
    return None if value in ("source", "") else value


def concat_escape(path: str) -> str:
    p = Path(path).as_posix().replace("'", "'\\''")
    return p


def concat_list_content(paths: List[str]) -> str:
    return "\n".join("file '{}'".format(concat_escape(p)) for p in paths) + "\n"


def source_container(path: str, fallback: str = "mp4") -> str:
    ext = Path(path).suffix.lower().lstrip(".")
    return ext if ext in {"mp4", "mkv", "mov", "webm", "avi", "flv", "ts"} else fallback


def plan_output(path: str, out_dir: str, suffix: str, ext: str) -> str:
    ensure_dir(out_dir)
    ext = ext if ext.startswith(".") else "." + ext
    target = Path(out_dir) / f"{Path(path).stem}{suffix}{ext}"
    return str(unique_path(target))



def duration_of(ctx: FeatureContext, path: str) -> Optional[float]:
    info = ctx.probe(path)
    return info.duration if info.ok else None


def title_for(index: int, total: int, path: str) -> str:
    if total <= 1:
        return Path(path).name
    return f"{index + 1}/{total} · {Path(path).name}"


def map_audio_optional(args: List[str]) -> List[str]:
    args += ["-map", "0:a?"]
    return args


def faststart(container: str) -> List[str]:
    if container.lower() in ("mp4", "mov", "m4v"):
        return ["-movflags", "+faststart"]
    return []


def validate_inputs(paths: List[str], kinds: Tuple[str, ...] = ("video",)) -> Optional[str]:
    if not paths:
        return "请选择输入文件"
    for p in paths:
        if not os.path.isfile(p):
            return f"文件不存在：{p}"
        ext = Path(p).suffix.lower()
        if "video" in kinds and ext in {".mp3", ".wav", ".flac", ".m4a", ".aac", ".ogg", ".opus"}:
            return f"这不是视频文件：{Path(p).name}"
    return None
