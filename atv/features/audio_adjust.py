"""音量、响度与音频格式调整。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, FloatField,
    Section, TaskSpec, ValidationError, add_audio_encode, build_task,
)
from ..util import ensure_dir, unique_path
from ..widgets import AUDIO_FILETYPES
from .common import BITRATE_CHOICES, claim_output, out_dir_field, title_for

FORMAT_CODEC = {
    "mp3": "mp3", "m4a": "aac", "wav": "pcm_s16le",
    "flac": "flac", "opus": "opus",
}


class AudioAdjustFeature(Feature):
    id = "audio_adjust"
    name = "音频调整"
    summary = "音量、响度标准化、转格式"
    group = "音频"
    order = 200
    notes = "“响度标准化”使用 EBU R128，把不同来源的音频拉到接近的听感音量，适合播客和视频配乐。"

    fields = [
        Section("输入"),
        FileField("inputs", "音频文件", mode="open", filetypes=AUDIO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("音量"),
        FloatField("volume_db", "音量增益（dB）", 0.0, -60.0, 60.0,
                   help="0 表示不改变；+6 dB 约等于音量翻倍。"),
        BoolField("normalize", "响度标准化（EBU R128，-16 LUFS）", False),
        Section("输出"),
        ChoiceField("format", "音频格式", [
            ("mp3", "MP3"), ("m4a", "M4A / AAC"), ("wav", "WAV"),
            ("flac", "FLAC"), ("opus", "Opus"),
        ], "m4a"),
        ChoiceField("abitrate", "音频码率", BITRATE_CHOICES, "192k"),
        ChoiceField("sample_rate", "采样率", [
            ("source", "保持原始"), ("44100", "44100 Hz"), ("48000", "48000 Hz"),
        ], "source"),
        ChoiceField("channels", "声道", [
            ("source", "保持原始"), ("2", "立体声"), ("1", "单声道"),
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
        volume = float(values.get("volume_db") or 0)
        filters: List[str] = []
        if abs(volume) > 0.01:
            filters.append(f"volume={volume:.2f}dB")
        if values.get("normalize"):
            filters.append("loudnorm=I=-16:TP=-1.5:LRA=11")
        sample_rate = "" if values.get("sample_rate") == "source" else str(values.get("sample_rate"))
        channels = "" if values.get("channels") == "source" else str(values.get("channels"))
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            if info.ok and not info.has_audio:
                raise ValidationError(f"“{Path(src).name}”中没有音频流")
            args = ["-i", src, "-vn", "-map", "0:a:0"]
            if filters:
                args += ["-af", ",".join(filters)]
            rate = sample_rate
            if not rate and values.get("normalize"):
                # loudnorm 内部会重采样到 192 kHz，显式指定输出采样率避免文件异常膨胀
                rate = str(info.sample_rate or 48000)
            add_audio_encode(args, FORMAT_CODEC.get(fmt, "aac"),
                             str(values.get("abitrate") or "192k"),
                             channels, rate)
            ensure_dir(out_dir)
            out = claim_output(
                str(unique_path(Path(out_dir) / f"{Path(src).stem}.{fmt}")), used)
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=info.duration if info.ok else None))
        return tasks
