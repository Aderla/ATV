"""视频转 GIF。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, IntField, Section,
    TaskSpec, TextField, ValidationError, build_task, ffmpeg_time, parse_timecode,
)
from ..util import ensure_dir, unique_path
from ..widgets import VIDEO_FILETYPES
from .common import out_dir_field


class GifFeature(Feature):
    id = "gif"
    name = "GIF 制作"
    summary = "把视频片段转成动图"
    group = "画面"
    order = 130
    notes = "GIF 没有音频；建议先截取 3~10 秒，宽度 480 左右，体积比较可控。"

    fields = [
        Section("输入"),
        FileField("input", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  required=True),
        out_dir_field(),
        Section("截取与尺寸"),
        TextField("start", "开始时间（可选）", "0",
                  help="留空或 0 表示从开头。"),
        TextField("duration", "持续时长（可选）", "",
                  help="留空表示一直取到视频结尾。"),
        ChoiceField("fps", "帧率", [
            ("10", "10 fps（体积小）"),
            ("12", "12 fps（推荐）"),
            ("15", "15 fps"),
            ("20", "20 fps"),
            ("24", "24 fps（流畅）"),
        ], "12"),
        IntField("width", "宽度（像素）", 480, 64, 2000,
                 help="高度按比例自动计算；0 不生效。"),
        ChoiceField("dither", "抖动", [
            ("sierra2_4a", "sierra2_4a（推荐）"),
            ("bayer", "bayer（复古）"),
            ("none", "无抖动（色块感）"),
        ], "sierra2_4a"),
        BoolField("loop", "循环播放", True),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        if not Path(str(values.get("input") or "")).is_file():
            return "请选择存在的视频文件"
        try:
            parse_timecode(values.get("start"))
            parse_timecode(values.get("duration"))
        except ValueError as exc:
            return str(exc)
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        src = str(values.get("input") or "")
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), src)
        info = ctx.probe(src)
        start = parse_timecode(values.get("start")) or 0.0
        duration = parse_timecode(values.get("duration"))
        fps = str(values.get("fps") or "12")
        width = int(values.get("width") or 480)
        width = width if width % 2 == 0 else width - 1
        dither = str(values.get("dither") or "sierra2_4a")
        vf = (f"fps={fps},scale={width}:-1:flags=lanczos,split[s0][s1];"
              f"[s0]palettegen=max_colors=256:stats_mode=diff[p];"
              f"[s1][p]paletteuse=dither={dither}")
        args: List[str] = []
        if start > 0:
            args += ["-ss", ffmpeg_time(start)]
        args += ["-i", src]
        if duration and duration > 0:
            args += ["-t", ffmpeg_time(duration)]
        args += ["-filter_complex", vf, "-loop", "0" if values.get("loop") else "-1"]
        ensure_dir(out_dir)
        out = str(unique_path(Path(out_dir) / f"{Path(src).stem}.gif"))
        expected = duration
        if expected is None and info.ok and info.duration:
            expected = max(0.1, info.duration - start)
        return [build_task(args, out, Path(src).name, duration=expected)]
