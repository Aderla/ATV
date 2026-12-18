"""裁剪视频片段。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, Section,
    TaskSpec, TextField, ValidationError, add_audio_encode, add_video_encode,
    build_task, ffmpeg_time, parse_timecode,
)
from ..util import ensure_dir, unique_path
from ..widgets import VIDEO_FILETYPES
from .common import audio_fields, faststart, video_fields


class TrimFeature(Feature):
    id = "trim"
    name = "裁剪片段"
    summary = "截取视频中的一段时间"
    group = "常用"
    order = 30
    notes = "默认精确重编码，切点准确；勾选“快速裁剪”可直接复制音视频流，几乎瞬间完成，但切点会对齐到关键帧。"

    fields = [
        Section("输入"),
        FileField("input", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  required=True),
        Section("时间范围"),
        TextField("start", "开始时间", "0",
                  help="支持 0、90、1:30、00:01:30.5 等写法。"),
        ChoiceField("range_mode", "结束方式", [
            ("duration", "指定持续时长"),
            ("end", "指定结束时间"),
        ], "duration"),
        TextField("end", "结束时间 / 时长", "10",
                  help="例：结束时间 00:02:00，或持续 30 秒。"),
        BoolField("copy", "快速裁剪（不重编码）", False),
    ] + video_fields(crf=20, codec="h264") + audio_fields(
        codec="aac", bitrate="192k", allow_copy=False) + [
        Section("输出"),
        FileField("output", "输出文件", mode="save",
                  filetypes=[("MP4 视频", "*.mp4"), ("MKV 视频", "*.mkv"),
                             ("所有文件", "*.*")],
                  help="留空则自动命名到源文件旁边。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        src = str(values.get("input") or "")
        if not Path(src).is_file():
            return "请选择存在的视频文件"
        try:
            start = parse_timecode(values.get("start")) or 0.0
            end_value = parse_timecode(values.get("end")) or 0.0
        except ValueError as exc:
            return str(exc)
        if values.get("range_mode") == "end":
            if end_value <= start:
                return "结束时间必须晚于开始时间"
        elif end_value <= 0:
            return "持续时长必须大于 0"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        src = str(values.get("input") or "")
        start = parse_timecode(values.get("start")) or 0.0
        end_value = parse_timecode(values.get("end")) or 0.0
        duration = end_value - start if values.get("range_mode") == "end" else end_value
        if duration <= 0:
            raise ValidationError("裁剪时长必须大于 0")
        info = ctx.probe(src)
        source_duration = info.duration if info.ok else None
        if source_duration:
            if start >= source_duration:
                raise ValidationError("开始时间超出了视频总时长")
            duration = min(duration, max(0.1, source_duration - start))
        args: List[str] = ["-ss", ffmpeg_time(start), "-i", src, "-t", ffmpeg_time(duration)]
        if values.get("copy"):
            args += ["-map", "0", "-c", "copy", "-avoid_negative_ts", "make_zero"]
            ext = Path(src).suffix.lower().lstrip(".") or "mp4"
        else:
            args += ["-map", "0:v:0", "-map", "0:a?"]
            add_video_encode(args, str(values.get("vcodec") or "h264"),
                             int(values.get("crf") or 20),
                             str(values.get("preset") or "medium"))
            add_audio_encode(args, str(values.get("acodec") or "aac"),
                             str(values.get("abitrate") or "192k"))
            args += faststart("mp4")
            ext = "mp4"
        output = str(values.get("output") or "").strip()
        if not output:
            out_dir = ctx.out_dir("", src)
            ensure_dir(out_dir)
            output = str(unique_path(Path(out_dir) / f"{Path(src).stem}_cut.{ext}"))
        return [build_task(args, output, Path(src).name, duration=duration)]
