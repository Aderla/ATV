"""视频抽帧 / 导出图片。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, FloatField, IntField,
    Section, TaskSpec, TextField, ValidationError, build_task, ffmpeg_time,
    parse_timecode, safe_stem,
)
from ..util import ensure_dir, unique_path
from ..widgets import VIDEO_FILETYPES


class FramesFeature(Feature):
    id = "frames"
    name = "视频抽帧"
    summary = "按间隔或帧号导出图片"
    group = "画面"
    order = 140
    notes = "输出为图片序列（如 001.jpg、002.jpg），适合做缩略图或素材。"

    fields = [
        Section("输入"),
        FileField("input", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  required=True),
        FileField("out_dir", "输出文件夹", mode="dir",
                  help="留空则输出到源文件旁的“<文件名>_frames”文件夹。"),
        Section("抽帧方式"),
        ChoiceField("mode", "方式", [
            ("interval", "每隔 N 秒一帧"),
            ("fps", "每秒 N 帧"),
            ("every_n", "每 N 帧取一帧"),
            ("single", "只取某一时刻的一帧"),
        ], "interval"),
        FloatField("interval", "间隔（秒）", 1.0, 0.04, 3600.0),
        IntField("fps", "每秒帧数", 1, 1, 120),
        IntField("every_n", "每 N 帧", 30, 2, 100000),
        TextField("time", "取帧时刻", "0",
                  help="仅“只取一帧”时使用，支持 00:01:30。"),
        TextField("start", "从何时开始（可选）", "0"),
        Section("图片"),
        ChoiceField("format", "图片格式", [("jpg", "JPG（体积小）"),
                                            ("png", "PNG（无损）")], "jpg"),
        IntField("quality", "JPG 质量", 2, 1, 31,
                 help="1 最好、31 最差；PNG 忽略此项。"),
        TextField("prefix", "文件名前缀（可选）", "",
                  help="留空则使用视频文件名。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        if not Path(str(values.get("input") or "")).is_file():
            return "请选择存在的视频文件"
        try:
            parse_timecode(values.get("start"))
            parse_timecode(values.get("time"))
        except ValueError as exc:
            return str(exc)
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        src = str(values.get("input") or "")
        if not src or not Path(src).is_file():
            raise ValidationError("请选择存在的视频文件")
        info = ctx.probe(src)
        mode = str(values.get("mode") or "interval")
        fmt = str(values.get("format") or "jpg")
        prefix = safe_stem(str(values.get("prefix") or "").strip() or Path(src).stem)
        folder = str(values.get("out_dir") or "").strip()
        if folder:
            out_dir = ctx.out_dir(folder, src)
        else:
            out_dir = str(Path(src).parent / f"{Path(src).stem}_frames")
        out_dir = str(ensure_dir(out_dir))
        start = parse_timecode(values.get("start")) or 0.0
        args: List[str] = []
        if start > 0 and mode != "single":
            args += ["-ss", ffmpeg_time(start)]
        if mode == "single":
            at = parse_timecode(values.get("time")) or 0.0
            if at > 0:
                args += ["-ss", ffmpeg_time(at)]
            args += ["-i", src, "-frames:v", "1"]
            out = str(unique_path(Path(out_dir) / f"{prefix}.{fmt}"))
            args.append(out)
        else:
            args += ["-i", src]
            vf = ""
            if mode == "interval":
                interval = float(values.get("interval") or 1.0)
                vf = f"fps=1/{interval:g}"
            elif mode == "fps":
                vf = f"fps={int(values.get('fps') or 1)}"
            elif mode == "every_n":
                vf = f"select=not(mod(n\\,{int(values.get('every_n') or 30)}))"
            if vf:
                args += ["-vf", vf]
            if mode == "every_n":
                args += ["-fps_mode", "vfr"]
            if fmt == "jpg":
                args += ["-q:v", str(int(values.get("quality") or 2))]
            out = str(Path(out_dir) / f"{prefix}_%04d.{fmt}")
            args.append(out)
        return [build_task(args, out_dir, Path(src).name,
                           duration=info.duration if info.ok else None,
                           auto_output=False)]
