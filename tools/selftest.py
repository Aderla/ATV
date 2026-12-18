#!/usr/bin/env python3
r"""ATV 无界面自检：验证 FFmpeg、媒体探测、额外功能批量合成。

    python3 tools/selftest.py
    python tools\selftest.py        (Windows)
"""
from __future__ import annotations

import argparse
import os
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
try:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    sys.stderr.reconfigure(encoding="utf-8", errors="replace")
except Exception:
    pass

from atv.api import FeatureContext  # noqa: E402
from atv.ffmpeg import find_ffmpeg, ffmpeg_version, probe  # noqa: E402
from atv.jobs import JobRunner  # noqa: E402
from atv.plugins import load_plugins  # noqa: E402


def run(cmd, timeout=120):
    return subprocess.run(cmd, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=timeout)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--keep", action="store_true", help="保留测试文件")
    args = parser.parse_args()

    print("ATV 自检")
    print("程序目录：", ROOT)
    ffmpeg = find_ffmpeg()
    if not ffmpeg:
        print("✗ 找不到 FFmpeg。请把它放到 bin/<平台>/ 或点击设置指定路径。")
        return 1
    print("✓ FFmpeg：", ffmpeg)
    print("  版本：", ffmpeg_version(ffmpeg) or "未知")

    work = Path(tempfile.mkdtemp(prefix="atv_selftest_"))
    try:
        cover = work / "cover.png"
        audio = work / "tone.m4a"
        out = work / "out"
        out.mkdir()
        gen1 = run([ffmpeg, "-hide_banner", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "color=c=0x2f6fe0:s=1280x720",
                    "-frames:v", "1", str(cover)])
        gen2 = run([ffmpeg, "-hide_banner", "-y", "-loglevel", "error",
                    "-f", "lavfi", "-i", "sine=frequency=440:sample_rate=44100",
                    "-t", "2", "-c:a", "aac", "-b:a", "128k", str(audio)])
        if gen1.returncode or gen2.returncode:
            print("✗ 生成测试素材失败")
            print((gen1.stdout + gen2.stdout).decode("utf-8", "replace")[-3000:])
            return 1
        info = probe(str(audio), None, ffmpeg)
        print(f"✓ 探测音频：{info.duration:.2f}s / {info.acodec} / {info.sample_rate}Hz")

        ctx = FeatureContext(ffmpeg=ffmpeg, settings={}, logger=print)
        plugins, errors = load_plugins(ROOT / "plugins", ctx, print)
        feature = next((p for p in plugins if p.id == "extra_audio_image_batch"), None)
        if feature is None:
            print("✗ 没有加载到额外功能 extra_audio_image_batch")
            for error in errors:
                print(error)
            return 1
        values = feature.defaults()
        values.update(dict(source="files", files=[str(audio)], folder="",
                           recursive=False, out_dir=str(out), image=str(cover),
                           size="1920x1080", size_custom="", fit="pad", fps="30",
                           vcodec="h264", crf=28, preset="ultrafast",
                           abitrate="128k", container="mp4", faststart=True,
                           suffix="", skip_existing=False))
        error = feature.validate(values)
        if error:
            print("✗ 参数校验失败：", error)
            return 1
        tasks = feature.build_tasks(ctx, values)
        if not tasks:
            print("✗ 没有生成任务")
            return 1
        print(f"✓ 生成任务：{len(tasks)} 个")

        runner = JobRunner()
        runner.start(tasks, ffmpeg)
        finished = None
        deadline = time.time() + 120
        while runner.running and time.time() < deadline:
            try:
                while True:
                    event = runner.events.get_nowait()
                    if event.kind == "finished":
                        finished = event.data
                    elif event.kind == "task_done":
                        print("  ·", "成功" if event.data.get("ok") else "失败",
                              event.data.get("message"))
            except Exception:
                pass
            time.sleep(0.05)
        while True:
            try:
                event = runner.events.get_nowait()
                if event.kind == "finished":
                    finished = event.data
            except Exception:
                break
        if finished is None:
            print("✗ 任务超时")
            return 1
        if finished.get("failed") or not finished.get("ok"):
            print("✗ 任务失败：", finished)
            return 1
        result = Path(tasks[0].output)
        if not result.exists():
            print("✗ 输出文件不存在：", result)
            return 1
        out_info = probe(str(result), None, ffmpeg)
        print(f"✓ 输出：{result.name}  {out_info.duration:.2f}s  "
              f"{out_info.width}x{out_info.height}  视频={out_info.has_video}  "
              f"音频={out_info.has_audio}  {out_info.size / 1024:.1f} KB")
        if not (out_info.has_video and out_info.has_audio):
            print("✗ 输出缺少视频或音频流")
            return 1
        if not out_info.duration or abs(out_info.duration - 2.0) > 0.3:
            print("✗ 输出时长不正确")
            return 1
        print("\n全部通过 ✓")
        return 0
    except Exception as exc:
        import traceback
        traceback.print_exc()
        print("✗ 自检异常：", exc)
        return 1
    finally:
        if args.keep:
            print("测试文件保留在：", work)
        else:
            shutil.rmtree(work, ignore_errors=True)


if __name__ == "__main__":
    raise SystemExit(main())
