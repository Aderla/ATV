"""字幕烧录 / 封装。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, IntField, Section, TaskSpec,
    add_audio_encode, add_video_encode, build_task, escape_filter_path,
)
from ..util import ensure_dir, unique_path
from ..widgets import SUBTITLE_FILETYPES, VIDEO_FILETYPES
from .common import faststart, out_dir_field, video_fields


class SubtitleFeature(Feature):
    id = "subtitle"
    name = "字幕"
    summary = "把字幕烧进画面或封装进视频"
    group = "画面"
    order = 120
    notes = ("硬字幕会永久画在画面上，任何播放器都能看到；软字幕作为独立字幕轨封装，"
             "需要播放器支持，但可以开关。")

    fields = [
        Section("输入"),
        FileField("video", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  required=True),
        FileField("subtitle", "字幕文件", mode="open", filetypes=SUBTITLE_FILETYPES,
                  required=True),
        out_dir_field(),
        Section("处理方式"),
        ChoiceField("mode", "字幕方式", [
            ("hard", "硬字幕（烧录进画面）"),
            ("soft", "软字幕（封装字幕轨）"),
        ], "hard"),
        IntField("font_size", "硬字幕字号", 24, 8, 200,
                 help="仅硬字幕有效；对 ASS 字幕会覆盖其样式字号。"),
        ChoiceField("soft_container", "软字幕封装格式", [
            ("mkv", "MKV（字幕兼容性最好）"),
            ("mp4", "MP4（mov_text）"),
        ], "mkv"),
    ] + video_fields(crf=20, codec="h264", allow_copy=False)

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        if not Path(str(values.get("video") or "")).is_file():
            return "请选择存在的视频文件"
        if not Path(str(values.get("subtitle") or "")).is_file():
            return "请选择存在的字幕文件"
        if Path(str(values.get("subtitle"))).suffix.lower() not in (".srt", ".ass", ".ssa", ".vtt"):
            return "仅支持 SRT / ASS / SSA / VTT 字幕"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        video = str(values.get("video") or "")
        subtitle = str(values.get("subtitle") or "")
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), video)
        info = ctx.probe(video)
        mode = str(values.get("mode") or "hard")
        if mode == "soft":
            container = str(values.get("soft_container") or "mkv")
            args = ["-i", video, "-i", subtitle, "-map", "0", "-map", "1:0",
                    "-c", "copy"]
            if container == "mp4":
                args += ["-c:s", "mov_text", "-movflags", "+faststart"]
            else:
                args += ["-c:s", "copy"]
            args += ["-metadata:s:s:0", "language=chi"]
            ensure_dir(out_dir)
            out = str(unique_path(Path(out_dir) / f"{Path(video).stem}_sub.{container}"))
            return [build_task(args, out, Path(video).name,
                               duration=info.duration if info.ok else None)]

        size = int(values.get("font_size") or 24)
        vf = f"subtitles=filename={escape_filter_path(subtitle)}"
        if size:
            vf += f":force_style='FontSize={size}'"
        args = ["-i", video, "-map", "0:v:0", "-map", "0:a?",
                "-vf", vf]
        add_video_encode(args, str(values.get("vcodec") or "h264"),
                         int(values.get("crf") or 20),
                         str(values.get("preset") or "medium"))
        add_audio_encode(args, "aac", "192k")
        args += faststart("mp4")
        ensure_dir(out_dir)
        out = str(unique_path(Path(out_dir) / f"{Path(video).stem}_sub.mp4"))
        return [build_task(args, out, Path(video).name,
                           duration=info.duration if info.ok else None)]
