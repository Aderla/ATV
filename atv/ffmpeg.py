"""FFmpeg 定位、媒体探测与版本信息。"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import threading
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional

from .util import app_dir, ensure_dir, exe_name, is_windows, platform_key

_CREATE_NO_WINDOW = 0x08000000 if is_windows() else 0


def _popen_kwargs() -> Dict[str, Any]:
    kw: Dict[str, Any] = {}
    if is_windows():
        kw["creationflags"] = _CREATE_NO_WINDOW
    return kw


@dataclass
class MediaStream:
    index: int = 0
    kind: str = ""          # video / audio / subtitle / data
    codec: str = ""
    width: int = 0
    height: int = 0
    fps: Optional[float] = None
    channels: int = 0
    channel_layout: str = ""
    sample_rate: int = 0
    bit_rate: int = 0
    attached_pic: bool = False
    language: str = ""

    def summary(self) -> str:
        bits = [self.kind or "stream", self.codec or "?"]
        if self.kind == "video":
            if self.width and self.height:
                bits.append(f"{self.width}x{self.height}")
            if self.fps:
                bits.append(f"{self.fps:g} fps")
        elif self.kind == "audio":
            if self.sample_rate:
                bits.append(f"{self.sample_rate} Hz")
            if self.channel_layout or self.channels:
                bits.append(self.channel_layout or f"{self.channels} ch")
        if self.bit_rate:
            bits.append(f"{self.bit_rate // 1000} kb/s")
        return " · ".join(bits)


@dataclass
class MediaInfo:
    path: str = ""
    ok: bool = False
    error: str = ""
    duration: Optional[float] = None
    size: int = 0
    format_name: str = ""
    bit_rate: int = 0
    streams: List[MediaStream] = field(default_factory=list)
    tags: Dict[str, str] = field(default_factory=dict)
    probe_engine: str = "ffmpeg"

    # ---- 便捷属性 ----
    @property
    def video_streams(self) -> List[MediaStream]:
        return [s for s in self.streams if s.kind == "video" and not s.attached_pic]

    @property
    def audio_streams(self) -> List[MediaStream]:
        return [s for s in self.streams if s.kind == "audio"]

    @property
    def has_video(self) -> bool:
        return bool(self.video_streams)

    @property
    def has_audio(self) -> bool:
        return bool(self.audio_streams)

    @property
    def width(self) -> int:
        return self.video_streams[0].width if self.has_video else 0

    @property
    def height(self) -> int:
        return self.video_streams[0].height if self.has_video else 0

    @property
    def fps(self) -> Optional[float]:
        return self.video_streams[0].fps if self.has_video else None

    @property
    def vcodec(self) -> str:
        return self.video_streams[0].codec if self.has_video else ""

    @property
    def acodec(self) -> str:
        return self.audio_streams[0].codec if self.has_audio else ""

    @property
    def sample_rate(self) -> int:
        return self.audio_streams[0].sample_rate if self.has_audio else 0

    @property
    def channels(self) -> int:
        return self.audio_streams[0].channels if self.has_audio else 0

    def as_lines(self) -> List[str]:
        if not self.ok:
            return [f"无法读取媒体信息：{self.error}"]
        lines = [
            f"文件：{self.path}",
            f"时长：{self.duration:.3f} 秒" if self.duration else "时长：未知",
            f"大小：{self.size / 1024 / 1024:.2f} MB" if self.size else "大小：未知",
            f"封装：{self.format_name or '未知'}",
            f"总码率：{self.bit_rate // 1000} kb/s" if self.bit_rate else "总码率：未知",
            "",
            f"流数量：{len(self.streams)}",
        ]
        for s in self.streams:
            lines.append(f"  #{s.index}  {s.summary()}")
        if self.tags:
            lines.append("")
            for k, v in self.tags.items():
                lines.append(f"{k}: {v}")
        return lines


# --------------------------------------------------------------------------
# 定位 FFmpeg
# --------------------------------------------------------------------------

_version_cache: Dict[str, str] = {}
_probe_cache: Dict[tuple, MediaInfo] = {}
_probe_lock = threading.Lock()


def _is_executable(path: Path) -> bool:
    if not path.is_file():
        return False
    if is_windows():
        return True
    if os.access(str(path), os.X_OK):
        return True
    try:
        path.chmod(path.stat().st_mode | 0o111)
        return os.access(str(path), os.X_OK)
    except Exception:
        return False


def find_ffmpeg(config_path: str = "", root: Optional[Path] = None) -> Optional[str]:
    root = root or app_dir()
    name = exe_name("ffmpeg")
    candidates: List[str] = []
    if config_path:
        candidates.append(os.path.expanduser(config_path))
    env = os.environ.get("ATV_FFMPEG", "")
    if env:
        candidates.append(os.path.expanduser(env))
    candidates.append(str(root / "bin" / platform_key() / name))
    candidates.append(str(root / "bin" / name))
    found = shutil.which("ffmpeg")
    if found:
        candidates.append(found)
    for cand in candidates:
        p = Path(cand)
        if p.is_dir():
            p = p / name
        if _is_executable(p):
            if not is_windows() and not os.access(str(p), os.X_OK):
                try:
                    p.chmod(p.stat().st_mode | 0o111)
                except Exception:
                    continue
            return str(p)
    return None


def find_ffprobe(config_path: str = "", ffmpeg_path: Optional[str] = None) -> Optional[str]:
    name = exe_name("ffprobe")
    candidates: List[str] = []
    if config_path:
        candidates.append(os.path.expanduser(config_path))
    env = os.environ.get("ATV_FFPROBE", "")
    if env:
        candidates.append(os.path.expanduser(env))
    if ffmpeg_path:
        candidates.append(str(Path(ffmpeg_path).with_name(name)))
    candidates.append(str(app_dir() / "bin" / platform_key() / name))
    candidates.append(str(app_dir() / "bin" / name))
    found = shutil.which("ffprobe")
    if found:
        candidates.append(found)
    for cand in candidates:
        p = Path(cand)
        if _is_executable(p):
            return str(p)
    return None


def ffmpeg_version(binary: str) -> str:
    if not binary:
        return ""
    if binary in _version_cache:
        return _version_cache[binary]
    version = ""
    try:
        proc = subprocess.run(
            [binary, "-hide_banner", "-version"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=12, **_popen_kwargs(),
        )
        text = proc.stdout.decode("utf-8", "replace")
        first = text.splitlines()[0] if text.splitlines() else ""
        m = re.search(r"ffmpeg version (\S+)", first)
        version = m.group(1) if m else first.strip()
        for line in text.splitlines():
            if line.startswith("configuration:"):
                break
    except Exception:
        version = ""
    if version:
        _version_cache[binary] = version
    return version


def ffmpeg_build_info(binary: str) -> Dict[str, str]:
    info = {"version": ffmpeg_version(binary), "configuration": "", "built": ""}
    try:
        proc = subprocess.run(
            [binary, "-hide_banner", "-version"],
            stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
            timeout=12, **_popen_kwargs(),
        )
        text = proc.stdout.decode("utf-8", "replace")
        for line in text.splitlines():
            if line.startswith("configuration:"):
                info["configuration"] = line[len("configuration:"):].strip()
            elif line.startswith("built with"):
                info["built"] = line.strip()
    except Exception:
        pass
    return info


# --------------------------------------------------------------------------
# 媒体探测
# --------------------------------------------------------------------------

def _safe_float(value: Any) -> Optional[float]:
    try:
        f = float(value)
        if f != f or f in (float("inf"), float("-inf")):
            return None
        return f
    except (TypeError, ValueError):
        return None


def _fps_from_ratio(ratio: str) -> Optional[float]:
    try:
        if not ratio or ratio in ("0/0", "N/A"):
            return None
        if "/" in ratio:
            a, b = ratio.split("/", 1)
            if float(b) == 0:
                return None
            return float(a) / float(b)
        return float(ratio)
    except Exception:
        return None


def _probe_ffprobe(path: str, ffprobe: str) -> MediaInfo:
    cmd = [ffprobe, "-v", "error", "-print_format", "json",
           "-show_format", "-show_streams", path]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=45, **_popen_kwargs())
    if proc.returncode != 0:
        raise RuntimeError(proc.stderr.decode("utf-8", "replace").strip() or "ffprobe 失败")
    data = json.loads(proc.stdout.decode("utf-8", "replace") or "{}")
    info = MediaInfo(path=path, ok=True, probe_engine="ffprobe")
    fmt = data.get("format") or {}
    info.duration = _safe_float(fmt.get("duration"))
    info.size = int(_safe_float(fmt.get("size")) or 0)
    info.bit_rate = int(_safe_float(fmt.get("bit_rate")) or 0)
    info.format_name = str(fmt.get("format_name") or "")
    info.tags = {str(k): str(v) for k, v in (fmt.get("tags") or {}).items()}
    for st in data.get("streams") or []:
        kind = str(st.get("codec_type") or "")
        if kind not in ("video", "audio", "subtitle", "data"):
            continue
        disposition = st.get("disposition") or {}
        stream = MediaStream(
            index=int(st.get("index") or 0),
            kind=kind,
            codec=str(st.get("codec_name") or st.get("codec_tag_string") or ""),
            width=int(st.get("width") or 0),
            height=int(st.get("height") or 0),
            fps=_fps_from_ratio(str(st.get("avg_frame_rate") or "0/0")),
            channels=int(st.get("channels") or 0),
            channel_layout=str(st.get("channel_layout") or ""),
            sample_rate=int(st.get("sample_rate") or 0),
            bit_rate=int(_safe_float(st.get("bit_rate")) or 0),
            attached_pic=bool(disposition.get("attached_pic")),
            language=str((st.get("tags") or {}).get("language") or ""),
        )
        if stream.fps is None:
            stream.fps = _fps_from_ratio(str(st.get("r_frame_rate") or "0/0"))
        info.streams.append(stream)
    return info


_DURATION_RE = re.compile(r"Duration:\s*(\d+):(\d+):(\d+(?:\.\d+)?)")
_KBPS_RE = re.compile(r"bitrate:\s*(\d+)\s*kb/s")
_STREAM_RE = re.compile(
    r"Stream\s+#\d+:(\d+)(?:\[[^\]]*\])?(?:\([^)]*\))?:\s*"
    r"(Video|Audio|Subtitle|Data|Attachment):\s*([^,\s]+)(.*)$"
)
_VIDEO_SIZE_RE = re.compile(r"(?<![0-9])(\d{2,5})x(\d{2,5})(?![0-9])")
_FPS_RE = re.compile(r"([\d.]+)\s*fps")
_HZ_RE = re.compile(r"(\d+)\s*Hz")
_CHANNEL_RE = re.compile(r"\b(mono|stereo|quad|2\.1|5\.1|6\.1|7\.1|downmix)\b")


def _probe_ffmpeg(path: str, ffmpeg: str) -> MediaInfo:
    cmd = [ffmpeg, "-hide_banner", "-nostdin", "-i", path]
    proc = subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                          timeout=45, **_popen_kwargs())
    text = proc.stderr.decode("utf-8", "replace")
    if "No such file" in text or "Invalid data found" in text or "No such" in text:
        if "Invalid data found" in text and not _STREAM_RE.search(text):
            raise RuntimeError("无法识别的媒体格式")
    info = MediaInfo(path=path, ok=True, probe_engine="ffmpeg")
    info.size = os.path.getsize(path) if os.path.isfile(path) else 0
    m = _DURATION_RE.search(text)
    if m:
        info.duration = int(m.group(1)) * 3600 + int(m.group(2)) * 60 + float(m.group(3))
    m = _KBPS_RE.search(text)
    if m:
        info.bit_rate = int(m.group(1)) * 1000
    m = re.search(r"Input #0,\s*(.+?)\s+from\s+", text)
    if m:
        info.format_name = m.group(1).strip()
    for line in text.splitlines():
        sm = _STREAM_RE.search(line)
        if not sm:
            continue
        kind = sm.group(2).lower()
        if kind == "attachment":
            kind = "data"
        rest = sm.group(4)
        stream = MediaStream(index=int(sm.group(1)), kind=kind,
                             codec=sm.group(3).strip())
        if kind == "video":
            dims = _VIDEO_SIZE_RE.search(rest)
            if dims:
                stream.width, stream.height = int(dims.group(1)), int(dims.group(2))
            fm = _FPS_RE.search(rest)
            if fm:
                stream.fps = _safe_float(fm.group(1))
            if "attached pic" in rest:
                stream.attached_pic = True
        elif kind == "audio":
            hm = _HZ_RE.search(rest)
            if hm:
                stream.sample_rate = int(hm.group(1))
            cm = _CHANNEL_RE.search(rest)
            if cm:
                stream.channel_layout = cm.group(1)
                stream.channels = {"mono": 1, "stereo": 2}.get(cm.group(1), 0)
            bm = re.search(r"(\d+)\s*kb/s", rest)
            if bm:
                stream.bit_rate = int(bm.group(1)) * 1000
        info.streams.append(stream)
    if not info.streams and not info.duration:
        tail = "\n".join(text.strip().splitlines()[-4:])
        raise RuntimeError(tail or "无法读取媒体信息")
    return info


def probe(path: str, ffprobe: Optional[str] = None, ffmpeg: Optional[str] = None,
          use_cache: bool = True) -> MediaInfo:
    """读取媒体信息。始终返回 MediaInfo，不抛异常。"""
    path = os.path.abspath(os.path.expanduser(str(path)))
    if not os.path.isfile(path):
        return MediaInfo(path=path, ok=False, error="文件不存在")
    try:
        stat = os.stat(path)
        key = (path, stat.st_mtime_ns, stat.st_size, ffprobe or "", ffmpeg or "")
    except OSError as exc:
        return MediaInfo(path=path, ok=False, error=str(exc))
    if use_cache:
        with _probe_lock:
            cached = _probe_cache.get(key)
        if cached is not None:
            return cached
    errors: List[str] = []
    info: Optional[MediaInfo] = None
    if ffprobe:
        try:
            info = _probe_ffprobe(path, ffprobe)
        except Exception as exc:
            errors.append(str(exc))
    ffmpeg = ffmpeg or find_ffmpeg()
    if info is None and ffmpeg:
        try:
            info = _probe_ffmpeg(path, ffmpeg)
        except Exception as exc:
            errors.append(str(exc))
    if info is None:
        info = MediaInfo(path=path, ok=False, error="；".join(errors) or "未找到 FFmpeg")
    if info.ok and info.size == 0:
        info.size = stat.st_size
    if use_cache:
        with _probe_lock:
            _probe_cache[key] = info
    return info


def clear_probe_cache() -> None:
    with _probe_lock:
        _probe_cache.clear()


def video_duration(path: str, ffprobe: Optional[str] = None) -> Optional[float]:
    info = probe(path, ffprobe)
    return info.duration if info.ok else None


def ensure_even(value: int) -> int:
    value = int(value)
    return value if value % 2 == 0 else value - 1 if value > 2 else 2
