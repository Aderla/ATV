"""ATV 主界面。"""
from __future__ import annotations

import os
import queue
import sys
import threading
import time
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, messagebox, ttk
from typing import Any, Dict, List, Optional

from . import util
from .api import Feature, FeatureContext, TaskSpec, ValidationError
from .features import builtin_features
from .ffmpeg import (
    MediaInfo, clear_probe_cache, ffmpeg_build_info, ffmpeg_version, find_ffmpeg,
    find_ffprobe, probe,
)
from .jobs import JobRunner, RunEvent
from .plugins import load_plugins
from .theme import C, Fonts, apply_theme
from .util import (
    APP_TITLE, APP_VERSION, API_VERSION, ensure_dir, human_duration, human_size,
    open_in_file_manager, platform_label, quote_cmd,
)
from .widgets import (
    CommandView, FormBuilder, LogView, NavItem, ProgressBar, ScrollFrame,
)

GROUP_TITLES = {
    "常用": "常用功能",
    "画面": "画面处理",
    "音频": "音频处理",
    "工具": "工具 / 进阶",
}
GROUP_ORDER = ["常用", "画面", "音频", "工具"]


def _media_error_hint(text: str) -> str:
    """把常见容器损坏错误翻译成可执行的提示。"""
    low = (text or "").lower()
    if ("contradictionary stsc" in low or "stsc" in low and "stco" in low
            or "error reading header" in low):
        return ("检测到 MP4 索引表（STSC/STCO）损坏或不完整，通常是下载/复制中断、"
                "文件被截断导致。建议重新下载原文件；如果文件很大且只需要画面，"
                "可以只抢救完整的视频轨（会损失损坏轨道的音频）。")
    if "moov atom not found" in low:
        return "没有找到 MP4 的 moov 索引，文件可能没有下载完整或不是有效的 MP4。"
    if "invalid data found when processing input" in low:
        return "FFmpeg 无法识别该文件的容器结构，文件可能已损坏或未下载完整。"
    return ""


class ATVApp:
    def __init__(self, root: tk.Tk) -> None:
        self.root = root
        self.config = util.load_config()
        self.fonts: Fonts = apply_theme(root)
        self.ffmpeg: Optional[str] = None
        self.ffprobe: Optional[str] = None
        self.ffmpeg_ver: str = ""
        self.plugin_dir = util.app_dir() / "plugins"
        self.plugins: List[Feature] = []
        self.plugin_errors: List[str] = []
        self.features: List[Feature] = []
        self.current: Optional[Feature] = None
        self.form: Optional[FormBuilder] = None
        self.nav_items: Dict[str, NavItem] = {}
        self.param_cache: Dict[str, Dict[str, Any]] = {}
        self.preview_tasks: List[TaskSpec] = []
        self.last_output: str = ""
        self.last_outputs: List[str] = []
        self._last_error_hint: str = ""
        self._preview_after: Optional[str] = None
        self._preview_token = 0
        self._preview_queue: "queue.Queue[tuple]" = queue.Queue()
        self._log_queue: "queue.Queue[tuple]" = queue.Queue()
        self._running = False
        self._closing = False
        self.runner = JobRunner()

        self._refresh_ffmpeg()
        self.ctx = FeatureContext(
            ffmpeg=self.ffmpeg or "", ffprobe=self.ffprobe or "",
            settings=self.config, root=util.app_dir(), logger=self.log,
        )
        self._load_features()

        self._build_window()
        self._build_ui()
        self._poll()

        last_id = str(self.config.get("last_feature") or "")
        target = next((f for f in self.features if f.id == last_id), None)
        if target is None:
            target = self.features[0] if self.features else None
        if target:
            self.select_feature(target)
        self.root.protocol("WM_DELETE_WINDOW", self._on_close)
        self.root.report_callback_exception = self._tk_exception

    # ------------------------------------------------------------------ 初始化
    def _tk_exception(self, exc_type, exc_value, exc_tb) -> None:
        import traceback
        detail = "".join(traceback.format_exception(exc_type, exc_value, exc_tb))
        try:
            print(detail, file=sys.stderr)
        except Exception:
            pass
        try:
            for line in detail.strip().splitlines()[-8:]:
                self.log(line, "err")
        except Exception:
            pass

    def _refresh_ffmpeg(self) -> None:
        configured = str(self.config.get("ffmpeg_path") or "")
        self.ffmpeg = find_ffmpeg(configured)
        self.ffprobe = find_ffprobe(str(self.config.get("ffprobe_path") or ""),
                                    self.ffmpeg)
        self.ffmpeg_ver = ffmpeg_version(self.ffmpeg or "") if self.ffmpeg else ""
        clear_probe_cache()

    def _load_features(self) -> None:
        builtins = builtin_features()
        reserved = [f.id for f in builtins]
        self.plugins, self.plugin_errors = load_plugins(
            self.plugin_dir, self.ctx, lambda m: None, reserved_ids=reserved)
        self.features = builtins + self.plugins

    def _build_window(self) -> None:
        self.root.title(APP_TITLE)
        screen_w = self.root.winfo_screenwidth()
        screen_h = self.root.winfo_screenheight()
        width = max(960, min(1220, screen_w - 60))
        height = max(640, min(840, screen_h - 90))
        x = max(0, (screen_w - width) // 2)
        y = max(0, (screen_h - height) // 3)
        self.root.geometry(f"{width}x{height}+{x}+{y}")
        self.root.minsize(min(960, screen_w - 40), min(640, screen_h - 60))
        try:
            self.root.tk.call("tk", "appname", "ATV")
        except Exception:
            pass

    # ------------------------------------------------------------------ UI
    def _build_ui(self) -> None:
        self.root.grid_rowconfigure(1, weight=1)
        self.root.grid_columnconfigure(0, weight=1)

        self._build_header()

        body = tk.Frame(self.root, bg=C["bg"])
        body.grid(row=1, column=0, sticky="nsew")
        body.grid_rowconfigure(0, weight=1)
        body.grid_columnconfigure(1, weight=1)

        self.sidebar = tk.Frame(body, bg=C["sidebar"], width=248)
        self.sidebar.grid(row=0, column=0, sticky="nsw")
        self.sidebar.grid_propagate(False)
        self._build_sidebar()

        main = tk.Frame(body, bg=C["bg"])
        main.grid(row=0, column=1, sticky="nsew")
        main.grid_rowconfigure(1, weight=1)
        main.grid_columnconfigure(0, weight=1)

        self._build_page_header(main)
        self.scroll = ScrollFrame(main, bg=C["bg"])
        self.scroll.grid(row=1, column=0, sticky="nsew")
        self._build_action_panel(main)
        self._build_statusbar()
        self.root.bind("<Command-Return>", lambda _e: self.start_job())
        self.root.bind("<Control-Return>", lambda _e: self.start_job())

    def _build_header(self) -> None:
        header = tk.Frame(self.root, bg=C["sidebar"], height=66)
        header.grid(row=0, column=0, sticky="ew")
        header.grid_propagate(False)
        header.grid_columnconfigure(1, weight=1)

        logo = tk.Frame(header, bg=C["accent"], width=38, height=38)
        logo.grid(row=0, column=0, padx=(22, 12), pady=14)
        logo.grid_propagate(False)
        tk.Label(logo, text="ATV", bg=C["accent"], fg="#ffffff",
                 font=(self.fonts.ui_family, 12, "bold")).place(relx=0.5, rely=0.5,
                                                               anchor="center")

        titles = tk.Frame(header, bg=C["sidebar"])
        titles.grid(row=0, column=1, sticky="w")
        tk.Label(titles, text="FFmpeg 工具箱", bg=C["sidebar"], fg=C["text"],
                 font=self.fonts.h2, anchor="w").pack(anchor="w")
        tk.Label(titles, text="可视化常用音视频处理 · Windows / macOS",
                 bg=C["sidebar"], fg=C["muted"], font=self.fonts.tiny,
                 anchor="w").pack(anchor="w")

        right = tk.Frame(header, bg=C["sidebar"])
        right.grid(row=0, column=2, sticky="e", padx=(8, 20))

        self.status_pill = tk.Frame(right, bg=C["card"], cursor="hand2")
        self.status_pill.pack(side="left", padx=(0, 12))
        self.status_dot = tk.Canvas(self.status_pill, width=8, height=8,
                                    bg=C["card"], highlightthickness=0)
        self.status_dot.pack(side="left", padx=(10, 5), pady=8)
        self.status_dot_id = self.status_dot.create_oval(1, 1, 7, 7,
                                                         fill=C["muted"], outline="")
        self.status_text = tk.Label(self.status_pill, text="检测中…", bg=C["card"],
                                    fg=C["text_dim"], font=self.fonts.tiny)
        self.status_text.pack(side="left", padx=(0, 10), pady=6)
        for widget in (self.status_pill, self.status_text, self.status_dot):
            widget.bind("<Button-1>", lambda _e: self.open_settings())

        def ghost(text: str, command) -> ttk.Button:
            btn = ttk.Button(right, text=text, style="Ghost.TButton", command=command)
            btn.pack(side="left", padx=4)
            return btn

        extras = [f for f in self.features if f.category == "extra"]
        self.extra_btn = ttk.Button(
            right, text=f"额外功能 ({len(extras)})", style="Ghost.TButton",
            command=self.open_extra_menu)
        self.extra_btn.pack(side="left", padx=4)
        ghost("媒体信息", self.open_media_info)
        ghost("设置", self.open_settings)
        self._update_ffmpeg_status()

    def _update_ffmpeg_status(self) -> None:
        if not hasattr(self, "status_text"):
            return
        if self.ffmpeg and self.ffmpeg_ver:
            color = C["success"]
            text = f"FFmpeg {self.ffmpeg_ver} 已就绪"
        elif self.ffmpeg:
            color = C["danger"]
            text = "FFmpeg 无法执行"
        else:
            color = C["danger"]
            text = "未找到 FFmpeg"
        self.status_dot.itemconfigure(self.status_dot_id, fill=color)
        self.status_text.configure(
            text=text, fg=C["text_dim"] if (self.ffmpeg and self.ffmpeg_ver) else C["danger"])

    def _build_sidebar(self) -> None:
        for child in self.sidebar.winfo_children():
            child.destroy()
        top = tk.Frame(self.sidebar, bg=C["sidebar"])
        top.pack(fill="x", padx=18, pady=(16, 6))
        tk.Label(top, text="功能列表", bg=C["sidebar"], fg=C["muted"],
                 font=self.fonts.tiny, anchor="w").pack(anchor="w")

        self.sidebar_scroll = ScrollFrame(self.sidebar, bg=C["sidebar"])
        self.sidebar_scroll.pack(fill="both", expand=True)
        inner = self.sidebar_scroll.inner
        self.nav_items = {}

        for group in GROUP_ORDER:
            items = [f for f in self.features
                     if f.category != "extra" and (f.group or "常用") == group]
            if not items:
                continue
            self._group_label(inner, GROUP_TITLES.get(group, group))
            for feature in sorted(items, key=lambda f: (f.order, f.name)):
                self._add_nav(inner, feature)

        extra = [f for f in self.features if f.category == "extra"]
        if hasattr(self, "extra_btn"):
            try:
                self.extra_btn.configure(text=f"额外功能 ({len(extra)})")
            except Exception:
                pass
        head = tk.Frame(inner, bg=C["sidebar"])
        head.pack(fill="x", padx=14, pady=(20, 2))
        tk.Label(head, text="额外功能", bg=C["sidebar"], fg=C["accent"],
                 font=self.fonts.tiny, anchor="w").pack(side="left")
        tk.Label(head, text=str(len(extra)), bg=C["sidebar"], fg=C["muted"],
                 font=self.fonts.tiny).pack(side="left", padx=6)
        reload_btn = tk.Label(head, text="刷新", bg=C["sidebar"], fg=C["muted"],
                              font=self.fonts.tiny, cursor="hand2")
        reload_btn.pack(side="right")
        reload_btn.bind("<Button-1>", lambda _e: self.reload_plugins())

        if extra:
            for feature in extra:
                self._add_nav(inner, feature, badge="扩展")
        else:
            tk.Label(inner, text="尚未安装额外功能", bg=C["sidebar"], fg=C["muted"],
                     font=self.fonts.small, anchor="w").pack(fill="x", padx=18, pady=6)

        footer = tk.Frame(inner, bg=C["sidebar"])
        footer.pack(fill="x", padx=14, pady=(8, 18))
        for text, command in (("打开扩展目录", self.open_plugin_dir),
                              ("重新加载扩展", self.reload_plugins)):
            btn = tk.Label(footer, text=text, bg=C["sidebar"], fg=C["text_dim"],
                           font=self.fonts.tiny, anchor="w", cursor="hand2",
                           padx=4, pady=3)
            btn.pack(fill="x")
            btn.bind("<Button-1>", lambda _e, c=command: c())
            btn.bind("<Enter>", lambda e: e.widget.configure(fg=C["accent"]))
            btn.bind("<Leave>", lambda e: e.widget.configure(fg=C["text_dim"]))

        if self.plugin_errors:
            err = tk.Label(inner, text=f"{len(self.plugin_errors)} 个扩展加载失败",
                           bg=C["sidebar"], fg=C["danger"], font=self.fonts.tiny,
                           anchor="w", cursor="hand2")
            err.pack(fill="x", padx=18, pady=(0, 8))
            err.bind("<Button-1>", lambda _e: self.show_plugin_errors())

        # 恢复选中
        if self.current:
            item = self.nav_items.get(self.current.id)
            if item:
                item.set_selected(True)
                self.sidebar_scroll.scroll_to_widget(item)

    def _group_label(self, parent: tk.Widget, text: str) -> None:
        holder = tk.Frame(parent, bg=C["sidebar"])
        holder.pack(fill="x", padx=14, pady=(16, 2))
        tk.Label(holder, text=text, bg=C["sidebar"], fg=C["muted"],
                 font=self.fonts.tiny, anchor="w").pack(side="left")
        tk.Frame(holder, bg=C["border"], height=1).pack(side="left", fill="x",
                                                         expand=True, padx=(8, 0),
                                                         pady=(8, 0))

    def _add_nav(self, parent: tk.Widget, feature: Feature, badge: str = "") -> None:
        sub = feature.summary or ""
        if len(sub) > 22:
            sub = sub[:21] + "…"
        item = NavItem(parent, feature.name, sub,
                       lambda f=feature: self.select_feature(f),
                       self.fonts, badge=badge)
        item.pack(fill="x", padx=8, pady=1)
        self.nav_items[feature.id] = item

    def _build_page_header(self, parent: tk.Widget) -> None:
        holder = tk.Frame(parent, bg=C["bg"])
        holder.grid(row=0, column=0, sticky="ew", padx=26, pady=(18, 2))
        holder.grid_columnconfigure(0, weight=1)
        self.page_title = tk.Label(holder, text="", bg=C["bg"], fg=C["text"],
                                   font=self.fonts.h2, anchor="w")
        self.page_title.grid(row=0, column=0, sticky="w")
        self.page_summary = tk.Label(holder, text="", bg=C["bg"], fg=C["muted"],
                                     font=self.fonts.small, anchor="w")
        self.page_summary.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.page_badge = tk.Label(holder, text="", bg=C["card"], fg=C["accent"],
                                   font=self.fonts.tiny, padx=8, pady=2)
        self.page_badge.grid(row=0, column=1, sticky="e", padx=(8, 0))

    def _build_action_panel(self, parent: tk.Widget) -> None:
        panel = tk.Frame(parent, bg=C["panel"], height=270)
        panel.grid(row=2, column=0, sticky="ew")
        panel.grid_propagate(False)
        panel.grid_columnconfigure(0, weight=1)
        panel.grid_rowconfigure(3, weight=1)

        actions = tk.Frame(panel, bg=C["panel"])
        actions.grid(row=0, column=0, sticky="ew", padx=18, pady=(10, 4))
        actions.grid_columnconfigure(3, weight=1)

        self.start_btn = ttk.Button(actions, text="开始执行", style="Accent.TButton",
                                    command=self.start_job)
        self.start_btn.grid(row=0, column=0, padx=(0, 8))
        self.stop_btn = ttk.Button(actions, text="停止", style="Danger.TButton",
                                   command=self.stop_job, state="disabled")
        self.stop_btn.grid(row=0, column=1, padx=(0, 8))
        self.open_btn = ttk.Button(actions, text="打开输出目录", style="Ghost.TButton",
                                   command=self.open_output_dir)
        self.open_btn.grid(row=0, column=2, padx=(0, 8))

        self.action_status = tk.Label(actions, text="就绪", bg=C["panel"],
                                      fg=C["muted"], font=self.fonts.small,
                                      anchor="e")
        self.action_status.grid(row=0, column=3, sticky="e")

        prog = tk.Frame(panel, bg=C["panel"])
        prog.grid(row=1, column=0, sticky="ew", padx=18, pady=(2, 6))
        prog.grid_columnconfigure(0, weight=1)
        self.progress = ProgressBar(prog, height=10, width=200)
        self.progress.grid(row=0, column=0, sticky="ew")
        self.progress_label = tk.Label(prog, text="0%", bg=C["panel"], fg=C["muted"],
                                       font=self.fonts.tiny, width=24, anchor="e")
        self.progress_label.grid(row=0, column=1, padx=(10, 0))

        self.notebook = ttk.Notebook(panel)
        self.notebook.grid(row=3, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.command_view = CommandView(self.notebook, self.fonts)
        self.log_view = LogView(self.notebook, self.fonts)
        self.notebook.add(self.command_view, text="命令预览")
        self.notebook.add(self.log_view, text="运行日志")

        # 复制按钮放到日志标签页不方便，保留命令面板自带的复制按钮
        self.log_view.append("ATV 已启动。选择左侧功能、填写参数，然后点击“开始执行”。", "dim")

    def _build_statusbar(self) -> None:
        bar = tk.Frame(self.root, bg=C["sidebar"], height=26)
        bar.grid(row=2, column=0, sticky="ew")
        bar.grid_propagate(False)
        self.status_left = tk.Label(bar, text="", bg=C["sidebar"], fg=C["muted"],
                                    font=self.fonts.tiny, anchor="w")
        self.status_left.pack(side="left", padx=16)
        tk.Label(bar, text=f"v{APP_VERSION} · 扩展 API v{API_VERSION}",
                 bg=C["sidebar"], fg=C["muted"], font=self.fonts.tiny).pack(
            side="right", padx=16)
        self._update_status_left()

    def _update_status_left(self) -> None:
        if not hasattr(self, "status_left"):
            return
        ff = (f"FFmpeg {self.ffmpeg_ver}" if self.ffmpeg and self.ffmpeg_ver
              else ("FFmpeg 无法执行" if self.ffmpeg else "FFmpeg 未就绪"))
        self.status_left.configure(
            text=f"{platform_label()}  ·  {ff}  ·  {util.short_path(str(util.app_dir()), 56)}")

    # ------------------------------------------------------------------ 功能切换
    def select_feature(self, feature: Feature) -> None:
        if self.form is not None and self.current is not None:
            self.param_cache[self.current.id] = self.form.values()
        self._preview_token += 1
        if self._preview_after is not None:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:
                pass
            self._preview_after = None
        self.current = feature
        for fid, item in self.nav_items.items():
            item.set_selected(fid == feature.id)
        selected_item = self.nav_items.get(feature.id)
        if selected_item is not None and hasattr(self, "sidebar_scroll"):
            self.sidebar_scroll.scroll_to_widget(selected_item)
        self.page_title.configure(text=feature.name)
        self.page_summary.configure(text=feature.summary)
        if feature.category == "extra":
            self.page_badge.configure(text="额外功能 · 扩展")
            self.page_badge.grid()
        else:
            self.page_badge.configure(text="")
            self.page_badge.grid_remove()
        self.scroll.scroll_top()
        for child in self.scroll.inner.winfo_children():
            child.destroy()
        values = self.param_cache.get(feature.id)
        self.form = FormBuilder(self.scroll.inner, feature, self.fonts,
                                self._schedule_preview)
        if values:
            self.form.set_values(values)
        else:
            self.form.set_values(feature.defaults())
        self.preview_tasks = []
        self._schedule_preview()
        try:
            self.config["last_feature"] = feature.id
        except Exception:
            pass

    def reload_plugins(self) -> None:
        reserved = [f.id for f in builtin_features()]
        self.plugins, self.plugin_errors = load_plugins(
            self.plugin_dir, self.ctx, self.log, reserved_ids=reserved)
        self.features = [f for f in self.features if f.category != "extra"] + self.plugins
        # 如果当前是已被移除的扩展，回到第一个功能
        if self.current and self.current.category == "extra" and \
                self.current.id not in {f.id for f in self.plugins}:
            self.current = None
        self._build_sidebar()
        if self.current is None:
            if self.features:
                self.select_feature(self.features[0])
        else:
            item = self.nav_items.get(self.current.id)
            if item:
                item.set_selected(True)
        if self.plugin_errors:
            self.show_plugin_errors()
        else:
            self.log(f"扩展已重新加载：{len(self.plugins)} 个额外功能", "ok")

    def open_plugin_dir(self) -> None:
        ensure_dir(self.plugin_dir)
        open_in_file_manager(str(self.plugin_dir))

    def show_plugin_errors(self) -> None:
        if not self.plugin_errors:
            return
        dlg = tk.Toplevel(self.root)
        dlg.title("扩展加载错误")
        dlg.configure(bg=C["bg"])
        dlg.geometry("760x480")
        dlg.transient(self.root)
        tk.Label(dlg, text="以下扩展未能加载", bg=C["bg"], fg=C["text"],
                 font=self.fonts.h3, anchor="w").pack(fill="x", padx=18, pady=(16, 6))
        body = tk.Frame(dlg, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=18, pady=(0, 12))
        text = tk.Text(body, bg=C["input"], fg=C["text_dim"], relief="flat",
                       font=self.fonts.mono, wrap="word", padx=10, pady=8)
        bar = ttk.Scrollbar(body, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=bar.set)
        text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        text.insert("1.0", "\n\n".join(self.plugin_errors))
        text.configure(state="disabled")
        ttk.Button(dlg, text="关闭", command=dlg.destroy).pack(pady=(0, 14))

    # ------------------------------------------------------------------ 预览
    def _schedule_preview(self) -> None:
        if self._preview_after is not None:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:
                pass
        self._preview_after = self.root.after(450, self._start_preview)

    def _start_preview(self) -> None:
        self._preview_after = None
        if self._running or self.form is None or self.current is None:
            return
        values = self.form.values()
        self._preview_token += 1
        token = self._preview_token
        feature = self.current
        if self.form.errors:
            first = next(iter(self.form.errors.values()))
            self.command_view.set_commands([], note=first)
            return
        try:
            error = feature.validate(values)
        except Exception as exc:
            error = str(exc)
        if error:
            self.command_view.set_commands([], note=error)
            self.action_status.configure(text="参数待完善", fg=C["warn"])
            return
        threading.Thread(target=self._preview_worker,
                         args=(token, feature, values), daemon=True).start()

    def _preview_worker(self, token: int, feature: Feature,
                        values: Dict[str, Any]) -> None:
        commands: List[str] = []
        count = 0
        first_output = ""
        error = ""
        try:
            tasks = feature.build_tasks(self.ctx, values)
            count = len(tasks)
            first_output = next((t.output for t in tasks if t.output), "")
            for task in tasks[:10]:
                if task.action is not None:
                    command = task.preview or f"[ATV 文件操作] {task.title}"
                else:
                    command = quote_cmd(task.command(self.ffmpeg or "ffmpeg"))
                if len(command) > 4000:
                    command = command[:4000] + "  …（命令过长，已截断显示）"
                commands.append(command)
        except ValidationError as exc:
            error = str(exc)
        except Exception as exc:  # 参数不完整时非常常见
            error = str(exc)
        self._preview_queue.put((token, commands, count, first_output, error))

    def _apply_preview(self, item) -> None:
        token, commands, count, first_output, error = item
        if token != self._preview_token or self._running:
            return
        if error:
            self.command_view.set_commands([], note=error)
            self.action_status.configure(text="参数待完善", fg=C["warn"])
            self.preview_tasks = []
            return
        self.preview_tasks = []
        self.last_output = first_output or self.last_output
        if commands:
            note = "批量" if count > 1 else ""
            self.command_view.set_commands(commands, note=note)
            self.action_status.configure(
                text=f"准备就绪 · {count} 个任务" if count != 1 else "准备就绪",
                fg=C["muted"])
        else:
            self.command_view.set_commands([], note="填写参数后这里会显示命令。")
            self.action_status.configure(text="就绪", fg=C["muted"])

    # ------------------------------------------------------------------ 执行
    def start_job(self) -> None:
        if self._running or self.form is None or self.current is None:
            return
        if not self.ffmpeg or not self.ffmpeg_ver:
            messagebox.showerror(
                "找不到 FFmpeg",
                "没有找到可用的 FFmpeg。\n\n"
                "请点击右上角“设置”，指定 ffmpeg 可执行文件；\n"
                "或确认 bin/ 目录中存在对应平台的 ffmpeg。",
                parent=self.root)
            return
        values = self.form.values()
        if self.form.errors:
            first = next(iter(self.form.errors.values()))
            messagebox.showwarning("参数有误", first, parent=self.root)
            return
        try:
            error = self.current.validate(values)
            if error:
                messagebox.showwarning("参数不完整", error, parent=self.root)
                return
            tasks = self.current.build_tasks(self.ctx, values)
        except ValidationError as exc:
            messagebox.showwarning("参数不完整", str(exc), parent=self.root)
            return
        except Exception as exc:
            messagebox.showerror("无法生成任务", f"{exc}", parent=self.root)
            return
        if not tasks:
            messagebox.showinfo("没有任务",
                                "当前参数没有生成可执行任务，可能所有输出都已存在并被跳过。",
                                parent=self.root)
            return
        self.last_output = next((t.output for t in tasks if t.output), "") or self.last_output
        self.last_outputs = []
        self._last_error_hint = ""
        self.preview_tasks = tasks
        if self._preview_after is not None:
            try:
                self.root.after_cancel(self._preview_after)
            except Exception:
                pass
            self._preview_after = None
        self._preview_token += 1
        self._set_running(True)
        self.progress.set_value(0)
        self.progress_label.configure(text="0%")
        self.log_view.append("", None)
        self.log_view.append(f"──── 开始执行 {len(tasks)} 个任务 ────", "dim")
        try:
            self.runner.start(tasks, self.ffmpeg)
        except Exception as exc:
            self._set_running(False)
            messagebox.showerror("无法启动", str(exc), parent=self.root)

    def stop_job(self) -> None:
        if not self._running:
            return
        self.action_status.configure(text="正在停止…", fg=C["warn"])
        self.stop_btn.configure(state="disabled")
        self.runner.cancel()

    def _set_running(self, running: bool) -> None:
        self._running = running
        self.start_btn.configure(state="disabled" if running else "normal")
        self.stop_btn.configure(state="normal" if running else "disabled")
        self.open_btn.configure(state="normal" if (self.last_output or not running) else "disabled")

    def open_output_dir(self) -> None:
        target = self.last_output
        if not target or not Path(target).exists():
            outputs = [p for p in self.last_outputs if p and Path(p).exists()]
            target = outputs[0] if outputs else ""
        if target:
            open_in_file_manager(target, reveal=True)
        elif self.config.get("default_output_dir"):
            open_in_file_manager(str(self.config["default_output_dir"]))
        else:
            open_in_file_manager(str(util.app_dir()))

    # ------------------------------------------------------------------ 事件轮询
    def _poll(self) -> None:
        if self._closing:
            return
        try:
            while True:
                item = self._preview_queue.get_nowait()
                self._apply_preview(item)
        except queue.Empty:
            pass
        try:
            while True:
                message, tag = self._log_queue.get_nowait()
                self.log_view.append(message, tag)
        except queue.Empty:
            pass
        try:
            while True:
                event = self.runner.events.get_nowait()
                self._handle_event(event)
        except queue.Empty:
            pass
        self.root.after(70, self._poll)

    def log(self, message: str, tag: Optional[str] = None) -> None:
        self._log_queue.put((str(message), tag))

    def _handle_event(self, event: RunEvent) -> None:
        data = event.data
        if event.kind == "task_start":
            index = data.get("index", 0) + 1
            total = data.get("total", 0)
            title = str(data.get("title", ""))
            if len(title) > 52:
                title = title[:49] + "…"
            self.action_status.configure(
                text=f"正在处理 {index}/{total} · {title}", fg=C["text_dim"])
            self.log_view.append("", None)
            self.log_view.append(f"[{index}/{total}] {title}", "ok")
            self.log_view.append(f"$ {data.get('command', '')}", "cmd")
        elif event.kind == "progress":
            fraction = float(data.get("fraction") or 0)
            self.progress.set_value(max(0, min(100, fraction * 100)))
            cur = data.get("current_time") or 0
            dur = data.get("duration")
            speed = str(data.get("speed") or "")
            message = str(data.get("message") or "")
            if message:
                text = message
            else:
                if dur:
                    text = f"{human_duration(cur, compact=True)} / {human_duration(dur, compact=True)}"
                else:
                    text = human_duration(cur, compact=True)
                if speed:
                    text += f" · {speed}"
            self.progress_label.configure(text=text[:40])
        elif event.kind == "log":
            line = str(data.get("text") or "")
            low = line.lower()
            tag = None
            if "error" in low or "invalid" in low or "failed" in low:
                tag = "err"
            elif "warning" in low:
                tag = "warn"
            self.log_view.append(line, tag)
        elif event.kind == "task_done":
            ok = bool(data.get("ok"))
            msg = str(data.get("message") or "")
            elapsed = float(data.get("elapsed") or 0)
            output = str(data.get("output") or "")
            if ok:
                self.log_view.append(f"[成功] {output or msg} · {elapsed:.1f}s", "ok")
                if output:
                    self.last_output = output
                    self.last_outputs.append(output)
            else:
                self.log_view.append(f"[失败] {msg}", "err")
                detail = str(data.get("detail") or "").strip()
                if detail:
                    for line in detail.splitlines()[-8:]:
                        self.log_view.append("  " + line, "err")
                    hint = _media_error_hint(detail)
                    if hint:
                        self._last_error_hint = hint
                        self.log_view.append("[提示] " + hint, "warn")
        elif event.kind == "finished":
            ok = int(data.get("ok") or 0)
            failed = int(data.get("failed") or 0)
            canceled = bool(data.get("canceled"))
            self._set_running(False)
            if canceled:
                self.action_status.configure(text=f"已停止 · 成功 {ok}，失败 {failed}",
                                             fg=C["warn"])
                self.log_view.append(f"──── 已停止：成功 {ok}，失败 {failed} ────", "warn")
                self.progress_label.configure(text="已停止")
            else:
                if failed:
                    self.action_status.configure(
                        text=f"完成 · 成功 {ok}，失败 {failed}", fg=C["danger"])
                    self.log_view.append(
                        f"──── 完成：成功 {ok}，失败 {failed} ────", "err")
                    self.progress_label.configure(text="部分失败")
                    message = (f"成功 {ok} 个，失败 {failed} 个。\n\n"
                               "请查看“运行日志”中的错误信息。")
                    if self._last_error_hint:
                        message += "\n\n" + self._last_error_hint
                    messagebox.showwarning("部分任务失败", message, parent=self.root)
                else:
                    self.action_status.configure(text=f"全部完成 · {ok} 个任务",
                                                 fg=C["success"])
                    self.log_view.append(f"──── 全部完成：{ok} 个任务 ────", "ok")
                    self.progress.set_value(100)
                    self.progress_label.configure(text="100%")
            self._update_open_button()

    def _update_open_button(self) -> None:
        self.open_btn.configure(state="normal")

    def open_extra_menu(self) -> None:
        extras = [f for f in self.features if f.category == "extra"]
        if not extras:
            messagebox.showinfo(
                "额外功能",
                "还没有安装额外功能。\n\n点击左侧“打开扩展目录”，把补丁 .py 文件放进去，"
                "再点击“重新加载扩展”。",
                parent=self.root)
            return
        if len(extras) == 1:
            self.select_feature(extras[0])
            return
        menu = tk.Menu(self.root, tearoff=0)
        for feature in extras:
            menu.add_command(label=feature.name,
                             command=lambda f=feature: self.select_feature(f))
        self._extra_menu = menu
        x = self.extra_btn.winfo_rootx()
        y = self.extra_btn.winfo_rooty() + self.extra_btn.winfo_height()
        menu.tk_popup(x, y)

    # ------------------------------------------------------------------ 媒体信息
    def open_media_info(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("媒体信息")
        dlg.configure(bg=C["bg"])
        dlg.geometry("780x560")
        dlg.transient(self.root)
        path_var = tk.StringVar()
        top = tk.Frame(dlg, bg=C["bg"])
        top.pack(fill="x", padx=18, pady=(16, 8))
        top.grid_columnconfigure(0, weight=1)
        entry = ttk.Entry(top, textvariable=path_var)
        entry.grid(row=0, column=0, sticky="ew")
        text_body = tk.Frame(dlg, bg=C["bg"])
        text_body.pack(fill="both", expand=True, padx=18, pady=(0, 8))
        result = tk.Text(text_body, bg=C["input"], fg=C["text"], relief="flat",
                         font=self.fonts.mono, wrap="word", padx=10, pady=8,
                         selectbackground=C["selection"])
        bar = ttk.Scrollbar(text_body, orient="vertical", command=result.yview)
        result.configure(yscrollcommand=bar.set)

        def choose():
            path = filedialog.askopenfilename(parent=dlg, filetypes=[("所有文件", "*.*")])
            if path:
                path_var.set(path)
                analyze()

        def analyze():
            path = path_var.get().strip()
            if not path:
                return
            result.configure(state="normal")
            result.delete("1.0", "end")
            info = probe(path, self.ffprobe, self.ffmpeg)
            text = "\n".join(info.as_lines())
            text += "\n\n——— 原始信息 ———\n"
            text += f"探测引擎：{info.probe_engine}\n"
            for stream in info.streams:
                text += (f"#{stream.index} {stream.kind} codec={stream.codec} "
                         f"{stream.width}x{stream.height} fps={stream.fps} "
                         f"sr={stream.sample_rate} ch={stream.channels} "
                         f"br={stream.bit_rate} attached={stream.attached_pic}\n")
            result.insert("1.0", text)
            result.configure(state="disabled")

        ttk.Button(top, text="选择…", style="Ghost.TButton", command=choose).grid(
            row=0, column=1, padx=(6, 0))
        ttk.Button(top, text="分析", command=analyze).grid(row=0, column=2, padx=(6, 0))
        result.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        bottom = tk.Frame(dlg, bg=C["bg"])
        bottom.pack(fill="x", padx=18, pady=(0, 14))
        ttk.Button(bottom, text="复制", style="Ghost.TButton",
                   command=lambda: self._copy_text(result)).pack(side="left")
        ttk.Button(bottom, text="关闭", command=dlg.destroy).pack(side="right")
        entry.focus_set()

    @staticmethod
    def _copy_text(widget: tk.Text) -> None:
        try:
            content = widget.get("1.0", "end-1c")
            widget.clipboard_clear()
            widget.clipboard_append(content)
        except Exception:
            pass

    # ------------------------------------------------------------------ 设置
    def open_settings(self) -> None:
        dlg = tk.Toplevel(self.root)
        dlg.title("设置")
        dlg.configure(bg=C["bg"])
        dlg.geometry("680x430")
        dlg.transient(self.root)
        ff_var = tk.StringVar(value=str(self.config.get("ffmpeg_path") or ""))
        fp_var = tk.StringVar(value=str(self.config.get("ffprobe_path") or ""))
        out_var = tk.StringVar(value=str(self.config.get("default_output_dir") or ""))

        body = tk.Frame(dlg, bg=C["bg"])
        body.pack(fill="both", expand=True, padx=20, pady=16)
        body.grid_columnconfigure(1, weight=1)

        def row(r: int, label: str, var: tk.StringVar, mode: str,
                help_text: str = "") -> None:
            tk.Label(body, text=label, bg=C["bg"], fg=C["text_dim"],
                     font=self.fonts.small, anchor="e").grid(
                row=r, column=0, sticky="e", padx=(0, 10), pady=(10, 0))
            holder = tk.Frame(body, bg=C["bg"])
            holder.grid(row=r, column=1, sticky="ew", pady=(10, 0))
            holder.grid_columnconfigure(0, weight=1)
            entry = ttk.Entry(holder, textvariable=var)
            entry.grid(row=0, column=0, sticky="ew")
            btn = ttk.Button(holder, text="浏览…", style="Ghost.TButton")
            btn.grid(row=0, column=1, padx=(6, 0))

            def browse():
                if mode == "dir":
                    p = filedialog.askdirectory(parent=dlg)
                else:
                    p = filedialog.askopenfilename(parent=dlg)
                if p:
                    var.set(p)

            btn.configure(command=browse)
            if help_text:
                tk.Label(body, text=help_text, bg=C["bg"], fg=C["muted"],
                         font=self.fonts.tiny, anchor="w").grid(
                    row=r + 1, column=1, sticky="w", pady=(0, 2))

        row(0, "FFmpeg 路径", ff_var, "file",
            "留空自动使用程序目录 bin/ 中对应平台的 ffmpeg。")
        row(2, "ffprobe 路径", fp_var, "file",
            "可选。没有 ffprobe 时使用 ffmpeg 读取媒体信息。")
        row(4, "默认输出目录", out_var, "dir",
            "各功能未指定输出文件夹时使用。")

        info = (f"当前 FFmpeg：{self.ffmpeg or '未找到'}\n"
                f"版本：{self.ffmpeg_ver or '—'}\n"
                f"平台：{platform_label()}\n"
                f"扩展目录：{self.plugin_dir}")
        tk.Label(body, text=info, bg=C["panel"], fg=C["muted"], font=self.fonts.tiny,
                 justify="left", anchor="w", padx=10, pady=8).grid(
            row=6, column=0, columnspan=2, sticky="ew", pady=(16, 0))

        def save():
            ff_path = ff_var.get().strip()
            fp_path = fp_var.get().strip()
            out_path = out_var.get().strip()
            if ff_path and not Path(ff_path).is_file():
                messagebox.showwarning("路径无效", "FFmpeg 路径不存在", parent=dlg)
                return
            if fp_path and not Path(fp_path).is_file():
                messagebox.showwarning("路径无效", "ffprobe 路径不存在", parent=dlg)
                return
            if out_path:
                try:
                    ensure_dir(out_path)
                except Exception as exc:
                    messagebox.showwarning("路径无效", f"无法创建输出目录：{exc}", parent=dlg)
                    return
            self.config["ffmpeg_path"] = ff_path
            self.config["ffprobe_path"] = fp_path
            self.config["default_output_dir"] = out_path
            util.save_config(self.config)
            self._refresh_ffmpeg()
            self.ctx.ffmpeg = self.ffmpeg or ""
            self.ctx.ffprobe = self.ffprobe or ""
            self.ctx.settings = self.config
            self._update_ffmpeg_status()
            self._update_status_left()
            self._schedule_preview()
            dlg.destroy()

        def detect():
            ff_var.set("")
            fp_var.set("")
            self._refresh_ffmpeg()
            self.ctx.ffmpeg = self.ffmpeg or ""
            self.ctx.ffprobe = self.ffprobe or ""
            self._update_ffmpeg_status()
            self._update_status_left()
            if self.ffmpeg:
                messagebox.showinfo("已找到 FFmpeg",
                                    f"{self.ffmpeg}\n{self.ffmpeg_ver}", parent=dlg)
            else:
                messagebox.showwarning("未找到", "没有在常见位置找到 ffmpeg。", parent=dlg)

        footer = tk.Frame(dlg, bg=C["bg"])
        footer.pack(fill="x", padx=20, pady=(0, 16))
        ttk.Button(footer, text="打开程序文件夹", style="Ghost.TButton",
                   command=lambda: open_in_file_manager(str(util.app_dir()))).pack(side="left")
        ttk.Button(footer, text="自动检测", style="Ghost.TButton",
                   command=detect).pack(side="left", padx=6)
        ttk.Button(footer, text="保存", style="Accent.TButton",
                   command=save).pack(side="right")
        ttk.Button(footer, text="取消", command=dlg.destroy).pack(side="right", padx=6)

    # ------------------------------------------------------------------ 关闭
    def _on_close(self) -> None:
        if self._running:
            if not messagebox.askyesno("正在执行任务",
                                       "任务尚未完成，确定要停止并退出吗？",
                                       parent=self.root):
                return
            self.runner.cancel()
        try:
            if self.form is not None and self.current is not None:
                self.param_cache[self.current.id] = self.form.values()
            util.save_config(self.config)
        except Exception:
            pass
        self._closing = True
        self.root.after(200, self.root.destroy)


def main() -> None:
    if sys.platform.startswith("win"):
        try:
            import ctypes
            ctypes.windll.shcore.SetProcessDpiAwareness(1)
        except Exception:
            pass
    root = tk.Tk()
    ATVApp(root)
    root.mainloop()
