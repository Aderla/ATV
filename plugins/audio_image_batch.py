"""额外功能 1：音频文件 + 一张图片 → 批量生成对应视频。

这是 ATV 的插件示例，也展示了后续补丁可以怎样扩展“额外功能”列表：
    * 只依赖 atv.api 中公开的 Feature / Field / TaskSpec / 编码辅助函数；
    * 声明 fields 后，界面会自动生成表单、命令预览和进度；
    * build_tasks() 返回任意数量的 TaskSpec，由主程序顺序执行。
"""
from __future__ import annotations

from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from atv.api import (
    Feature, FeatureContext, FileField, TextField, IntField, ChoiceField,
    BoolField, Section, TaskSpec, add_audio_encode, add_video_encode,
    build_task, claim_output, ensure_dir, list_media, unique_path,
)

API_VERSION = 1
NAME = "音频封面视频"

SIZE_PRESETS = [
    ("1920x1080", "横屏 1080p · 1920×1080（B 站/YouTube）"),
    ("1280x720", "横屏 720p · 1280×720"),
    ("3840x2160", "横屏 4K · 3840×2160"),
    ("1080x1920", "竖屏 1080×1920（抖音/Reels）"),
    ("720x1280", "竖屏 720×1280"),
    ("1080x1080", "方形 1080×1080（播客/Instagram）"),
]

FIT_MODES = [
    ("pad", "完整显示图片，空白处填黑边"),
    ("crop", "填满画面，裁掉超出部分"),
    ("stretch", "拉伸图片以填满画面"),
]


def _fit_filter(width: int, height: int, mode: str) -> str:
    width = max(2, int(width) // 2 * 2)
    height = max(2, int(height) // 2 * 2)
    if mode == "crop":
        return (f"scale={width}:{height}:force_original_aspect_ratio=increase,"
                f"crop={width}:{height},setsar=1")
    if mode == "stretch":
        return f"scale={width}:{height},setsar=1"
    return (f"scale={width}:{height}:force_original_aspect_ratio=decrease,"
            f"pad={width}:{height}:(ow-iw)/2:(oh-ih)/2:color=black,setsar=1")


class AudioImageBatchFeature(Feature):
    id = "extra_audio_image_batch"
    name = "音频 + 图片 → 批量视频"
    summary = "每首音频配同一张封面图，批量生成视频"
    category = "extra"
    group = "额外功能"
    order = 10
    version = "1.0"
    author = "ATV"
    notes = ("选择一批音频和一张封面图，程序会为每首音频生成一个独立的 MP4 视频，"
             "可直接上传到视频网站。画面为静态封面，音频完整保留；输出使用 H.264 + AAC，"
             "兼容性最好。")

    fields = [
        Section("音频来源"),
        ChoiceField("source", "选择方式", [
            ("folder", "扫描文件夹"),
            ("files", "手动选择文件"),
        ], "folder"),
        FileField("folder", "音频文件夹", mode="dir",
                  help="“扫描文件夹”方式使用；自动找出 mp3 / m4a / wav / flac / aac / ogg / opus 等。"),
        FileField("files", "音频文件", mode="open", multiple=True,
                  filetypes=[("音频文件", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.wma *.aiff *.aif *.alac *.ape"),
                             ("所有文件", "*.*")],
                  help="“手动选择文件”方式使用；可一次选多首。"),
        BoolField("recursive", "包含子文件夹", False,
                  help="仅“扫描文件夹”方式有效。"),
        FileField("out_dir", "输出文件夹", mode="dir",
                  help="留空则输出到每个音频文件所在的文件夹。"),
        Section("封面图片"),
        FileField("image", "封面图片", mode="open", required=True,
                  filetypes=[("图片", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff"),
                             ("所有文件", "*.*")],
                  help="所有视频共用这一张图。建议使用 16:9 或 9:16 的高清图。"),
        ChoiceField("size", "视频尺寸", SIZE_PRESETS, "1920x1080"),
        TextField("size_custom", "自定义尺寸（可选）", "",
                  placeholder="如 2560x1440",
                  help="填写后会覆盖上面的预设；留空使用预设。"),
        ChoiceField("fit", "图片适配", FIT_MODES, "pad"),
        Section("视频参数"),
        ChoiceField("fps", "帧率", [("24", "24 fps"), ("25", "25 fps"),
                                      ("30", "30 fps（推荐）"), ("60", "60 fps")], "30"),
        ChoiceField("vcodec", "视频编码", [
            ("h264", "H.264 / AVC（兼容性最好）"),
            ("h265", "H.265 / HEVC（体积更小）"),
        ], "h264"),
        IntField("crf", "质量 CRF", 23, 0, 51,
                 help="18 高画质、23 标准、28 小体积。"),
        ChoiceField("preset", "编码速度", [
            ("veryfast", "veryfast"), ("fast", "fast"),
            ("medium", "medium（推荐）"), ("slow", "slow（更小）"),
        ], "medium"),
        Section("音频参数"),
        ChoiceField("abitrate", "音频码率", [
            ("128k", "128 kbps"), ("192k", "192 kbps（推荐）"),
            ("256k", "256 kbps"), ("320k", "320 kbps"),
        ], "192k"),
        ChoiceField("container", "输出格式", [
            ("mp4", "MP4（推荐上传）"), ("mov", "MOV"), ("mkv", "MKV"),
        ], "mp4"),
        BoolField("faststart", "为 MP4 启用 faststart（网页秒开）", True),
        TextField("suffix", "文件名后缀（可选）", "",
                  help="例如填“_封面”，输出为 歌名_封面.mp4。"),
        BoolField("skip_existing", "跳过已存在的输出文件", True),
    ]

    # ------------------------------------------------------------------ 工具
    @staticmethod
    def _collect_audios(values: Dict[str, Any]) -> List[str]:
        mode = str(values.get("source") or "folder")
        paths: List[str] = []
        if mode == "files":
            paths = [p for p in (values.get("files") or []) if p]
        else:
            folder = str(values.get("folder") or "").strip()
            if folder:
                paths = list_media(folder, bool(values.get("recursive")), ["audio"])
        # 去重并保留顺序
        seen = set()
        result = []
        for p in paths:
            key = str(Path(p).resolve())
            if key not in seen:
                seen.add(key)
                result.append(p)
        return result

    @staticmethod
    def _resolve_size(values: Dict[str, Any]) -> Tuple[int, int]:
        custom = str(values.get("size_custom") or "").strip().lower()
        value = custom or str(values.get("size") or "1920x1080")
        try:
            w, h = value.replace("×", "x").split("x", 1)
            width, height = int(w), int(h)
            if width < 16 or height < 16:
                raise ValueError
            return width, height
        except Exception:
            return 1920, 1080

    # ------------------------------------------------------------------ 校验
    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        image = str(values.get("image") or "")
        if not Path(image).is_file():
            return "请选择封面图片"
        if Path(image).suffix.lower() not in (".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"):
            return "封面图片格式不受支持，请使用 JPG / PNG / WebP / BMP / TIFF"
        audios = self._collect_audios(values)
        if not audios:
            if str(values.get("source")) == "folder":
                return "文件夹中没有找到音频文件"
            return "请至少添加一个音频文件"
        custom = str(values.get("size_custom") or "").strip()
        if custom:
            try:
                w, h = custom.lower().replace("×", "x").split("x", 1)
                if int(w) < 16 or int(h) < 16:
                    raise ValueError
            except Exception:
                return "自定义尺寸格式不对，请填写如 1920x1080"
        return None

    # ------------------------------------------------------------------ 生成
    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        audios = self._collect_audios(values)
        image = str(values.get("image") or "")
        width, height = self._resolve_size(values)
        vf = _fit_filter(width, height, str(values.get("fit") or "pad")) + ",format=yuv420p"
        fps = str(values.get("fps") or "30")
        vcodec = str(values.get("vcodec") or "h264")
        crf = int(values.get("crf") or 23)
        preset = str(values.get("preset") or "medium")
        abitrate = str(values.get("abitrate") or "192k")
        container = str(values.get("container") or "mp4")
        suffix = str(values.get("suffix") or "")
        suffix = "".join(ch for ch in suffix if ch not in '\\/:*?"<>|')
        skip_existing = bool(values.get("skip_existing"))
        fixed_out_dir = str(values.get("out_dir") or "").strip()
        tasks: List[TaskSpec] = []
        used: set = set()
        total = len(audios)
        for i, audio in enumerate(audios):
            info = ctx.probe(audio)
            if info.ok and not info.has_audio:
                ctx.log(f"跳过（无音频流）：{Path(audio).name}")
                continue
            duration = info.duration if info.ok else None
            if fixed_out_dir:
                out_dir = ctx.out_dir(fixed_out_dir, audio)
            else:
                out_dir = str(Path(audio).parent)
            ensure_dir(out_dir)
            out = str(Path(out_dir) / f"{Path(audio).stem}{suffix}.{container}")
            if skip_existing and Path(out).exists():
                ctx.log(f"跳过已存在：{Path(out).name}")
                continue
            out = claim_output(str(unique_path(out)), used)
            args: List[str] = [
                "-loop", "1",
                "-framerate", fps,
                "-i", image,
                "-i", audio,
                "-map", "0:v:0",
                "-map", "1:a:0",
                "-vf", vf,
                "-r", fps,
            ]
            add_video_encode(args, vcodec, crf, preset)
            if vcodec == "h264":
                args += ["-tune", "stillimage"]
            add_audio_encode(args, "aac", abitrate, channels="2", sample_rate="48000")
            args += ["-shortest"]
            if duration:
                args += ["-t", f"{duration:.3f}"]
            if container in ("mp4", "mov") and values.get("faststart", True):
                args += ["-movflags", "+faststart"]
            tasks.append(build_task(
                args, out,
                f"{i + 1}/{total} · {Path(audio).name}",
                duration=duration,
            ))
        return tasks


FEATURES = [AudioImageBatchFeature()]
