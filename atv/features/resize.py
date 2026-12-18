"""缩放、裁剪、旋转、翻转画面。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, IntField, Section,
    TaskSpec, TextField, add_audio_encode, add_video_encode, build_task,
)
from ..widgets import VIDEO_FILETYPES
from .common import (
    FIT_CHOICES, audio_fields, claim_output, faststart, fit_filter,
    out_dir_field, plan_output, title_for, video_fields,
)


class ResizeFeature(Feature):
    id = "resize"
    name = "画面调整"
    summary = "缩放、裁剪、旋转、翻转"
    group = "画面"
    order = 100
    notes = "一次只做一种画面操作，处理多个文件时使用同一组参数。"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("操作"),
        ChoiceField("mode", "操作类型", [
            ("scale", "缩放到指定尺寸"),
            ("pad", "保持比例并加黑边"),
            ("crop", "裁剪画面"),
            ("rotate", "旋转 / 翻转"),
        ], "scale"),
        IntField("width", "宽度", 1920, 16, 16384, help="像素；会自动调整为偶数。"),
        IntField("height", "高度", 1080, 16, 16384),
        ChoiceField("fit", "缩放方式", FIT_CHOICES, "pad"),
        IntField("crop_w", "裁剪宽度", 1080, 16, 16384),
        IntField("crop_h", "裁剪高度", 1080, 16, 16384),
        TextField("crop_x", "裁剪起点 X", "(iw-ow)/2",
                  help="可填数字或表达式，默认水平居中。"),
        TextField("crop_y", "裁剪起点 Y", "(ih-oh)/2",
                  help="可填数字或表达式，默认垂直居中。"),
        ChoiceField("rotate", "旋转 / 翻转", [
            ("none", "不旋转"),
            ("90", "顺时针 90°"),
            ("180", "旋转 180°"),
            ("270", "逆时针 90°"),
            ("hflip", "水平翻转（镜像）"),
            ("vflip", "垂直翻转"),
        ], "none"),
    ] + video_fields(crf=20, codec="h264", allow_copy=False) + audio_fields(
        codec="aac", bitrate="192k", allow_copy=True)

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
        mode = str(values.get("mode") or "scale")
        width = int(values.get("width") or 1920)
        height = int(values.get("height") or 1080)
        vf: List[str] = []
        if mode == "scale":
            vf.append(fit_filter(width, height, str(values.get("fit") or "pad")))
        elif mode == "pad":
            vf.append(fit_filter(width, height, "pad"))
        elif mode == "crop":
            cw = max(2, int(values.get("crop_w") or 1080) // 2 * 2)
            ch = max(2, int(values.get("crop_h") or 1080) // 2 * 2)
            x = str(values.get("crop_x") or "(iw-ow)/2").strip() or "(iw-ow)/2"
            y = str(values.get("crop_y") or "(ih-oh)/2").strip() or "(ih-oh)/2"
            vf.append(f"crop={cw}:{ch}:{x}:{y},setsar=1")
        elif mode == "rotate":
            rot = str(values.get("rotate") or "none")
            mapping = {
                "90": "transpose=1", "180": "hflip,vflip",
                "270": "transpose=2", "hflip": "hflip", "vflip": "vflip",
            }
            if rot in mapping:
                vf.append(mapping[rot])
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            args: List[str] = ["-i", src, "-map", "0:v:0", "-map", "0:a?"]
            if vf:
                args += ["-vf", ",".join(vf)]
            add_video_encode(args, str(values.get("vcodec") or "h264"),
                             int(values.get("crf") or 20),
                             str(values.get("preset") or "medium"))
            add_audio_encode(args, str(values.get("acodec") or "aac"),
                             str(values.get("abitrate") or "192k"))
            args += faststart("mp4")
            out = claim_output(plan_output(src, out_dir, "_edit", "mp4"), used)
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=info.duration if info.ok else None))
        return tasks
