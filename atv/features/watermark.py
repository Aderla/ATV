"""图片 / 文字水印。"""
from __future__ import annotations

import os
import sys
from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, FloatField, IntField,
    Section, TaskSpec, TextField, add_audio_encode, add_video_encode,
    build_task, escape_filter_path,
)
from ..widgets import VIDEO_FILETYPES, IMAGE_FILETYPES
from .common import claim_output, faststart, out_dir_field, plan_output, title_for, video_fields


def default_font_file() -> str:
    candidates = []
    if os.name == "nt":
        candidates = [
            r"C:\Windows\Fonts\msyh.ttc",
            r"C:\Windows\Fonts\msyhbd.ttc",
            r"C:\Windows\Fonts\simhei.ttf",
            r"C:\Windows\Fonts\simsun.ttc",
            r"C:\Windows\Fonts\arial.ttf",
        ]
    elif sys.platform == "darwin":
        candidates = [
            "/System/Library/Fonts/PingFang.ttc",
            "/System/Library/Fonts/STHeiti Medium.ttc",
            "/System/Library/Fonts/Hiragino Sans GB.ttc",
            "/Library/Fonts/Arial Unicode.ttf",
        ]
    else:
        candidates = [
            "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
            "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
        ]
    for path in candidates:
        if os.path.isfile(path):
            return path.replace("\\", "/")
    return ""


def _position(x: str, y: str) -> str:
    return f"{x}:{y}"


def _pos_expr(position: str, margin: int) -> str:
    m = max(0, int(margin))
    table = {
        "tl": (f"{m}", f"{m}"),
        "tc": (f"(W-w)/2", f"{m}"),
        "tr": (f"W-w-{m}", f"{m}"),
        "ml": (f"{m}", f"(H-h)/2"),
        "mc": (f"(W-w)/2", f"(H-h)/2"),
        "mr": (f"W-w-{m}", f"(H-h)/2"),
        "bl": (f"{m}", f"H-h-{m}"),
        "bc": (f"(W-w)/2", f"H-h-{m}"),
        "br": (f"W-w-{m}", f"H-h-{m}"),
    }
    return _position(*table.get(position, table["br"]))


def _color(value: str, opacity: float) -> str:
    color = (value or "white").strip()
    if "@" in color:
        return color
    if color.startswith("#") and len(color) == 7:
        color = "0x" + color[1:]
    return f"{color}@{max(0.0, min(1.0, opacity)):.2f}"


class WatermarkFeature(Feature):
    id = "watermark"
    name = "水印"
    summary = "添加图片或文字水印"
    group = "画面"
    order = 110
    notes = "文字水印通过 FFmpeg 的 drawtext 绘制，中文需要系统里有对应字体；已自动填入常见中文字体路径。"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("水印内容"),
        ChoiceField("kind", "水印类型", [
            ("text", "文字水印"),
            ("image", "图片水印（PNG/Logo）"),
        ], "text"),
        FileField("image", "水印图片", mode="open", filetypes=IMAGE_FILETYPES,
                  help="仅图片水印时使用；建议使用透明背景 PNG。"),
        TextField("text", "水印文字", "ATV", help="仅文字水印时使用。"),
        IntField("font_size", "字号（像素）", 36, 8, 500),
        TextField("color", "颜色", "white",
                  help="white / black / #FFCC00 / 0xFFFFFF 等。"),
        FloatField("opacity", "不透明度", 0.85, 0.05, 1.0),
        FileField("font_file", "字体文件", mode="open",
                  filetypes=[("字体", "*.ttf *.ttc *.otf"), ("所有文件", "*.*")],
                  help="留空则使用自动检测到的中文字体。"),
        Section("位置与大小"),
        ChoiceField("position", "位置", [
            ("tl", "左上"), ("tc", "上中"), ("tr", "右上"),
            ("ml", "左中"), ("mc", "居中"), ("mr", "右中"),
            ("bl", "左下"), ("bc", "下中"), ("br", "右下"),
        ], "br"),
        IntField("margin", "边距（像素）", 24, 0, 1000),
        IntField("wm_width", "图片水印宽度", 180, 0, 4096,
                 help="0 表示使用图片原始尺寸；仅图片水印有效。"),
    ] + video_fields(crf=20, codec="h264", allow_copy=False)

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        for p in values.get("inputs") or []:
            if not Path(p).is_file():
                return f"文件不存在：{p}"
        if values.get("kind") == "image" and not Path(str(values.get("image") or "")).is_file():
            return "请选择水印图片"
        if values.get("kind") == "text" and not str(values.get("text") or "").strip():
            return "请输入水印文字"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        kind = str(values.get("kind") or "text")
        position = str(values.get("position") or "br")
        margin = int(values.get("margin") or 0)
        opacity = float(values.get("opacity") or 0.85)
        crf = int(values.get("crf") or 20)
        preset = str(values.get("preset") or "medium")
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            if kind == "image":
                image = str(values.get("image") or "")
                wm_width = int(values.get("wm_width") or 0)
                if wm_width > 0:
                    fc = (f"[1:v]scale={wm_width}:-2[wm];"
                          f"[0:v][wm]overlay={_pos_expr(position, margin)}:"
                          f"eof_action=repeat,format=yuv420p[v]")
                else:
                    fc = (f"[0:v][1:v]overlay={_pos_expr(position, margin)}:"
                          f"eof_action=repeat,format=yuv420p[v]")
                args = ["-i", src, "-i", image, "-filter_complex", fc,
                        "-map", "[v]", "-map", "0:a?"]
                add_video_encode(args, str(values.get("vcodec") or "h264"), crf, preset)
                add_audio_encode(args, "aac", "192k")
            else:
                text = str(values.get("text") or "")
                font = str(values.get("font_file") or "").strip() or default_font_file()
                text_path = ctx.temp_path("wm_text", ".txt")
                font_part = f"fontfile={escape_filter_path(font)}:" if font else ""
                x_expr, y_expr = _pos_expr(position, margin).split(":", 1)
                draw = (f"drawtext={font_part}textfile={escape_filter_path(text_path)}:"
                        f"fontsize={int(values.get('font_size') or 36)}:"
                        f"fontcolor={_color(str(values.get('color') or 'white'), opacity)}:"
                        f"x={x_expr}:y={y_expr}")
                args = ["-i", src, "-map", "0:v:0", "-map", "0:a?",
                        "-vf", draw + ",format=yuv420p"]
                add_video_encode(args, str(values.get("vcodec") or "h264"), crf, preset)
                add_audio_encode(args, "aac", "192k")
            args += faststart("mp4")
            out = claim_output(plan_output(src, out_dir, "_wm", "mp4"), used)
            writes = {}
            if kind == "text":
                writes[text_path] = text
            duration = info.duration if info.ok else None
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=duration, writes=writes))
        return tasks

