"""视频变速（慢动作 / 快放）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, FloatField,
    Section, TaskSpec, ValidationError, add_audio_encode, add_video_encode,
    atempo_chain, build_task,
)
from ..widgets import VIDEO_FILETYPES
from .common import (BITRATE_CHOICES, claim_output, faststart, out_dir_field,
                     plan_output, title_for, video_fields)


class SpeedFeature(Feature):
    id = "speed"
    name = "视频变速"
    summary = "慢动作 / 快放，可保持音调"
    group = "音频"
    order = 210
    notes = "0.5 表示半速慢放，2 表示两倍速。保持音调会使用 atempo，声音不会变成“花栗鼠”。"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("速度"),
        FloatField("speed", "速度倍率", 0.5, 0.1, 10.0,
                   help="小于 1 变慢，大于 1 变快。"),
        BoolField("keep_pitch", "保持音调（推荐）", True),
        ChoiceField("abitrate", "音频码率", BITRATE_CHOICES, "192k"),
    ] + video_fields(crf=20, codec="h264", allow_copy=False)

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        for p in values.get("inputs") or []:
            if not Path(p).is_file():
                return f"文件不存在：{p}"
        if float(values.get("speed") or 1) <= 0:
            return "速度必须大于 0"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        speed = float(values.get("speed") or 1.0)
        keep_pitch = bool(values.get("keep_pitch"))
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            if info.ok and not info.has_video:
                raise ValidationError(f"“{Path(src).name}”不是视频文件")
            args: List[str] = ["-i", src, "-map", "0:v:0"]
            has_audio = info.ok and info.has_audio
            if has_audio:
                args += ["-map", "0:a?"]
            args += ["-vf", f"setpts=PTS/{speed:g}"]
            if info.ok and info.fps:
                args += ["-r", f"{info.fps:g}"]
            if has_audio:
                if keep_pitch:
                    args += ["-af", atempo_chain(speed)]
                else:
                    sample_rate = info.sample_rate or 48000
                    args += ["-af", f"asetrate={int(sample_rate * speed)},aresample={sample_rate}"]
            else:
                args += ["-an"]
            add_video_encode(args, str(values.get("vcodec") or "h264"),
                             int(values.get("crf") or 20),
                             str(values.get("preset") or "medium"))
            if has_audio:
                add_audio_encode(args, "aac", str(values.get("abitrate") or "192k"))
            args += faststart("mp4")
            out = claim_output(plan_output(src, out_dir, "_speed", "mp4"), used)
            duration = (info.duration / speed) if info.ok and info.duration else None
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=duration))
        return tasks
