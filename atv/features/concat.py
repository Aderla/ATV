"""拼接多个视频。"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional

from ..api import (
    ChoiceField, Feature, FeatureContext, FileField, Section, TaskSpec,
    ValidationError, add_audio_encode, add_video_encode, build_task,
)
from ..util import ensure_dir, human_duration, unique_path
from ..widgets import VIDEO_FILETYPES
from .common import (
    audio_fields, concat_list_content, faststart, out_dir_field, plan_output,
    resolution_field, resolution_size, title_for, video_fields,
)


class ConcatFeature(Feature):
    id = "concat"
    name = "拼接合并"
    summary = "把多个视频首尾相接"
    group = "常用"
    order = 40
    notes = ("快速模式直接复制音视频流，要求所有文件的编码、分辨率、帧率一致；"
             "重新编码模式会统一分辨率与音频参数，兼容性更好但速度较慢。")

    fields = [
        Section("输入（按添加顺序拼接）"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True,
                  help="列表顺序即拼接顺序；可多次点击“添加…”追加。"),
        out_dir_field(),
        ChoiceField("mode", "拼接方式", [
            ("fast", "快速拼接（不重编码）"),
            ("reencode", "重新编码（统一参数，推荐）"),
        ], "reencode"),
    ] + video_fields(crf=20, codec="h264", allow_copy=False) + [
        resolution_field(),
    ] + audio_fields(codec="aac", bitrate="192k") + [
        Section("输出"),
        # 输出名自动生成
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        inputs = list(values.get("inputs") or [])
        if len(inputs) < 2:
            return "请至少添加两个视频文件"
        for p in inputs:
            if not Path(p).is_file():
                return f"文件不存在：{p}"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        mode = str(values.get("mode") or "reencode")
        infos = [ctx.probe(p) for p in inputs]
        total_duration = sum(i.duration for i in infos if i.ok and i.duration) or None
        if mode == "fast":
            # 快速拼接依赖完全一致的编码参数，提前检查常见不匹配项
            if len({Path(p).suffix.lower() for p in inputs}) > 1:
                raise ValidationError("快速拼接要求所有文件格式相同；请改用“重新编码”模式")
            first = infos[0]
            for path, info in zip(inputs[1:], infos[1:]):
                if not info.ok or not info.has_video:
                    raise ValidationError(f"无法读取视频流：{Path(path).name}")
                mismatch = []
                if info.vcodec != first.vcodec:
                    mismatch.append("视频编码")
                if (info.width, info.height) != (first.width, first.height):
                    mismatch.append("分辨率")
                if abs((info.fps or 0) - (first.fps or 0)) > 0.05:
                    mismatch.append("帧率")
                if info.has_audio != first.has_audio:
                    mismatch.append("音轨")
                elif info.has_audio and info.acodec != first.acodec:
                    mismatch.append("音频编码")
                if mismatch:
                    raise ValidationError(
                        f"“{Path(path).name}”与第一个文件的{'、'.join(mismatch)}不一致，"
                        "无法快速拼接；请改用“重新编码”模式")
            ext = Path(inputs[0]).suffix.lower().lstrip(".") or "mp4"
            list_path = ctx.temp_path("concat", ".txt")
            content = concat_list_content(inputs)
            args = ["-f", "concat", "-safe", "0", "-i", list_path,
                    "-map", "0:v:0", "-map", "0:a?", "-c", "copy"]
            if ext in ("mp4", "mov"):
                args += ["-movflags", "+faststart"]
            args += ["-avoid_negative_ts", "make_zero"]
            out = plan_output(inputs[0], out_dir, "_concat", ext)
            return [build_task(args, out, f"拼接 {len(inputs)} 个视频",
                               duration=total_duration, writes={list_path: content})]

        # 重新编码：用 concat 滤镜统一分辨率、帧率、音频格式
        first_video = next((i for i in infos if i.ok and i.has_video), None)
        if first_video is None:
            raise ValidationError("输入文件中没有可用的视频流")
        size = resolution_size(values) or (first_video.width, first_video.height)
        width = max(2, int(size[0]) // 2 * 2)
        height = max(2, int(size[1]) // 2 * 2)
        fps = first_video.fps or 30.0
        fps = max(1.0, min(120.0, float(fps)))
        args: List[str] = []
        for p in inputs:
            args += ["-i", p]
        extra_inputs: List[str] = []
        filter_parts: List[str] = []
        concat_inputs: List[str] = []
        next_index = len(inputs)
        for i, (p, info) in enumerate(zip(inputs, infos)):
            if not info.ok or not info.has_video:
                raise ValidationError(f"无法读取视频流：{Path(p).name}")
            filter_parts.append(
                f"[{i}:v:0]scale={width}:{height}:force_original_aspect_ratio=decrease,"
                f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2,setsar=1,fps={fps:g}[v{i}]")
            if info.has_audio:
                filter_parts.append(
                    f"[{i}:a:0]aresample=48000,aformat=sample_fmts=fltp:"
                    f"channel_layouts=stereo[a{i}]")
            else:
                duration = info.duration or (total_duration or 1.0)
                extra_inputs += ["-f", "lavfi", "-t", f"{duration:.3f}",
                                 "-i", "anullsrc=channel_layout=stereo:sample_rate=48000"]
                filter_parts.append(
                    f"[{next_index}:a]atrim=0:{duration:.3f},asetpts=PTS-STARTPTS,"
                    f"aresample=48000,aformat=sample_fmts=fltp:"
                    f"channel_layouts=stereo[a{i}]")
                next_index += 1
            concat_inputs.append(f"[v{i}][a{i}]")
        filter_complex = (";".join(filter_parts) + ";" +
                          "".join(concat_inputs) +
                          f"concat=n={len(inputs)}:v=1:a=1[vout][aout]")
        # 额外输入必须排在所有普通输入之后，但 -i 顺序不能穿插到已编号的输入前
        args += extra_inputs
        args += ["-filter_complex", filter_complex,
                 "-map", "[vout]", "-map", "[aout]"]
        add_video_encode(args, str(values.get("vcodec") or "h264"),
                         int(values.get("crf") or 20),
                         str(values.get("preset") or "medium"))
        add_audio_encode(args, str(values.get("acodec") or "aac"),
                         str(values.get("abitrate") or "192k"))
        args += faststart("mp4")
        out = plan_output(inputs[0], out_dir, "_concat", "mp4")
        return [build_task(args, out, f"拼接 {len(inputs)} 个视频",
                           duration=total_duration)]
