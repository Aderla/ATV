"""从视频中提取音频，或转换音频格式。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, Section, TaskSpec,
    ValidationError, add_audio_encode, build_task,
)
from ..util import ensure_dir, unique_path
from ..widgets import AUDIO_FILETYPES
from .common import BITRATE_CHOICES, claim_output, out_dir_field, title_for

AUDIO_FORMATS = [
    ("mp3", "MP3（通用）"),
    ("m4a", "M4A / AAC（推荐）"),
    ("aac", "AAC 原始流（.aac）"),
    ("wav", "WAV（无损，体积大）"),
    ("flac", "FLAC（无损压缩）"),
    ("opus", "Opus（体积小）"),
    ("copy", "原样复制（不重编码）"),
]

_CODEC_BY_FORMAT = {
    "mp3": "mp3",
    "m4a": "aac",
    "aac": "aac",
    "wav": "pcm_s16le",
    "flac": "flac",
    "opus": "opus",
}


class ExtractAudioFeature(Feature):
    id = "extract_audio"
    name = "提取音频"
    summary = "从视频/音频中导出音轨"
    group = "常用"
    order = 50
    notes = "从视频里提取音轨，也可以把音频转换成其他格式。批量时输出文件名与源文件相同。"

    fields = [
        Section("输入"),
        FileField("inputs", "媒体文件", mode="open", multiple=True, required=True,
                  filetypes=[("视频或音频", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v "
                                           "*.flv *.wmv *.ts *.mpg *.mpeg "
                                           "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus"),
                             ("所有文件", "*.*")]),
        out_dir_field(),
        Section("输出音频"),
        ChoiceField("format", "音频格式", AUDIO_FORMATS, "m4a"),
        ChoiceField("abitrate", "音频码率", BITRATE_CHOICES, "192k"),
        ChoiceField("sample_rate", "采样率", [
            ("source", "保持原始"),
            ("44100", "44100 Hz"),
            ("48000", "48000 Hz"),
        ], "source"),
        ChoiceField("channels", "声道", [
            ("source", "保持原始"),
            ("2", "立体声"),
            ("1", "单声道"),
        ], "source"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        for p in values.get("inputs") or []:
            if not Path(p).is_file():
                return f"文件不存在：{p}"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        fmt = str(values.get("format") or "m4a")
        bitrate = str(values.get("abitrate") or "192k")
        sample_rate = "" if values.get("sample_rate") == "source" else str(values.get("sample_rate"))
        channels = "" if values.get("channels") == "source" else str(values.get("channels"))
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            if info.ok and not info.has_audio:
                raise ValidationError(f"“{Path(src).name}”中没有音频流")
            args: List[str] = ["-i", src, "-vn", "-map", "0:a:0"]
            if fmt == "copy":
                args += ["-c:a", "copy"]
                ext = {"aac": "m4a", "mp3": "mp3", "opus": "opus",
                       "flac": "flac", "vorbis": "ogg",
                       "pcm_s16le": "wav", "pcm_s24le": "wav",
                       "pcm_f32le": "wav"}.get(info.acodec, "mka")
            else:
                codec = _CODEC_BY_FORMAT.get(fmt, "aac")
                add_audio_encode(args, codec, bitrate, channels, sample_rate)
                ext = fmt
            ensure_dir(out_dir)
            out = claim_output(
                str(unique_path(Path(out_dir) / f"{Path(src).stem}.{ext}")), used)
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=info.duration if info.ok else None))
        return tasks
