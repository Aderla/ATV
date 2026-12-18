"""后台任务执行器：逐条运行 ffmpeg，解析进度，支持取消。"""
from __future__ import annotations

import os
import queue
import re
import subprocess
import threading
import time
import traceback
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence

from .api import TaskCancelled, TaskSpec
from .util import ensure_dir, is_windows, quote_cmd


@dataclass
class RunEvent:
    kind: str
    data: Dict[str, Any] = field(default_factory=dict)


def _no_window_kwargs() -> Dict[str, Any]:
    if is_windows():
        return {"creationflags": 0x08000000}
    return {}


class JobRunner:
    """在后台线程中顺序执行任务；UI 通过 events 队列轮询。"""

    def __init__(self) -> None:
        self.events: "queue.Queue[RunEvent]" = queue.Queue()
        self._thread: Optional[threading.Thread] = None
        self._cancel = threading.Event()
        self._proc: Optional[subprocess.Popen] = None
        self._lock = threading.Lock()

    # ---- 对外接口 ----
    @property
    def running(self) -> bool:
        return self._thread is not None and self._thread.is_alive()

    def start(self, tasks: Sequence[TaskSpec], ffmpeg: str,
              cwd: Optional[str] = None) -> None:
        if self.running:
            raise RuntimeError("已有任务正在运行")
        if not tasks:
            raise RuntimeError("没有可执行的任务")
        self._cancel.clear()
        self._thread = threading.Thread(
            target=self._worker, args=(list(tasks), ffmpeg, cwd),
            name="ATV-JobRunner", daemon=True,
        )
        self._thread.start()

    def cancel(self) -> None:
        self._cancel.set()
        with self._lock:
            proc = self._proc
        if proc is not None and proc.poll() is None:
            try:
                proc.terminate()
            except Exception:
                pass

    # ---- 内部 ----
    def _emit(self, kind: str, **data: Any) -> None:
        self.events.put(RunEvent(kind, data))

    def _write_temp(self, task: TaskSpec) -> None:
        for path, content in (task.writes or {}).items():
            p = Path(path)
            ensure_dir(p.parent)
            with open(p, "w", encoding="utf-8") as fh:
                fh.write(content)

    def _cleanup_temp(self, task: TaskSpec) -> None:
        for path in list((task.writes or {}).keys()):
            try:
                os.remove(path)
            except OSError:
                pass

    def _worker(self, tasks: List[TaskSpec], ffmpeg: str,
                cwd: Optional[str]) -> None:
        weights: List[float] = []
        known = [t.duration for t in tasks if t.duration and t.duration > 0]
        fallback = (sum(known) / len(known)) if known else 1.0
        for t in tasks:
            weights.append(float(t.duration) if t.duration and t.duration > 0 else fallback)
        total_weight = sum(weights) or float(len(tasks))
        completed_weight = 0.0
        ok_count = 0
        fail_count = 0
        canceled = False
        outputs: List[str] = []
        failures: List[str] = []

        for index, task in enumerate(tasks):
            if self._cancel.is_set():
                canceled = True
                break
            output = task.output or ""
            if output:
                ensure_dir(Path(output).parent)
            title = task.title or f"任务 {index + 1}"
            started = time.time()
            returncode = -1
            stderr_tail: List[str] = []
            if task.action is not None:
                command_text = task.preview or f"[ATV 文件操作] {title}"
                if len(command_text) > 4000:
                    command_text = command_text[:4000] + " …（已截断）"
                self._emit("task_start", index=index, total=len(tasks), title=title,
                           command=command_text, output=output, cwd=cwd or "")
                last_action_emit = 0.0
                try:
                    self._write_temp(task)

                    def action_progress(fraction: float, message: str = "") -> None:
                        nonlocal last_action_emit
                        now = time.time()
                        try:
                            value = max(0.0, min(1.0, float(fraction)))
                        except (TypeError, ValueError):
                            value = 0.0
                        if now - last_action_emit < 0.1 and value < 0.999:
                            return
                        last_action_emit = now
                        frac = completed_weight + weights[index] * value
                        self._emit("progress", index=index,
                                   fraction=min(1.0, frac / total_weight),
                                   current_time=0.0, duration=None,
                                   elapsed=now - started, speed="",
                                   message=str(message or ""))

                    def action_log(message: str) -> None:
                        text = str(message or "").rstrip()
                        if text:
                            self._emit("log", text=text)

                    task.action(task, action_progress, action_log,
                                self._cancel.is_set)
                    returncode = 0
                except TaskCancelled:
                    returncode = -4
                    stderr_tail.append("已取消")
                except Exception:
                    returncode = -3
                    detail = traceback.format_exc()
                    stderr_tail.extend(detail.strip().splitlines()[-12:])
                    self._emit("log", text=detail)
                finally:
                    with self._lock:
                        self._proc = None
                    self._cleanup_temp(task)
                if returncode == 0 and self._cancel.is_set():
                    returncode = -4
            else:
                cmd = [ffmpeg, "-hide_banner", "-y", "-nostdin",
                       "-progress", "pipe:1", "-nostats", *task.full_args()]
                command_text = quote_cmd(cmd)
                if len(command_text) > 4000:
                    command_text = command_text[:4000] + " …（已截断）"
                self._emit("task_start", index=index, total=len(tasks), title=title,
                           command=command_text, output=output, cwd=cwd or "")
                try:
                    self._write_temp(task)
                    proc = subprocess.Popen(
                        cmd, stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                        stderr=subprocess.PIPE, cwd=cwd or None,
                        env=os.environ.copy(), **_no_window_kwargs(),
                    )
                    with self._lock:
                        self._proc = proc

                    def _read_stderr() -> None:
                        assert proc.stderr is not None
                        for raw in iter(proc.stderr.readline, b""):
                            line = raw.decode("utf-8", "replace").rstrip()
                            if not line:
                                continue
                            stderr_tail.append(line)
                            if len(stderr_tail) > 400:
                                del stderr_tail[:200]
                            self._emit("log", text=line)

                    stderr_thread = threading.Thread(target=_read_stderr, daemon=True)
                    stderr_thread.start()

                    last_emit = 0.0
                    cur_seconds = 0.0
                    speed_text = ""
                    assert proc.stdout is not None
                    for raw in iter(proc.stdout.readline, b""):
                        if self._cancel.is_set():
                            try:
                                proc.terminate()
                            except Exception:
                                pass
                        line = raw.decode("utf-8", "replace").strip()
                        if not line or "=" not in line:
                            continue
                        key, _, value = line.partition("=")
                        if key in ("out_time_us", "out_time_ms"):
                            try:
                                cur_seconds = max(0.0, int(value) / 1_000_000.0)
                            except ValueError:
                                pass
                        elif key == "speed":
                            speed_text = value.strip()
                        elif key == "progress" and value.strip() == "end":
                            if task.duration:
                                cur_seconds = task.duration
                        now = time.time()
                        if now - last_emit >= 0.12:
                            last_emit = now
                            frac = completed_weight
                            if task.duration and task.duration > 0:
                                frac += weights[index] * min(1.0, cur_seconds / task.duration)
                            else:
                                frac += weights[index] * 0.5
                            self._emit("progress", index=index, fraction=min(1.0, frac / total_weight),
                                       current_time=cur_seconds, duration=task.duration,
                                       elapsed=now - started, speed=speed_text)
                    returncode = proc.wait()
                    stderr_thread.join(timeout=3)
                except FileNotFoundError:
                    returncode = -2
                    stderr_tail.append(f"找不到 FFmpeg：{ffmpeg}")
                    self._emit("log", text=f"找不到 FFmpeg：{ffmpeg}")
                except Exception as exc:
                    returncode = -3
                    stderr_tail.append(str(exc))
                    self._emit("log", text=f"运行出错：{exc}")
                finally:
                    with self._lock:
                        self._proc = None
                    self._cleanup_temp(task)

            elapsed = time.time() - started
            if returncode != 0 and task.cleanup_on_failure and task.output:
                try:
                    if os.path.isfile(task.output):
                        os.remove(task.output)
                except OSError:
                    pass
            if returncode == 0:
                ok_count += 1
                if output:
                    outputs.append(output)
                self._emit("task_done", index=index, ok=True, elapsed=elapsed,
                           message="完成", output=output)
            elif self._cancel.is_set() or returncode == -4:
                canceled = True
                self._emit("task_done", index=index, ok=False, elapsed=elapsed,
                           message="已取消", output=output)
                break
            else:
                fail_count += 1
                tail = "\n".join(stderr_tail[-6:])
                failures.append(f"{title}: {tail.splitlines()[-1] if tail else '失败'}")
                self._emit("task_done", index=index, ok=False, elapsed=elapsed,
                           message=f"失败（返回码 {returncode}）", output=output,
                           detail=tail)
            completed_weight += weights[index]
            self._emit("progress", index=index, fraction=min(1.0, completed_weight / total_weight),
                       current_time=task.duration or 0, duration=task.duration,
                       elapsed=elapsed, speed="")

        self._emit("finished", ok=ok_count, failed=fail_count, canceled=canceled,
                   outputs=outputs, failures=failures)
