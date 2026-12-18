"""视频压缩（按质量或目标体积）。"""
from __future__ import annotations

from typing import Any, Dict, List, Optional

from ..api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, FloatField,
    IntField, Section, TaskSpec, ValidationError, add_audio_encode,
    add_video_encode, build_task,
)
from ..widgets import VIDEO_FILETYPES
from .common import (
    BITRATE_CHOICES, claim_output, faststart, fit_filter, out_dir_field,
    plan_output, resolution_field, resolution_size, title_for, validate_inputs,
)


class CompressFeature(Feature):
    id = "compress"
    name = "视频压缩"
    summary = "按画质或目标体积压缩视频"
    group = "常用"
    order = 20
    notes = "按 CRF 压缩画质可控；按目标体积会用码率估算，实际大小可能有少量偏差。批量时每个文件独立计算。"

    fields = [
        Section("输入"),
        FileField("inputs", "视频文件", mode="open", filetypes=VIDEO_FILETYPES,
                  multiple=True, required=True),
        out_dir_field(),
        Section("压缩方式"),
        ChoiceField("mode", "压缩目标", [
            ("quality", "按画质（CRF，推荐）"),
            ("size", "按文件体积（MB）"),
        ], "quality"),
        IntField("crf", "质量 CRF", 26, 0, 51,
                 help="18 高画质，23 标准，28 小体积，32 以上明显变糊。"),
        FloatField("target_mb", "目标体积（MB）", 50.0, 1.0, 100000.0,
                   help="每个视频分别压缩到约这个大小；时长未知时无法估算。"),
        Section("画面与编码"),
        ChoiceField("vcodec", "视频编码", [
            ("h264", "H.264 / AVC（兼容性最好）"),
            ("h265", "H.265 / HEVC（体积更小）"),
        ], "h264"),
        ChoiceField("preset", "编码速度", [
            ("veryfast", "veryfast"), ("fast", "fast"),
            ("medium", "medium（推荐）"), ("slow", "slow（更小）"),
            ("slower", "slower"),
        ], "medium"),
        resolution_field(),
        ChoiceField("abitrate", "音频码率", BITRATE_CHOICES, "128k"),
        BoolField("strip_metadata", "移除元数据（拍摄设备、GPS 等）", False),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        return validate_inputs(list(values.get("inputs") or []))

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        inputs = [p for p in (values.get("inputs") or []) if p]
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), inputs[0] if inputs else None)
        mode = str(values.get("mode") or "quality")
        crf = int(values.get("crf") or 26)
        target_mb = float(values.get("target_mb") or 50)
        vcodec = str(values.get("vcodec") or "h264")
        preset = str(values.get("preset") or "medium")
        size = resolution_size(values)
        abitrate = str(values.get("abitrate") or "128k")
        audio_kbps = int(abitrate.rstrip("k")) if abitrate.endswith("k") else 128
        tasks: List[TaskSpec] = []
        used: set = set()
        for i, src in enumerate(inputs):
            info = ctx.probe(src)
            duration = info.duration if info.ok else None
            args: List[str] = ["-i", src, "-map", "0:v:0", "-map", "0:a?"]
            vf: List[str] = []
            if size:
                vf.append(fit_filter(size[0], size[1], "pad"))
            if vf:
                args += ["-vf", ",".join(vf)]
            if mode == "size":
                if not duration or duration <= 0:
                    raise ValidationError(
                        f"无法读取“{info.path}”的时长，不能按体积压缩，请改用按画质")
                total_kbps = target_mb * 8 * 1024 / duration
                video_kbps = max(80, int(total_kbps - audio_kbps))
                maxrate = int(video_kbps * 1.35)
                bufsize = int(video_kbps * 2)
                codec = "libx265" if vcodec == "h265" else "libx264"
                args += ["-c:v", codec, "-preset", preset,
                         "-b:v", f"{video_kbps}k", "-maxrate", f"{maxrate}k",
                         "-bufsize", f"{bufsize}k", "-pix_fmt", "yuv420p"]
                if vcodec == "h265":
                    args += ["-tag:v", "hvc1"]
            else:
                add_video_encode(args, vcodec, crf, preset)
            add_audio_encode(args, "aac", abitrate)
            if values.get("strip_metadata"):
                args += ["-map_metadata", "-1"]
            args += faststart("mp4")
            out = claim_output(plan_output(src, out_dir, "", "mp4"), used)
            tasks.append(build_task(args, out, title_for(i, len(inputs), src),
                                    duration=duration))
        return tasks
