"""图片文件夹合成视频（幻灯片）。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, FloatField,
    Section, TaskSpec, ValidationError, add_audio_encode, add_video_encode,
    build_task,
)
from ..util import ensure_dir, list_media, unique_path
from ..widgets import AUDIO_FILETYPES
from .common import (
    FIT_CHOICES, faststart, fit_filter, out_dir_field, resolution_field,
    resolution_size, video_fields,
)


class ImageToVideoFeature(Feature):
    id = "image_to_video"
    name = "图片合成视频"
    summary = "把图片文件夹做成幻灯片视频"
    group = "画面"
    order = 150
    notes = ("按文件名自然顺序（1、2、10…）把图片合成视频，支持不同尺寸的图片。"
             "若需要“每首音频配一张封面图”，请使用左侧“额外功能”里的批量合成。")

    fields = [
        Section("输入"),
        FileField("folder", "图片文件夹", mode="dir", required=True),
        BoolField("recursive", "包含子文件夹", False),
        Section("视频"),
        FloatField("per_image", "每张图片显示时长（秒）", 3.0, 0.1, 600.0),
        ChoiceField("fps", "输出帧率", [("24", "24 fps"), ("25", "25 fps"),
                                          ("30", "30 fps"), ("60", "60 fps")], "30"),
        resolution_field(),
        ChoiceField("fit", "画面适配", FIT_CHOICES, "pad"),
        FileField("audio", "背景音乐（可选）", mode="open", filetypes=AUDIO_FILETYPES,
                  help="勾选循环时音乐会自动循环到图片结束。"),
        BoolField("loop_audio", "背景音乐循环到图片结束", True),
    ] + video_fields(crf=20, codec="h264", allow_copy=False) + [out_dir_field()]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        folder = str(values.get("folder") or "")
        if not Path(folder).is_dir():
            return "请选择存在的图片文件夹"
        if not list_media(folder, bool(values.get("recursive")), ["image"]):
            return "文件夹中没有找到图片"
        audio = str(values.get("audio") or "").strip()
        if audio and not Path(audio).is_file():
            return "背景音乐文件不存在"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        folder = str(values.get("folder") or "")
        images = list_media(folder, bool(values.get("recursive")), ["image"])
        if not images:
            raise ValidationError("文件夹中没有找到图片")
        per_image = float(values.get("per_image") or 3.0)
        fps = str(values.get("fps") or "30")
        size = resolution_size(values)
        fit = str(values.get("fit") or "pad")
        audio = str(values.get("audio") or "").strip()
        loop_audio = bool(values.get("loop_audio"))
        total = per_image * len(images)
        base = Path(folder)
        if not str(values.get("out_dir") or "").strip():
            out_dir = str(base.parent)
        else:
            out_dir = ctx.out_dir(str(values.get("out_dir")), folder)
        ensure_dir(out_dir)
        out = str(unique_path(Path(out_dir) / f"{base.name}.mp4"))

        args: List[str] = []
        for image in images:
            args += ["-loop", "1", "-framerate", fps, "-t", f"{per_image:.3f}",
                     "-i", image]
        audio_index = len(images)
        if audio:
            args += (["-stream_loop", "-1"] if loop_audio else []) + ["-i", audio]

        parts: List[str] = []
        for i in range(len(images)):
            if size:
                chain = fit_filter(size[0], size[1], fit)
            else:
                chain = "scale=trunc(iw/2)*2:trunc(ih/2)*2,setsar=1"
            parts.append(f"[{i}:v]{chain},fps={fps},format=yuv420p[v{i}]")
        concat_inputs = "".join(f"[v{i}]" for i in range(len(images)))
        filter_complex = (";".join(parts) + ";" + concat_inputs +
                          f"concat=n={len(images)}:v=1:a=0[vout]")
        args += ["-filter_complex", filter_complex, "-map", "[vout]"]
        add_video_encode(args, str(values.get("vcodec") or "h264"),
                         int(values.get("crf") or 20),
                         str(values.get("preset") or "medium"))
        if values.get("vcodec") == "h264":
            args += ["-tune", "stillimage"]
        if audio:
            args += ["-map", f"{audio_index}:a:0"]
            add_audio_encode(args, "aac", "192k")
            if loop_audio:
                args += ["-t", f"{total:.3f}"]
            else:
                ainfo = ctx.probe(audio)
                if ainfo.ok and ainfo.duration:
                    total = min(total, ainfo.duration)
                args += ["-shortest", "-t", f"{total:.3f}"]
        else:
            args += ["-an", "-t", f"{total:.3f}"]
        args += faststart("mp4")
        return [build_task(args, out, f"图片幻灯片 · {len(images)} 张",
                           duration=total)]
