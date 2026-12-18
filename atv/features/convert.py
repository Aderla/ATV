"""视频格式转换。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, Section,
    TaskSpec, add_audio_encode, add_video_encode, build_task,
)
from ..widgets import VIDEO_FILETYPES
from .common import (
    FPS_CHOICES, audio_fields, claim_output, faststart, fit_filter, fps_value,
    out_dir_field, plan_output, resolution_field, resolution_size, title_for,
    validate_inputs, video_fields,
)


class ConvertFeature(Feature):
    id = "convert"
    name = "格式转换"
    summary = "视频换封装 / 转码，支持批量"
    group = "常用"
    order = 10
    notes = "把一个或多个视频转换为 MP4、MKV、MOV、WebM 等格式；批量时输出文件名与源文件相同。"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("输出格式"),
        ChoiceField("container", "封装格式", [
            ("mp4", "MP4（最通用）"),
            ("mkv", "MKV（兼容各种编码）"),
            ("mov", "MOV（苹果生态）"),
            ("webm", "WebM（网页）"),
            ("avi", "AVI（老旧设备）"),
        ], "mp4"),
    ] + video_fields(crf=23, codec="h264") + [
        resolution_field(),
        ChoiceField("fps", "帧率", FPS_CHOICES, "source"),
    ] + audio_fields(codec="aac", bitrate="192k") + [
        BoolField("faststart", "为 MP4/MOV 启用 faststart（网页秒开）", True),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        error = validate_inputs(list(values.get("inputs") or []))
        if error:
            return error
        if str(values.get("vcodec")) == "copy" and (
                resolution_size(values) or fps_value(values)):
            return "“不重编码”时无法修改分辨率或帧率，请改用 H.264/H.265"
        if str(values.get("container")) == "webm":
            if str(values.get("vcodec")) == "h264":
                return "WebM 不支持 H.264，请选择 VP9 或 MKV/MP4 容器"
            if str(values.get("acodec")) not in ("opus", "none", "copy"):
                return "WebM 容器建议使用 Opus 音频（或选择“不要音轨”）"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        container = str(values.get("container") or "mp4")
        vcodec = str(values.get("vcodec") or "h264")
        acodec = str(values.get("acodec") or "aac")
        size = resolution_size(values)
        fps = fps_value(values)
        crf = int(values.get("crf") or 23)
        preset = str(values.get("preset") or "medium")
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            args: List[str] = ["-i", src, "-map", "0:v:0", "-map", "0:a?"]
            if vcodec == "copy":
                args += ["-c:v", "copy"]
            else:
                vf: List[str] = []
                if size:
                    vf.append(fit_filter(size[0], size[1], "pad"))
                if fps:
                    vf.append(f"fps={fps}")
                if vf:
                    args += ["-vf", ",".join(vf)]
                add_video_encode(args, vcodec, crf, preset)
            add_audio_encode(args, acodec, str(values.get("abitrate") or "192k"))
            args += faststart(container)
            out = claim_output(plan_output(src, out_dir, "", container), used)
            tasks.append(build_task(
                args, out, title_for(i, len(inputs), src),
                duration=info.duration if info.ok else None,
            ))
        return tasks
