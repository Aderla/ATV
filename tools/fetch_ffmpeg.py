#!/usr/bin/env python3
r"""下载缺失平台的 FFmpeg 到 ATV/bin/<platform>/。

程序已内置 macOS (Apple 芯片) 与 Windows 64 位的 FFmpeg；
Intel Mac / Linux 可运行本脚本补齐，或自行把 ffmpeg 放到对应目录。

用法：
    python3 tools/fetch_ffmpeg.py            # 当前平台
    python3 tools/fetch_ffmpeg.py --force    # 重新下载并覆盖
    python3 tools/fetch_ffmpeg.py --list     # 查看支持的平台
"""
from __future__ import annotations

import argparse
import os
import platform
import shutil
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

# 这些包都是静态构建，解包后包含单个 ffmpeg 可执行文件。
PACKAGES = {
    "macos-arm64": ("@drbearzay/ffmpeg-darwin-arm64", "8.0.1", "ffmpeg",
                    "osxexperts / FFmpeg 8.0"),
    "macos-x86_64": ("@drbearzay/ffmpeg-darwin-x64", "8.0.1", "ffmpeg",
                     "osxexperts / FFmpeg 8.0"),
    "windows-x86_64": ("@drbearzay/ffmpeg-win32-x64", "8.0.1", "ffmpeg.exe",
                       "FFmpeg 8.0 full build"),
    "linux-x86_64": ("@seydx/node-av-ffmpeg-linux-x64", "7.1.0", "ffmpeg",
                     "node-av / FFmpeg 7.1"),
    "linux-arm64": ("@seydx/node-av-ffmpeg-linux-arm64", "7.1.0", "ffmpeg",
                    "node-av / FFmpeg 7.1"),
}


def platform_key() -> str:
    machine = platform.machine().lower()
    if sys.platform == "darwin":
        return "macos-arm64" if machine in ("arm64", "aarch64") else "macos-x86_64"
    if sys.platform.startswith("win"):
        return "windows-x86_64"
    if sys.platform.startswith("linux"):
        return "linux-arm64" if machine in ("aarch64", "arm64") else "linux-x86_64"
    return f"{sys.platform}-{machine}"


def tarball_url(package: str, version: str) -> str:
    name = package.split("/")[-1]
    return f"https://registry.npmjs.org/{package}/-/{name}-{version}.tgz"


def download(url: str, target: Path) -> None:
    req = urllib.request.Request(url, headers={
        "User-Agent": "ATV/1.0 (+ffmpeg-setup)",
        "Accept": "application/octet-stream",
    })
    with urllib.request.urlopen(req, timeout=120) as response, open(target, "wb") as fh:
        total = int(response.headers.get("Content-Length") or 0)
        done = 0
        while True:
            chunk = response.read(1024 * 256)
            if not chunk:
                break
            fh.write(chunk)
            done += len(chunk)
            if total:
                pct = done * 100 / total
                sys.stderr.write(f"\r下载中… {pct:5.1f}%  {done / 1048576:6.1f}/{total / 1048576:.1f} MB")
            else:
                sys.stderr.write(f"\r下载中… {done / 1048576:6.1f} MB")
            sys.stderr.flush()
    sys.stderr.write("\n")


def extract_binary(tarball: Path, exe_name: str, target: Path) -> None:
    target.parent.mkdir(parents=True, exist_ok=True)
    found = None
    with tarfile.open(tarball, "r:gz") as tar:
        for member in tar.getmembers():
            if not member.isfile():
                continue
            if Path(member.name).name == exe_name:
                found = member
                break
        if found is None:
            raise RuntimeError(f"压缩包中没有找到 {exe_name}")
        source = tar.extractfile(found)
        if source is None:
            raise RuntimeError("无法读取压缩包内容")
        with open(target, "wb") as fh:
            shutil.copyfileobj(source, fh)
    if not target.name.lower().endswith(".exe"):
        target.chmod(0o755)


def main() -> int:
    parser = argparse.ArgumentParser(description="下载 FFmpeg 到 ATV/bin")
    parser.add_argument("--platform", default=platform_key(),
                        choices=sorted(PACKAGES), help="目标平台")
    parser.add_argument("--force", action="store_true", help="覆盖已有文件")
    parser.add_argument("--list", action="store_true", help="列出支持的平台")
    args = parser.parse_args()

    if args.list:
        for key, (pkg, ver, exe, note) in sorted(PACKAGES.items()):
            print(f"{key:16s} {pkg}@{ver}  ({note})")
        return 0

    key = args.platform
    if key not in PACKAGES:
        print(f"不支持的平台：{key}", file=sys.stderr)
        return 1
    pkg, version, exe_name, note = PACKAGES[key]
    root = Path(__file__).resolve().parent.parent
    target = root / "bin" / key / exe_name
    if target.exists() and not args.force:
        print(f"已存在：{target}\n如需重新下载，请加 --force")
        return 0

    url = tarball_url(pkg, version)
    print(f"平台：{key}\n来源：{url}\n目标：{target}")
    tmp_dir = Path(tempfile.mkdtemp(prefix="atv_ffmpeg_"))
    tarball = tmp_dir / "ffmpeg.tgz"
    try:
        download(url, tarball)
        print("解包中…")
        extract_binary(tarball, exe_name, target)
        source_note = target.parent / "SOURCE.txt"
        source_note.write_text(
            f"Package: {pkg}@{version}\nURL: {url}\nBuild: {note}\n"
            f"Platform: {key}\nDownloaded by ATV tools/fetch_ffmpeg.py\n",
            encoding="utf-8")
        print(f"完成：{target}")
        if key == platform_key():
            import subprocess
            try:
                out = subprocess.run([str(target), "-hide_banner", "-version"],
                                     stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                                     timeout=20)
                first = out.stdout.decode("utf-8", "replace").splitlines()
                print(first[0] if first else "（无法读取版本）")
            except Exception as exc:
                print(f"警告：文件已下载，但执行失败：{exc}", file=sys.stderr)
                return 2
        return 0
    except Exception as exc:
        print(f"\n下载失败：{exc}", file=sys.stderr)
        print("可以手动下载 FFmpeg 静态构建，把可执行文件放到：\n  " + str(target),
              file=sys.stderr)
        return 1
    finally:
        shutil.rmtree(tmp_dir, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
