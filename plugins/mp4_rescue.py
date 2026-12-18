"""额外功能 2：MP4 急救。

针对“下载/复制中断导致文件尾部 moov 索引被截断”的 MP4：
保留索引完整、数据完整的轨道，生成一个新的 MP4；损坏的轨道会被丢弃。
原文件不会被修改。

这里展示了两件扩展能力：
  * Feature + FileField 生成完整 GUI；
  * build_python_task() 让补丁可以执行非 FFmpeg 的 Python 文件操作任务。
"""
from __future__ import annotations

import os
import shutil
import struct
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from atv.api import (
    BoolField, ChoiceField, Feature, FeatureContext, FileField, Section,
    TaskCancelled, TaskSpec, TextField, ValidationError, build_python_task,
    ensure_dir, safe_stem, unique_path,
)

API_VERSION = 1
NAME = "MP4 急救"

_NO_WINDOW = 0x08000000 if os.name == "nt" else 0
MB = 1024 * 1024


class Mp4Error(Exception):
    pass


@dataclass
class Box:
    typ: str
    start: int
    size: int
    header: int

    @property
    def end(self) -> int:
        return self.start + self.size


@dataclass
class TrackInfo:
    kind: str = "轨道"
    handler: str = ""
    codec: str = ""
    duration: float = 0.0
    width: int = 0
    height: int = 0
    complete: bool = False
    reason: str = ""
    box: Optional[Box] = None
    data: bytes = b""

    def label(self) -> str:
        parts = [self.kind]
        if self.codec:
            parts.append(self.codec)
        if self.width and self.height:
            parts.append(f"{self.width}×{self.height}")
        if self.duration:
            parts.append(_duration_text(self.duration))
        if not self.complete and self.reason:
            parts.append(self.reason)
        return " · ".join(parts)


@dataclass
class Diagnosis:
    ok: bool = False
    complete: bool = False
    repairable: bool = False
    error: str = ""
    file_size: int = 0
    moov_start: int = 0
    moov_size: int = 0
    missing: int = 0
    tracks: List[TrackInfo] = field(default_factory=list)
    keep: List[TrackInfo] = field(default_factory=list)
    drop: List[TrackInfo] = field(default_factory=list)
    new_moov: bytes = b""
    new_size: int = 0

    def summary(self) -> str:
        if self.error:
            return self.error
        if self.complete:
            return "文件结构完整，索引没有被截断。"
        kept = "、".join(t.label() for t in self.keep) or "无"
        dropped = "、".join(t.label() for t in self.drop) or "无"
        return (f"moov 索引缺 {self.missing:,} 字节；"
                f"可保留：{kept}；将丢弃：{dropped}")


def _duration_text(seconds: float) -> str:
    seconds = int(max(0, seconds))
    h, m, s = seconds // 3600, (seconds % 3600) // 60, seconds % 60
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"


def _size_text(num: int) -> str:
    if num >= 1024 ** 3:
        return f"{num / 1024 ** 3:.2f} GB"
    return f"{num / 1024 ** 2:.1f} MB"


def _u32(buf: bytes, offset: int) -> int:
    return int.from_bytes(buf[offset:offset + 4], "big")


def _u64(buf: bytes, offset: int) -> int:
    return int.from_bytes(buf[offset:offset + 8], "big")


def _read_box_header(f, pos: int, file_size: int) -> Optional[Box]:
    f.seek(pos)
    head = f.read(16)
    if len(head) < 8:
        return None
    size = int.from_bytes(head[0:4], "big")
    typ = head[4:8].decode("latin1", "replace")
    header = 8
    if size == 1:
        if len(head) < 16:
            return None
        size = int.from_bytes(head[8:16], "big")
        header = 16
    elif size == 0:
        size = file_size - pos
    if size < header:
        raise Mp4Error(f"非法 MP4 box：{typ} @ {pos}")
    return Box(typ, pos, size, header)


def _top_boxes(path: str) -> Tuple[List[Box], int]:
    file_size = os.path.getsize(path)
    boxes: List[Box] = []
    pos = 0
    with open(path, "rb") as f:
        while pos + 8 <= file_size:
            box = _read_box_header(f, pos, file_size)
            if box is None:
                break
            boxes.append(box)
            if box.end <= pos:
                break
            pos = box.end
    return boxes, file_size


def _iter_mem_boxes(data: bytes, start: int, end: int, base: int) -> List[Box]:
    out: List[Box] = []
    pos = start
    end = min(end, len(data))
    while pos + 8 <= end:
        size = int.from_bytes(data[pos:pos + 4], "big")
        typ = data[pos + 4:pos + 8].decode("latin1", "replace")
        header = 8
        if size == 1:
            if pos + 16 > len(data):
                break
            size = int.from_bytes(data[pos + 8:pos + 16], "big")
            header = 16
        elif size == 0:
            size = len(data) - pos
        if size < header:
            break
        out.append(Box(typ, base + pos, size, header))
        pos += size
    return out


def _child(data: bytes, parent: Box, base: int, typ: str) -> Optional[Box]:
    start = parent.start - base + parent.header
    end = min(parent.end - base, len(data))
    for box in _iter_mem_boxes(data, start, end, base):
        if box.typ == typ:
            return box
    return None


def _payload_start(box: Box, base: int) -> int:
    return box.start - base + box.header


def _find_path(data: bytes, parent: Box, base: int,
               path: Tuple[str, ...]) -> Optional[Box]:
    cur = parent
    for name in path:
        nxt = _child(data, cur, base, name)
        if nxt is None:
            return None
        cur = nxt
    return cur


def _handler(box: Optional[Box], data: bytes, base: int) -> str:
    if box is None:
        return ""
    off = _payload_start(box, base) + 8
    if off + 4 > len(data):
        return ""
    return data[off:off + 4].decode("latin1", "replace")


def _codec(box: Optional[Box], data: bytes, base: int) -> str:
    if box is None:
        return ""
    off = _payload_start(box, base) + 12
    if off + 4 > len(data):
        return ""
    return data[off:off + 4].decode("latin1", "replace")


def _track_id(box: Optional[Box], data: bytes, base: int) -> int:
    if box is None:
        return 0
    off = _payload_start(box, base)
    version = data[off] if off < len(data) else 0
    try:
        if version == 1:
            return _u32(data, off + 4 + 8 + 8)
        return _u32(data, off + 4 + 4 + 4)
    except Exception:
        return 0


def _track_size(box: Optional[Box], data: bytes, base: int) -> Tuple[int, int]:
    if box is None:
        return 0, 0
    off = _payload_start(box, base)
    version = data[off] if off < len(data) else 0
    try:
        base_off = off + (88 if version == 1 else 76)
        width = _u32(data, base_off) >> 16
        height = _u32(data, base_off + 4) >> 16
        return width, height
    except Exception:
        return 0, 0


def _media_duration(box: Optional[Box], data: bytes, base: int) -> float:
    if box is None:
        return 0.0
    off = _payload_start(box, base)
    version = data[off] if off < len(data) else 0
    try:
        if version == 1:
            timescale = _u32(data, off + 4 + 8 + 8)
            duration = _u64(data, off + 4 + 8 + 8 + 4)
        else:
            timescale = _u32(data, off + 4 + 4 + 4)
            duration = _u32(data, off + 4 + 4 + 4 + 4)
        return duration / timescale if timescale else 0.0
    except Exception:
        return 0.0


def _stsz_count(box: Box, data: bytes, base: int) -> int:
    return _u32(data, _payload_start(box, base) + 8)


def _entry_count(box: Box, data: bytes, base: int) -> int:
    return _u32(data, _payload_start(box, base) + 4)


def _validate_track(trak: Box, data: bytes, base: int,
                    file_size: int) -> TrackInfo:
    info = TrackInfo(box=trak)
    tkhd = _child(data, trak, base, "tkhd")
    mdia = _child(data, trak, base, "mdia")
    info.kind = "轨道"
    if mdia:
        hdlr_box = _child(data, mdia, base, "hdlr")
        info.handler = _handler(hdlr_box, data, base)
        info.kind = {
            "vide": "视频", "soun": "音频", "subt": "字幕",
            "text": "字幕", "sbtl": "字幕",
        }.get(info.handler, "数据")
        info.width, info.height = _track_size(tkhd, data, base)
        mdhd = _child(data, mdia, base, "mdhd")
        info.duration = _media_duration(mdhd, data, base)
        minf = _child(data, mdia, base, "minf")
        stbl = _child(data, minf, base, "stbl") if minf else None
        if stbl:
            info.codec = _codec(_child(data, stbl, base, "stsd"), data, base)
    if not trak.end <= file_size:
        info.reason = "轨道索引被截断"
        return info
    if not mdia:
        info.reason = "缺少 mdia"
        return info
    stbl = None
    minf = _child(data, mdia, base, "minf")
    if minf:
        stbl = _child(data, minf, base, "stbl")
    if stbl is None:
        info.reason = "缺少 stbl"
        return info
    stsz = _child(data, stbl, base, "stsz")
    stsc = _child(data, stbl, base, "stsc")
    co64 = _child(data, stbl, base, "co64")
    stco = _child(data, stbl, base, "stco")
    chunk_box = co64 or stco
    if any(box is None for box in (stsz, stsc, chunk_box)):
        info.reason = "缺少索引表"
        return info
    assert stsz and stsc and chunk_box
    for name, box in (("stsz", stsz), ("stsc", stsc), ("chunk", chunk_box)):
        if box.end > file_size:
            info.reason = f"{name} 索引被截断"
            return info
    try:
        samples = _stsz_count(stsz, data, base)
        chunks = _entry_count(chunk_box, data, base)
        entries = _entry_count(stsc, data, base)
        if entries <= 0 or chunks <= 0 or samples <= 0:
            info.reason = "索引表为空"
            return info
        # 校验 STSC 覆盖的样本总数与 STSZ 一致
        total = 0
        prev_first = 1
        for i in range(entries):
            off = _payload_start(stsc, base) + 8 + i * 12
            first = _u32(data, off)
            per = _u32(data, off + 4)
            nxt = chunks + 1
            if i + 1 < entries:
                nxt = _u32(data, _payload_start(stsc, base) + 8 + (i + 1) * 12)
            if first < prev_first or first > chunks + 1 or per <= 0:
                info.reason = "STSC 索引异常"
                return info
            total += (min(nxt, chunks + 1) - first) * per
            prev_first = first
        if total != samples:
            info.reason = "STSC/STSZ 样本数不一致"
            return info
    except Exception:
        info.reason = "索引表读取失败"
        return info
    info.complete = True
    return info


def analyze_mp4(path: str) -> Diagnosis:
    try:
        boxes, file_size = _top_boxes(path)
    except Exception as exc:
        return Diagnosis(error=f"无法读取 MP4：{exc}", file_size=os.path.getsize(path))
    diag = Diagnosis(file_size=file_size)
    moov = next((b for b in boxes if b.typ == "moov"), None)
    mdat = next((b for b in boxes if b.typ == "mdat"), None)
    if any(b.typ == "moof" for b in boxes):
        diag.error = "这是分片 MP4（moof），当前急救功能暂不支持。"
        return diag
    if moov is None:
        diag.error = "没有找到 moov 索引。文件可能不是 MP4，或索引完全丢失。"
        return diag
    if any(b.typ in ("moof", "mvex") for b in boxes):
        diag.error = "这是分片 MP4，当前急救功能暂不支持。"
        return diag
    diag.moov_start, diag.moov_size = moov.start, moov.size
    if moov.end <= file_size:
        diag.tracks = _all_tracks(path, moov, file_size)
        diag.keep = [t for t in diag.tracks if t.complete]
        if all(t.complete for t in diag.tracks):
            diag.complete = True
            diag.ok = True
        else:
            diag.error = ("moov 完整，但轨道索引表存在异常；"
                          "本工具目前只处理文件尾部被截断的 MP4。")
        return diag
    if mdat is None or mdat.start >= moov.start:
        diag.error = "moov 被截断，且媒体数据不在 moov 之前，无法仅靠截断修复。"
        return diag
    diag.missing = moov.end - file_size
    available = file_size - moov.start
    with open(path, "rb") as f:
        f.seek(moov.start)
        data = f.read(available)
    children = _iter_mem_boxes(data, moov.header, len(data), moov.start)
    mvhd = next((b for b in children if b.typ == "mvhd"), None)
    if mvhd is None or mvhd.end > file_size:
        diag.error = "moov 中的 mvhd 也被截断，无法重建。"
        return diag
    trak_boxes = [b for b in children if b.typ == "trak"]
    if not trak_boxes:
        diag.error = "moov 中没有找到轨道。"
        return diag
    diag.tracks = [_validate_track(b, data, moov.start, file_size) for b in trak_boxes]
    diag.keep = [t for t in diag.tracks if t.complete]
    diag.drop = [t for t in diag.tracks if not t.complete]
    if not diag.keep:
        diag.error = "所有轨道的索引都不完整，无法抢救。"
        return diag
    # 新 moov = 原 mvhd + 所有完整轨道（丢弃不完整轨道）
    mvhd_bytes = data[mvhd.start - moov.start:mvhd.end - moov.start]
    payload = bytearray(mvhd_bytes)
    for track in diag.keep:
        assert track.box is not None
        start = track.box.start - moov.start
        end = track.box.end - moov.start
        payload += data[start:end]
    new_moov = struct.pack(">I", 8 + len(payload)) + b"moov" + bytes(payload)
    diag.new_moov = new_moov
    diag.new_size = moov.start + len(new_moov)
    diag.repairable = diag.new_size < file_size
    diag.ok = True
    if not diag.repairable:
        diag.error = "没有可删除的损坏轨道，无法修复。"
    return diag


def _all_tracks(path: str, moov: Box, file_size: int) -> List[TrackInfo]:
    available = min(moov.size, file_size - moov.start)
    with open(path, "rb") as f:
        f.seek(moov.start)
        data = f.read(available)
    children = _iter_mem_boxes(data, moov.header, len(data), moov.start)
    return [_validate_track(b, data, moov.start, file_size)
            for b in children if b.typ == "trak"]


def _try_clone(src: str, dst: str, log) -> bool:
    if sys.platform != "darwin":
        return False
    try:
        proc = subprocess.run(
            ["cp", "-c", src, dst], stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, timeout=120,
        )
        if proc.returncode == 0 and os.path.isfile(dst):
            log("已使用 APFS 克隆复制源文件（几乎不占额外空间）。")
            return True
    except Exception:
        pass
    try:
        if os.path.exists(dst):
            os.remove(dst)
    except OSError:
        pass
    return False


def _copy_with_progress(src: str, dst: str, progress, log,
                        cancelled) -> None:
    total = os.path.getsize(src)
    free = shutil.disk_usage(os.path.dirname(dst)).free
    need = total + 64 * MB
    if free < need:
        raise RuntimeError(
            f"磁盘空间不足：需要约 {need / 1024 ** 3:.1f} GB，"
            f"当前只有 {free / 1024 ** 3:.1f} GB。")
    log(f"正在复制源文件（{total / 1024 ** 3:.2f} GB）…")
    copied = 0
    with open(src, "rb") as fi, open(dst, "wb") as fo:
        while True:
            if cancelled():
                raise TaskCancelled()
            chunk = fi.read(8 * MB)
            if not chunk:
                break
            fo.write(chunk)
            copied += len(chunk)
            progress(0.05 + 0.72 * copied / max(1, total),
                     f"复制中 {copied / max(1, total):.0%} · "
                     f"{copied / 1024 ** 3:.2f}/{total / 1024 ** 3:.2f} GB")


def _verify(path: str, ffmpeg: str, log) -> None:
    if not ffmpeg:
        log("未找到 FFmpeg，跳过修复后验证。")
        return
    log("验证修复后的文件（解码 1 秒）…")
    cmd = [ffmpeg, "-hide_banner", "-v", "error", "-nostdin",
           "-ss", "0", "-i", path, "-t", "1", "-f", "null", "-"]
    try:
        proc = subprocess.run(
            cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
            stderr=subprocess.PIPE, timeout=90,
            creationflags=_NO_WINDOW if os.name == "nt" else 0,
        )
    except subprocess.TimeoutExpired:
        raise RuntimeError("验证超时")
    if proc.returncode != 0:
        tail = proc.stderr.decode("utf-8", "replace").strip().splitlines()[-4:]
        raise RuntimeError("修复后验证失败：" + "\n".join(tail))


def _make_action(src: str, dst: str, diag: Diagnosis, verify: bool,
                 ffmpeg: str):
    def action(task: TaskSpec, progress, log, cancelled) -> None:
        if cancelled():
            raise TaskCancelled()
        progress(0.02, "分析完成")
        log(diag.summary())
        if not _try_clone(src, dst, log):
            _copy_with_progress(src, dst, progress, log, cancelled)
        if cancelled():
            raise TaskCancelled()
        progress(0.82, "重建 moov 索引…")
        log(f"重建索引：保留 {len(diag.keep)} 条轨道，丢弃 {len(diag.drop)} 条。")
        try:
            with open(dst, "r+b") as f:
                f.seek(diag.moov_start)
                f.write(diag.new_moov)
                f.truncate(diag.new_size)
        except Exception:
            raise
        progress(0.9, "验证输出…")
        if verify:
            _verify(dst, ffmpeg, log)
        progress(1.0, "修复完成")
        log(f"输出：{dst}")
        log(f"大小：{_size_text(os.path.getsize(dst))} "
            f"（原文件 {_size_text(diag.file_size)}）")
        if diag.drop:
            log("注意：损坏轨道的音视频数据没有保留。")
    return action


def _diagnose_action(diag: Diagnosis):
    def action(task: TaskSpec, progress, log, cancelled) -> None:
        progress(0.1, "分析完成")
        log(diag.summary())
        if diag.complete:
            log("文件结构完整，无需修复。")
        else:
            for track in diag.tracks:
                log(f"  · {track.label()}")
            log("运行“只保留完整轨道”模式可以生成修复副本。")
        progress(1.0, "诊断完成")
    return action


class Mp4RescueFeature(Feature):
    id = "extra_mp4_rescue"
    name = "MP4 急救"
    summary = "修复被截断的 MP4，保留完整轨道"
    group = "额外功能"
    order = 20
    version = "1.0"
    notes = ("用于下载/复制中断导致的 MP4：文件尾部 moov 索引缺了一部分，"
             "FFmpeg 报 STSC/STCO 或 Invalid data。程序会保留索引完整的轨道，"
             "丢弃损坏轨道，生成新的 MP4；原文件不会被修改。只支持 moov 在文件末尾的普通 MP4。")

    fields = [
        Section("输入"),
        FileField("input", "损坏的 MP4", mode="open", required=True,
                  filetypes=[("MP4 / MOV", "*.mp4 *.mov *.m4v"),
                             ("所有文件", "*.*")]),
        FileField("out_dir", "输出文件夹", mode="dir",
                  help="留空则输出到源文件旁边。原文件不会被修改。"),
        Section("处理方式"),
        ChoiceField("mode", "模式", [
            ("salvage", "只保留完整轨道，生成修复副本（推荐）"),
            ("diagnose", "只诊断，不写文件"),
        ], "salvage"),
        BoolField("verify", "修复后解码 1 秒验证", True),
        TextField("suffix", "输出文件名后缀", "_rescued",
                  help="例如 视频_rescued.mp4。"),
    ]

    def validate(self, values: Dict[str, Any]) -> Optional[str]:
        error = super().validate(values)
        if error:
            return error
        src = str(values.get("input") or "")
        if not Path(src).is_file():
            return "请选择存在的 MP4 文件"
        if Path(src).suffix.lower() not in (".mp4", ".mov", ".m4v"):
            return "仅支持 MP4 / MOV / M4V"
        if os.path.getsize(src) < 1024:
            return "文件太小，可能不是有效的 MP4"
        return None

    def build_tasks(self, ctx: FeatureContext, values: Dict[str, Any]) -> List[TaskSpec]:
        src = str(values.get("input") or "")
        try:
            diag = analyze_mp4(src)
        except Exception as exc:
            raise ValidationError(f"分析失败：{exc}")
        if diag.error:
            raise ValidationError(diag.error)
        mode = str(values.get("mode") or "salvage")
        preview = f"[ATV 文件操作] MP4 急救：{diag.summary()}"
        if mode == "diagnose":
            return [build_python_task(
                _diagnose_action(diag), None, "MP4 诊断",
                preview=preview,
            )]
        if diag.complete:
            raise ValidationError("文件结构完整，不需要修复。")
        if not diag.repairable:
            raise ValidationError(diag.error or "无法修复")
        out_dir = ctx.out_dir(str(values.get("out_dir") or ""), src)
        ensure_dir(out_dir)
        suffix = str(values.get("suffix") or "_rescued")
        suffix = "".join(ch for ch in suffix if ch not in '\\/:*?"<>|')
        out = str(unique_path(
            Path(out_dir) / f"{safe_stem(Path(src).stem)}{suffix}.mp4"))
        action = _make_action(src, out, diag, bool(values.get("verify", True)),
                              ctx.ffmpeg)
        title = f"MP4 急救 · {Path(src).name} · 保留 {len(diag.keep)} 轨"
        return [build_python_task(
            action, out, title, preview=preview,
            cleanup_on_failure=True,
        )]


FEATURES = [Mp4RescueFeature()]
