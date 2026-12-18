"""音视频合并 / 替换音轨。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, Section, TaskSpec,
    ValidationError, add_audio_encode, build_task,
)
from ..util import ensure_dir, unique_path
from ..widgets import AUDIO_FILETYPES, VIDEO_FILETYPES


class MuxFeature(Feature):
    id = "mux"
    name = "音视频合并"
    summary = "给视频换一条音轨或追加音轨"
    group = "常用"
    order = 60
    notes = "常用于给无声视频配乐、替换视频原声。视频流会直接复制，不损失画质。"

    fields = [
        Section("输入"),
        FileField("video", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  required=True),
        FileField("audio", "音频文件", mode="open", filetypes=AUDIO_FILETYPES,
                  required=True),
        Section("合并方式"),
        ChoiceField("mode", "处理方式", [
            ("replace", "替换原音轨"),
            ("add", "保留原音轨并追加新音轨"),
        ], "replace"),
        ChoiceField("container", "封装格式", [
            ("mp4", "MP4"), ("mkv", "MKV"), ("mov", "MOV"),
        ], "mp4"),
        ChoiceField("acodec", "新音轨编码", [
            ("aac", "AAC（推荐）"),
            ("mp3", "MP3"),
            ("copy", "不重编码（直接复制）"),
        ], "aac"),
        ChoiceField("abitrate", "音频码率", [
            ("128k", "128 kbps"), ("192k", "192 kbps（推荐）"),
            ("256k", "256 kbps"), ("320k", "320 kbps"),
        ], "192k"),
        BoolField("shortest", "以较短的一方为准（避免末尾黑屏）", True),
        FileField("out_dir", "输出文件夹", mode="dir",
                  help="留空则输出到视频文件旁边。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        for key, label in (("video", "视频"), ("audio", "音频")):
            if not Path(str(values.get(key) or "")).is_file():
                return f"请选择存在的{label}文件"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        video = str(values.get("video") or "")
        audio = str(values.get("audio") or "")
        container = str(values.get("container") or "mp4")
        mode = str(values.get("mode") or "replace")
        acodec = str(values.get("acodec") or "aac")
        abitrate = str(values.get("abitrate") or "192k")
        vinfo = ctx.probe(video)
        ainfo = ctx.probe(audio)
        if vinfo.ok and not vinfo.has_video:
            raise ValidationError("所选视频文件中没有视频流")
        if ainfo.ok and not ainfo.has_audio:
            raise ValidationError("所选音频文件中没有音频流")
        args: List[str] = ["-i", video, "-i", audio, "-map", "0:v:0"]
        original_has_audio = bool(vinfo.ok and vinfo.has_audio)
        if mode == "add" and original_has_audio:
            args += ["-map", "0:a?", "-map", "1:a:0", "-c:v", "copy"]
            if acodec == "copy":
                args += ["-c:a", "copy"]
            else:
                args += ["-c:a:0", "copy"]
                args += ["-c:a:1", "aac" if acodec == "aac" else "libmp3lame",
                         "-b:a:1", abitrate]
        else:
            args += ["-map", "1:a:0", "-c:v", "copy"]
            add_audio_encode(args, acodec, abitrate)
        if values.get("shortest"):
            args += ["-shortest"]
        if container in ("mp4", "mov"):
            args += ["-movflags", "+faststart"]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), video)
        ensure_dir(out_dir)
        out = str(unique_path(Path(out_dir) / f"{Path(video).stem}_muxed.{container}"))
        duration = None
        if vinfo.ok and vinfo.duration:
            duration = vinfo.duration
        if values.get("shortest") and ainfo.ok and ainfo.duration:
            duration = min(duration or ainfo.duration, ainfo.duration)
        return [build_task(args, out, Path(video).name, duration=duration)]
