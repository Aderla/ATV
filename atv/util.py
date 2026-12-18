"""ATV 通用工具：路径、平台、时间、配置、文件名处理。"""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Sequence

APP_NAME = "ATV"
APP_TITLE = "ATV · FFmpeg 工具箱"
APP_VERSION = "1.0.0"
API_VERSION = 1

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".mov", ".avi", ".webm", ".flv", ".wmv", ".m4v",
    ".mpg", ".mpeg", ".ts", ".mts", ".m2ts", ".3gp", ".ogv", ".rmvb",
}
AUDIO_EXTENSIONS = {
    ".mp3", ".m4a", ".aac", ".wav", ".flac", ".ogg", ".opus", ".wma",
    ".aiff", ".aif", ".ape", ".alac", ".caf",
}
IMAGE_EXTENSIONS = {
    ".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff", ".gif", ".heic",
}
MEDIA_EXTENSIONS = VIDEO_EXTENSIONS | AUDIO_EXTENSIONS


# --------------------------------------------------------------------------
# 路径 / 平台
# --------------------------------------------------------------------------

def app_dir() -> Path:
    """ATV 根目录（atv 包的上一级）。"""
    return Path(__file__).resolve().parent.parent


def is_windows() -> bool:
    return sys.platform.startswith("win")


def is_macos() -> bool:
    return sys.platform == "darwin"


def platform_key() -> str:
    machine = platform.machine().lower()
    if is_macos():
        return "macos-arm64" if machine in ("arm64", "aarch64") else "macos-x86_64"
    if is_windows():
        return "windows-x86_64" if machine in ("amd64", "x86_64", "arm64") else "windows-x86_32"
    if sys.platform.startswith("linux"):
        return "linux-arm64" if machine in ("aarch64", "arm64") else "linux-x86_64"
    return re.sub(r"[^a-z0-9_-]+", "-", f"{sys.platform}-{machine}")


def platform_label() -> str:
    names = {
        "macos-arm64": "macOS (Apple 芯片)",
        "macos-x86_64": "macOS (Intel)",
        "windows-x86_64": "Windows 64 位",
        "windows-x86_32": "Windows 32 位",
        "linux-x86_64": "Linux 64 位",
        "linux-arm64": "Linux ARM64",
    }
    return names.get(platform_key(), platform_key())


def exe_name(base: str) -> str:
    return base + ".exe" if is_windows() else base


def ensure_dir(path: os.PathLike | str) -> Path:
    p = Path(path).expanduser()
    p.mkdir(parents=True, exist_ok=True)
    return p


def rel_to_app(path: os.PathLike | str) -> str:
    try:
        return str(Path(path).resolve().relative_to(app_dir()))
    except Exception:
        return str(path)


def config_path() -> Path:
    """配置文件优先放在程序目录，便于整个文件夹随身携带。"""
    local = app_dir() / "config.json"
    try:
        local.parent.mkdir(parents=True, exist_ok=True)
        if local.exists() or os.access(local.parent, os.W_OK):
            return local
    except Exception:
        pass
    fallback = ensure_dir(Path.home() / ".atv") / "config.json"
    return fallback


def load_config() -> Dict[str, Any]:
    p = config_path()
    data: Dict[str, Any] = {}
    try:
        if p.exists():
            with open(p, "r", encoding="utf-8") as fh:
                data = json.load(fh)
            if not isinstance(data, dict):
                data = {}
    except Exception:
        data = {}
    data.setdefault("ffmpeg_path", "")
    data.setdefault("ffprobe_path", "")
    data.setdefault("default_output_dir", "")
    data.setdefault("remember_last", True)
    for key in ("ffmpeg_path", "ffprobe_path", "default_output_dir", "last_feature"):
        if not isinstance(data.get(key), str):
            data[key] = ""
    return data


def save_config(data: Dict[str, Any]) -> None:
    p = config_path()
    try:
        ensure_dir(p.parent)
        tmp = p.with_suffix(".tmp")
        with open(tmp, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp, p)
    except Exception:
        pass


# --------------------------------------------------------------------------
# 时间 / 大小
# --------------------------------------------------------------------------

def human_duration(seconds: Optional[float], compact: bool = False) -> str:
    if seconds is None or seconds != seconds or seconds < 0:
        return "--:--"
    seconds = float(seconds)
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    if compact:
        if h:
            return f"{h}:{m:02d}:{int(s):02d}"
        return f"{m:02d}:{int(s):02d}"
    if h:
        return f"{h}:{m:02d}:{s:04.1f}"
    return f"{m:02d}:{s:04.1f}"


def human_size(num: Optional[float]) -> str:
    if not num or num <= 0:
        return "-"
    units = ["B", "KB", "MB", "GB", "TB"]
    value = float(num)
    for unit in units:
        if value < 1024 or unit == units[-1]:
            return f"{value:.1f} {unit}" if unit != "B" else f"{int(value)} B"
        value /= 1024
    return f"{value:.1f} TB"


_TIME_RE = re.compile(r"^\s*(?:(\d+):)?(\d{1,2}):(\d{1,2}(?:\.\d+)?)\s*$")


def parse_timecode(text: Any) -> Optional[float]:
    """解析时间：支持 12.5 / 1:30 / 01:02:03.5 / 500ms。空值返回 None。"""
    if text is None:
        return None
    if isinstance(text, (int, float)):
        return max(0.0, float(text))
    s = str(text).strip().lower()
    if not s:
        return None
    s = s.replace("，", ".").replace(",", ".")
    if s.endswith("毫秒"):
        return max(0.0, float(s[:-2]) / 1000.0)
    if s.endswith("ms"):
        return max(0.0, float(s[:-2]) / 1000.0)
    if s.endswith("秒") or s.endswith("s"):
        s = s[:-1].strip()
    m = _TIME_RE.match(s)
    if m:
        h = int(m.group(1) or 0)
        mi = int(m.group(2))
        sec = float(m.group(3))
        return max(0.0, h * 3600 + mi * 60 + sec)
    try:
        return max(0.0, float(s))
    except ValueError:
        raise ValueError(f"无法识别的时间格式：{text!r}（例：90、1:30、00:01:30.5）")


def ffmpeg_time(seconds: float) -> str:
    seconds = max(0.0, float(seconds))
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = seconds % 60
    return f"{h:02d}:{m:02d}:{s:06.3f}"


def format_eta(seconds: Optional[float]) -> str:
    if seconds is None or seconds <= 0:
        return ""
    seconds = int(seconds)
    if seconds < 60:
        return f"{seconds} 秒"
    if seconds < 3600:
        return f"{seconds // 60} 分 {seconds % 60} 秒"
    return f"{seconds // 3600} 小时 {seconds % 3600 // 60} 分"


# --------------------------------------------------------------------------
# 文件名 / 路径
# --------------------------------------------------------------------------

_ILLEGAL = re.compile(r'[\\/:*?"<>|\x00-\x1f]')


def safe_stem(name: str, fallback: str = "output") -> str:
    stem = _ILLEGAL.sub("_", str(name)).strip().strip(".")
    return stem[:120] or fallback


def natural_key(text: str):
    return [int(part) if part.isdigit() else part.lower()
            for part in re.split(r"(\d+)", str(text))]


def unique_path(path: os.PathLike | str) -> Path:
    p = Path(path)
    if not p.exists():
        return p
    stem, suffix = p.stem, p.suffix
    for i in range(2, 10000):
        q = p.with_name(f"{stem} ({i}){suffix}")
        if not q.exists():
            return q
    return p.with_name(f"{stem}-{int(__import__('time').time())}{suffix}")


def split_ext(path: str) -> tuple[str, str]:
    p = Path(path)
    return str(p.with_suffix("")), p.suffix


def output_for(input_path: str, out_dir: Optional[str], suffix: str, ext: str) -> str:
    src = Path(input_path)
    directory = Path(out_dir).expanduser() if out_dir else src.parent
    ensure_dir(directory)
    ext = ext if ext.startswith(".") else "." + ext
    return str(unique_path(directory / f"{src.stem}{suffix}{ext}"))


def output_dir_for(input_path: str, out_dir: Optional[str]) -> str:
    return str(Path(out_dir).expanduser()) if out_dir else str(Path(input_path).parent)


def is_video_file(path: str) -> bool:
    return Path(path).suffix.lower() in VIDEO_EXTENSIONS


def is_audio_file(path: str) -> bool:
    return Path(path).suffix.lower() in AUDIO_EXTENSIONS


def is_image_file(path: str) -> bool:
    return Path(path).suffix.lower() in IMAGE_EXTENSIONS


def list_media(folder: str, recursive: bool = False,
               kinds: Optional[Iterable[str]] = None) -> List[str]:
    """列出文件夹中的媒体文件（按自然顺序）。kinds: video/audio/image。"""
    root = Path(folder).expanduser()
    if not root.is_dir():
        return []
    wanted = set(kinds or ["video", "audio", "image"])
    allowed = set()
    if "video" in wanted:
        allowed |= VIDEO_EXTENSIONS
    if "audio" in wanted:
        allowed |= AUDIO_EXTENSIONS
    if "image" in wanted:
        allowed |= IMAGE_EXTENSIONS
    iterator = root.rglob("*") if recursive else root.glob("*")
    files = [str(p) for p in iterator if p.is_file() and p.suffix.lower() in allowed]
    files.sort(key=lambda x: natural_key(os.path.relpath(x, str(root))))
    return files


def open_in_file_manager(path: str, reveal: bool = False) -> None:
    """在 Finder / 资源管理器中打开文件或文件夹。"""
    if not path:
        return
    p = Path(path).expanduser()
    if not p.exists():
        p = p.parent
    try:
        if is_macos():
            if reveal and p.is_file():
                subprocess.Popen(["open", "-R", str(p)])
            else:
                subprocess.Popen(["open", str(p if p.is_dir() else p.parent)])
        elif is_windows():
            # 直接打开所在文件夹，避免 explorer /select 参数在不同版本上的差异
            os.startfile(str(p if p.is_dir() else p.parent))  # type: ignore[attr-defined]
        else:
            subprocess.Popen(["xdg-open", str(p if p.is_dir() else p.parent)])
    except Exception:
        pass


def temp_dir() -> Path:
    base = Path(tempfile.gettempdir()) / "ATV"
    return ensure_dir(base)


def quote_cmd(args: Sequence[str]) -> str:
    """用于界面展示的命令行。"""
    def q(a: str) -> str:
        a = str(a)
        if not a:
            return '""'
        if re.search(r"[\s\"'&|<>^()$`]", a):
            return '"' + a.replace('"', '\\"') + '"'
        return a
    return " ".join(q(a) for a in args)


def short_path(path: str, limit: int = 52) -> str:
    if len(path) <= limit:
        return path
    return path[: max(8, limit // 2 - 1)] + "…" + path[-limit // 2:]


def open_path(path: str) -> None:
    open_in_file_manager(path, reveal=False)
