"""界面控件：滚动容器、表单、命令行预览、日志。"""
from __future__ import annotations

import os
import sys
import tkinter as tk
from pathlib import Path
from tkinter import filedialog, ttk
from typing import Any, Callable, Dict, List, Optional, Sequence

from .api import (
    BoolField, ChoiceField, Field, FileField, FloatField, IntField, Section,
    TextAreaField, TextField,
)
from .theme import C, Fonts
from .util import human_size

VIDEO_FILETYPES = [
    ("视频文件", "*.mp4 *.mov *.mkv *.avi *.webm *.m4v *.flv *.wmv *.ts *.mts *.m2ts *.mpg *.mpeg *.3gp"),
    ("所有文件", "*.*"),
]
AUDIO_FILETYPES = [
    ("音频文件", "*.mp3 *.m4a *.aac *.wav *.flac *.ogg *.opus *.wma *.aiff *.ape *.alac"),
    ("所有文件", "*.*"),
]
IMAGE_FILETYPES = [
    ("图片文件", "*.jpg *.jpeg *.png *.webp *.bmp *.tif *.tiff *.gif *.heic"),
    ("所有文件", "*.*"),
]
SUBTITLE_FILETYPES = [
    ("字幕文件", "*.srt *.ass *.ssa *.vtt"),
    ("所有文件", "*.*"),
]


class ScrollFrame(tk.Frame):
    """可纵向滚动的容器，内部使用 .inner 放置内容。"""

    def __init__(self, master, bg: str = C["bg"], **kwargs) -> None:
        super().__init__(master, bg=bg, **kwargs)
        self.canvas = tk.Canvas(self, bg=bg, highlightthickness=0, bd=0)
        self.vbar = ttk.Scrollbar(self, orient="vertical", command=self.canvas.yview)
        self.canvas.configure(yscrollcommand=self.vbar.set)
        self.canvas.pack(side="left", fill="both", expand=True)
        self.vbar.pack(side="right", fill="y")
        self.inner = tk.Frame(self.canvas, bg=bg)
        self._window = self.canvas.create_window((0, 0), window=self.inner, anchor="nw")
        self.inner.bind("<Configure>", self._on_inner_configure)
        self.canvas.bind("<Configure>", self._on_canvas_configure)
        # 全局绑定，但只处理指针位于本容器内的滚动
        self.canvas.bind_all("<MouseWheel>", self._on_wheel, add="+")
        self.canvas.bind_all("<Button-4>", self._on_wheel_linux, add="+")
        self.canvas.bind_all("<Button-5>", self._on_wheel_linux, add="+")

    def _on_inner_configure(self, _event=None) -> None:
        self.canvas.configure(scrollregion=self.canvas.bbox("all"))

    def _on_canvas_configure(self, event) -> None:
        self.canvas.itemconfigure(self._window, width=event.width)

    def _contains(self, widget) -> bool:
        while widget is not None:
            if widget is self:
                return True
            widget = getattr(widget, "master", None)
        return False

    def _on_wheel(self, event) -> None:
        widget = event.widget
        if not self._contains(widget):
            return
        if isinstance(widget, (tk.Text, tk.Listbox)):
            return
        if sys.platform == "darwin":
            delta = -event.delta
            if abs(delta) < 1:
                delta = -1 if event.delta > 0 else 1
        else:
            delta = -int(event.delta / 120) if event.delta else 0
        if delta:
            self.canvas.yview_scroll(delta, "units")

    def _on_wheel_linux(self, event) -> None:
        if not self._contains(event.widget):
            return
        self.canvas.yview_scroll(-1 if event.num == 4 else 1, "units")

    def scroll_top(self) -> None:
        self.canvas.yview_moveto(0)

    def scroll_to_widget(self, widget: tk.Widget) -> None:
        """把内部某个控件滚动到可见区域（用于侧边栏选中项）。"""
        try:
            self.canvas.update_idletasks()
            y = widget.winfo_rooty() - self.inner.winfo_rooty()
            total = max(1, self.inner.winfo_height())
            view = max(1, self.canvas.winfo_height())
            if total <= view:
                return
            offset = max(0, min(total - view, y - 30))
            self.canvas.yview_moveto(offset / (total - view))
        except Exception:
            pass


class NavItem(tk.Frame):
    """侧边栏功能入口。"""

    def __init__(self, master, title: str, subtitle: str, command: Callable[[], None],
                 fonts: Fonts, badge: str = "") -> None:
        super().__init__(master, bg=C["sidebar"], cursor="hand2")
        self._command = command
        self._selected = False
        self._fonts = fonts
        self.bar = tk.Frame(self, bg=C["sidebar"], width=3)
        self.bar.pack(side="left", fill="y")
        self.content = tk.Frame(self, bg=C["sidebar"])
        self.content.pack(side="left", fill="both", expand=True, padx=(10, 8), pady=6)
        top = tk.Frame(self.content, bg=C["sidebar"])
        top.pack(fill="x")
        self.label = tk.Label(top, text=title, bg=C["sidebar"], fg=C["text_dim"],
                              font=fonts.base, anchor="w", justify="left")
        self.label.pack(side="left", fill="x", expand=True)
        self.badge_label = None
        if badge:
            self.badge_label = tk.Label(top, text=badge, bg=C["accent_dark"],
                                        fg="#ffffff", font=fonts.tiny,
                                        padx=5, pady=0)
            self.badge_label.pack(side="right", padx=(4, 0))
        self.sub = tk.Label(self.content, text=subtitle, bg=C["sidebar"],
                            fg=C["muted"], font=fonts.tiny, anchor="w",
                            justify="left")
        if subtitle:
            self.sub.pack(fill="x")
        self._widgets = [self, self.content, top, self.label, self.sub]
        if self.badge_label:
            self._widgets.append(self.badge_label)
        for w in self._widgets:
            w.bind("<Button-1>", self._on_click)
            w.bind("<Enter>", self._on_enter)
            w.bind("<Leave>", self._on_leave)

    def _paint(self, bg: str, fg_bar: str = C["sidebar"],
               fg: str = C["text_dim"]) -> None:
        self.configure(bg=bg)
        self.bar.configure(bg=fg_bar)
        for w in (self.content, getattr(self, "label").master):
            w.configure(bg=bg)
        self.label.configure(bg=bg, fg=fg)
        self.sub.configure(bg=bg)
        if self.badge_label:
            self.badge_label.configure(bg=C["accent_dark"])

    def set_selected(self, selected: bool) -> None:
        self._selected = selected
        if selected:
            self._paint(C["selection"], C["accent"], C["text"])
            self.label.configure(font=(self._fonts.ui_family, self._fonts.base[1], "bold"))
        else:
            self._paint(C["sidebar"], C["sidebar"], C["text_dim"])
            self.label.configure(font=self._fonts.base)

    def _on_click(self, _event=None) -> None:
        self._command()

    def _on_enter(self, _event=None) -> None:
        if not self._selected:
            self._paint(C["card"], C["sidebar"], C["text"])

    def _on_leave(self, _event=None) -> None:
        if not self._selected:
            self._paint(C["sidebar"], C["sidebar"], C["text_dim"])


class FormBuilder:
    """根据 Feature.fields 生成表单，并负责取值/赋值。"""

    def __init__(self, parent: tk.Widget, feature, fonts: Fonts,
                 on_change: Callable[[], None]) -> None:
        self.parent = parent
        self.feature = feature
        self.fonts = fonts
        self.on_change = on_change
        self.vars: Dict[str, tk.Variable] = {}
        self.widgets: Dict[str, Any] = {}
        self.list_values: Dict[str, List[str]] = {}
        self.text_widgets: Dict[str, tk.Text] = {}
        self.errors: Dict[str, str] = {}
        self._suspend = False
        self._wrap_labels: List[tk.Label] = []
        self.frame = tk.Frame(parent, bg=C["bg"])
        self.frame.pack(fill="both", expand=True, padx=26, pady=(4, 24))
        self.frame.grid_columnconfigure(0, minsize=120, weight=0)
        self.frame.grid_columnconfigure(1, weight=1)
        self.frame.bind("<Configure>", self._on_resize)
        self.row = 0
        self._build()

    def _on_resize(self, event) -> None:
        width = max(240, int(event.width) - 170)
        for label in self._wrap_labels:
            try:
                label.configure(wraplength=width)
            except Exception:
                pass

    # ---------------------------------------------------------------- build
    def _build(self) -> None:
        if getattr(self.feature, "notes", ""):
            note = tk.Label(self.frame, text=self.feature.notes, bg=C["bg"],
                            fg=C["text_dim"], font=self.fonts.small,
                            justify="left", anchor="w", wraplength=720)
            note.grid(row=self.row, column=0, columnspan=2, sticky="ew", pady=(4, 14))
            self._wrap_labels.append(note)
            self.row += 1
        for item in self.feature.fields:
            if isinstance(item, Section):
                self._add_section(item)
            elif isinstance(item, Field):
                self._add_field(item)

    def _add_section(self, section: Section) -> None:
        holder = tk.Frame(self.frame, bg=C["bg"])
        holder.grid(row=self.row, column=0, columnspan=2, sticky="ew",
                    pady=(18 if self.row else 6, 6))
        line = tk.Frame(holder, bg=C["accent"], width=3, height=16)
        line.pack(side="left", padx=(0, 8))
        line.pack_propagate(False)
        tk.Label(holder, text=section.title, bg=C["bg"], fg=C["text"],
                 font=self.fonts.h3, anchor="w").pack(side="left")
        self.row += 1
        if section.help:
            help_label = tk.Label(self.frame, text=section.help, bg=C["bg"],
                                  fg=C["muted"], font=self.fonts.tiny, anchor="w",
                                  justify="left", wraplength=720)
            help_label.grid(row=self.row, column=0, columnspan=2, sticky="ew",
                            pady=(0, 4))
            self._wrap_labels.append(help_label)
            self.row += 1

    def _label(self, field: Field, r: int) -> None:
        tk.Label(self.frame, text=field.label + (" *" if field.required else ""),
                 bg=C["bg"], fg=C["text_dim"], font=self.fonts.base,
                 anchor="ne", justify="right").grid(
            row=r, column=0, sticky="ne", padx=(0, 14), pady=(8, 0))

    def _help(self, field: Field, r: int) -> None:
        if field.help:
            help_label = tk.Label(self.frame, text=field.help, bg=C["bg"],
                                  fg=C["muted"], font=self.fonts.tiny, anchor="w",
                                  justify="left", wraplength=680)
            help_label.grid(row=r, column=1, sticky="ew", pady=(2, 0))
            self._wrap_labels.append(help_label)

    def _add_field(self, field: Field) -> None:
        r = self.row
        if isinstance(field, BoolField):
            var = tk.BooleanVar(value=bool(field.default))
            self.vars[field.key] = var
            cb = ttk.Checkbutton(self.frame, text=field.label, variable=var,
                                 command=self._changed)
            cb.grid(row=r, column=1, sticky="w", pady=(8, 0))
            self.widgets[field.key] = cb
            self._help(field, r + 1)
            self.row += 2 if field.help else 1
            return

        self._label(field, r)
        if isinstance(field, TextAreaField):
            box = tk.Frame(self.frame, bg=C["input"], highlightthickness=1,
                           highlightbackground=C["border"],
                           highlightcolor=C["accent"])
            box.grid(row=r, column=1, sticky="ew", pady=(8, 0))
            text = tk.Text(box, height=field.height, bg=C["input"], fg=C["text"],
                           insertbackground=C["text"], relief="flat", bd=0,
                           font=self.fonts.mono, wrap="word", padx=8, pady=6,
                           selectbackground=C["selection"])
            text.insert("1.0", str(field.default or ""))
            text.pack(fill="both", expand=True)
            text.bind("<<Modified>>", lambda _e, t=text: self._on_text_modified(t))
            self.text_widgets[field.key] = text
            self.widgets[field.key] = text
            self._help(field, r + 1)
            self.row += 2 if field.help else 1
            return

        if isinstance(field, ChoiceField):
            var = tk.StringVar(value=field.label_for(field.default))
            self.vars[field.key] = var
            combo = ttk.Combobox(self.frame, textvariable=var, values=field.labels(),
                                 state="normal" if field.editable else "readonly")
            combo.grid(row=r, column=1, sticky="ew", pady=(8, 0))
            combo.bind("<<ComboboxSelected>>", lambda _e: self._changed())
            self.widgets[field.key] = combo
            self._help(field, r + 1)
            self.row += 2 if field.help else 1
            return

        if isinstance(field, FileField):
            var = tk.StringVar(value=str(field.default or ""))
            self.vars[field.key] = var
            if field.multiple:
                self._build_multi_file(field, r, var)
            else:
                self._build_file(field, r, var)
            self._help(field, r + 1)
            self.row += 2 if field.help else 1
            return

        # 文本 / 数字
        var = tk.StringVar(value=str(field.default if field.default is not None else ""))
        self.vars[field.key] = var
        entry = ttk.Entry(self.frame, textvariable=var)
        entry.grid(row=r, column=1, sticky="ew", pady=(8, 0))
        var.trace_add("write", lambda *_a: self._changed())
        self.widgets[field.key] = entry
        self._help(field, r + 1)
        self.row += 2 if field.help else 1

    def _build_file(self, field: FileField, r: int, var: tk.StringVar) -> None:
        holder = tk.Frame(self.frame, bg=C["bg"])
        holder.grid(row=r, column=1, sticky="ew", pady=(8, 0))
        holder.grid_columnconfigure(0, weight=1)
        entry = ttk.Entry(holder, textvariable=var)
        entry.grid(row=0, column=0, sticky="ew")
        var.trace_add("write", lambda *_a: self._changed())
        label = {"open": "选择…", "save": "另存为…", "dir": "选择…"}[field.mode]
        btn = ttk.Button(holder, text=label, style="Ghost.TButton",
                         command=lambda: self._browse_file(field, var))
        btn.grid(row=0, column=1, padx=(6, 0))
        self.widgets[field.key] = entry

    def _build_multi_file(self, field: FileField, r: int, var: tk.StringVar) -> None:
        holder = tk.Frame(self.frame, bg=C["bg"])
        holder.grid(row=r, column=1, sticky="ew", pady=(8, 0))
        holder.grid_columnconfigure(0, weight=1)
        listbox = tk.Listbox(holder, height=3, bg=C["input"], fg=C["text"],
                             selectbackground=C["selection"], selectforeground=C["text"],
                             relief="flat", bd=0, highlightthickness=1,
                             highlightbackground=C["border"],
                             highlightcolor=C["accent"],
                             font=self.fonts.small, activestyle="none")
        listbox.grid(row=0, column=0, sticky="ew")
        self.list_values[field.key] = []
        var.set("")
        self.widgets[field.key] = listbox
        buttons = tk.Frame(holder, bg=C["bg"])
        buttons.grid(row=0, column=1, sticky="ns", padx=(6, 0))
        for text, cmd in (
            ("添加…", lambda: self._add_files(field, listbox)),
            ("移除", lambda: self._remove_files(field, listbox)),
            ("清空", lambda: self._clear_files(field, listbox)),
        ):
            ttk.Button(buttons, text=text, style="Ghost.TButton",
                       command=cmd).pack(fill="x", pady=1)

    # ------------------------------------------------------------- handlers
    def _browse_file(self, field: FileField, var: tk.StringVar) -> None:
        current = var.get().strip()
        if field.mode == "dir":
            initial = current or str(Path.home())
            path = filedialog.askdirectory(initialdir=initial, parent=self.frame.winfo_toplevel())
            if path:
                var.set(path)
            return
        if field.mode == "save":
            initial_dir = str(Path(current).parent) if current else str(Path.home())
            initial_file = Path(current).name if current else ""
            path = filedialog.asksaveasfilename(
                initialdir=initial_dir, initialfile=initial_file,
                filetypes=field.filetypes or [("所有文件", "*.*")],
                parent=self.frame.winfo_toplevel(),
            )
            if path:
                var.set(path)
            return
        initial_dir = str(Path(current).parent) if current else str(Path.home())
        path = filedialog.askopenfilename(
            initialdir=initial_dir,
            filetypes=field.filetypes or [("所有文件", "*.*")],
            parent=self.frame.winfo_toplevel(),
        )
        if path:
            var.set(path)

    def _add_files(self, field: FileField, listbox: tk.Listbox) -> None:
        initial = str(Path.home())
        paths = filedialog.askopenfilenames(
            initialdir=initial,
            filetypes=field.filetypes or [("所有文件", "*.*")],
            parent=self.frame.winfo_toplevel(),
        )
        if not paths:
            return
        current = self.list_values.setdefault(field.key, [])
        for p in paths:
            if p not in current:
                current.append(p)
                listbox.insert("end", p)
        self._changed()

    def _remove_files(self, field: FileField, listbox: tk.Listbox) -> None:
        selection = list(listbox.curselection())
        current = self.list_values.setdefault(field.key, [])
        for idx in reversed(selection):
            listbox.delete(idx)
            if 0 <= idx < len(current):
                current.pop(idx)
        self._changed()

    def _clear_files(self, field: FileField, listbox: tk.Listbox) -> None:
        listbox.delete(0, "end")
        self.list_values[field.key] = []
        self._changed()

    def _on_text_modified(self, text: tk.Text) -> None:
        try:
            text.edit_modified(False)
        except Exception:
            pass
        self._changed()

    def _changed(self) -> None:
        if self._suspend:
            return
        self.errors.clear()
        try:
            self.on_change()
        except Exception:
            pass

    # ---------------------------------------------------------------- values
    def values(self) -> Dict[str, Any]:
        out: Dict[str, Any] = {}
        self.errors = {}
        for field in self.feature.fields:
            if not isinstance(field, Field):
                continue
            key = field.key
            if isinstance(field, BoolField):
                out[key] = bool(self.vars[key].get())
            elif isinstance(field, TextAreaField):
                text = self.text_widgets[key]
                out[key] = text.get("1.0", "end-1c")
            elif isinstance(field, ChoiceField):
                label = str(self.vars[key].get())
                label_to_value = dict(zip(field.labels(), field.values()))
                out[key] = label_to_value.get(label, label)
            elif isinstance(field, FileField):
                if field.multiple:
                    out[key] = list(self.list_values.get(key, []))
                else:
                    out[key] = str(self.vars[key].get()).strip()
            elif isinstance(field, IntField):
                raw = str(self.vars[key].get()).strip()
                try:
                    value = int(float(raw)) if raw else int(field.default)
                except ValueError:
                    self.errors[key] = f"“{field.label}”需要是整数"
                    value = int(field.default)
                out[key] = max(field.min, min(field.max, value))
            elif isinstance(field, FloatField):
                raw = str(self.vars[key].get()).strip()
                try:
                    value = float(raw) if raw else float(field.default)
                except ValueError:
                    self.errors[key] = f"“{field.label}”需要是数字"
                    value = float(field.default)
                out[key] = max(field.min, min(field.max, value))
            else:
                out[key] = str(self.vars[key].get())
        return out

    def set_values(self, values: Dict[str, Any]) -> None:
        self._suspend = True
        try:
            for field in self.feature.fields:
                if not isinstance(field, Field) or field.key not in values:
                    continue
                value = values[field.key]
                key = field.key
                if isinstance(field, TextAreaField):
                    if key in self.text_widgets:
                        self.text_widgets[key].delete("1.0", "end")
                        self.text_widgets[key].insert("1.0", str(value))
                elif isinstance(field, FileField) and field.multiple:
                    items = list(value or [])
                    self.list_values[key] = items
                    lb = self.widgets.get(key)
                    if isinstance(lb, tk.Listbox):
                        lb.delete(0, "end")
                        for item in items:
                            lb.insert("end", item)
                elif isinstance(field, ChoiceField):
                    self.vars[key].set(field.label_for(value))
                elif isinstance(field, FileField):
                    self.vars[key].set(str(value or ""))
                elif isinstance(field, BoolField):
                    self.vars[key].set(bool(value))
                else:
                    self.vars[key].set(str(value))
        finally:
            self._suspend = False

    def field_widget(self, key: str):
        return self.widgets.get(key)

class ProgressBar(tk.Canvas):
    """自绘进度条，避免 ttk clam 主题把 trough 画成主题色。"""

    def __init__(self, master, height: int = 8, bg: str = C["panel"],
                 trough: str = C["card"], fill: str = C["accent"], **kwargs) -> None:
        super().__init__(master, height=height, bg=bg, highlightthickness=0,
                         bd=0, **kwargs)
        self._height = height
        self._trough = trough
        self._fill = fill
        self._value = 0.0
        self.bind("<Configure>", lambda _e: self._draw())

    def set_value(self, value: float) -> None:
        self._value = max(0.0, min(100.0, float(value)))
        self._draw()

    def get(self) -> float:
        return self._value

    def _draw(self) -> None:
        self.delete("all")
        width = max(1, self.winfo_width())
        height = max(2, self.winfo_height())
        r = height / 2.0
        y = height / 2.0
        right = max(r, width - r)
        self.create_line(r, y, right, y, fill=self._trough, width=height,
                         capstyle=tk.ROUND)
        fill_width = (right - r) * self._value / 100.0
        if fill_width > 0.5:
            self.create_line(r, y, r + fill_width, y, fill=self._fill,
                             width=height, capstyle=tk.ROUND)



class CommandView(tk.Frame):
    """命令预览面板。"""

    def __init__(self, master, fonts: Fonts) -> None:
        super().__init__(master, bg=C["panel"])
        self.fonts = fonts
        self.commands: List[str] = []
        header = tk.Frame(self, bg=C["panel"])
        header.pack(fill="x", padx=10, pady=(6, 2))
        tk.Label(header, text="任务命令", bg=C["panel"], fg=C["text_dim"],
                 font=fonts.small).pack(side="left")
        self.count_label = tk.Label(header, text="", bg=C["panel"], fg=C["muted"],
                                    font=fonts.tiny)
        self.count_label.pack(side="left", padx=8)
        self.copy_btn = ttk.Button(header, text="复制", style="Ghost.TButton",
                                   command=self.copy)
        self.copy_btn.pack(side="right")
        body = tk.Frame(self, bg=C["panel"])
        body.pack(fill="both", expand=True, padx=10, pady=(0, 8))
        self.text = tk.Text(body, height=4, bg=C["input"], fg=C["text_dim"],
                            insertbackground=C["text"], relief="flat", bd=0,
                            highlightthickness=1, highlightbackground=C["border"],
                            font=fonts.mono, wrap="char", padx=8, pady=6,
                            selectbackground=C["selection"])
        bar = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        self.text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.text.configure(state="disabled")

    def set_commands(self, commands: Sequence[str], note: str = "") -> None:
        self.commands = list(commands)
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        if commands:
            shown = commands[:8]
            for i, cmd in enumerate(shown):
                if i:
                    self.text.insert("end", "\n")
                self.text.insert("end", cmd)
            if len(commands) > len(shown):
                self.text.insert("end", f"\n… 以及另外 {len(commands) - len(shown)} 条任务")
            self.count_label.configure(text=f"{len(commands)} 条任务" + (f" · {note}" if note else ""))
        else:
            self.text.insert("end", note or "填写上方参数后，这里会显示将要执行的 FFmpeg 命令。")
            self.count_label.configure(text="")
        self.text.configure(state="disabled")

    def copy(self) -> None:
        if not self.commands:
            return
        try:
            self.clipboard_clear()
            self.clipboard_append("\n".join(self.commands))
        except Exception:
            pass


class LogView(tk.Frame):
    """运行日志。"""

    def __init__(self, master, fonts: Fonts) -> None:
        super().__init__(master, bg=C["panel"])
        self.fonts = fonts
        body = tk.Frame(self, bg=C["panel"])
        body.pack(fill="both", expand=True, padx=10, pady=6)
        self.text = tk.Text(body, height=6, bg=C["input"], fg=C["text_dim"],
                            insertbackground=C["text"], relief="flat", bd=0,
                            highlightthickness=1, highlightbackground=C["border"],
                            font=fonts.mono, wrap="word", padx=8, pady=6,
                            selectbackground=C["selection"], state="disabled")
        bar = ttk.Scrollbar(body, orient="vertical", command=self.text.yview)
        self.text.configure(yscrollcommand=bar.set)
        self.text.pack(side="left", fill="both", expand=True)
        bar.pack(side="right", fill="y")
        self.text.tag_configure("cmd", foreground=C["accent"])
        self.text.tag_configure("err", foreground=C["danger"])
        self.text.tag_configure("ok", foreground=C["success"])
        self.text.tag_configure("warn", foreground=C["warn"])
        self.text.tag_configure("dim", foreground=C["muted"])

    def append(self, message: str, tag: Optional[str] = None) -> None:
        self.text.configure(state="normal")
        self.text.insert("end", message + "\n", tag or ())
        lines = int(self.text.index("end-1c").split(".")[0])
        if lines > 2500:
            self.text.delete("1.0", f"{lines - 2000}.0")
        self.text.see("end")
        self.text.configure(state="disabled")

    def clear(self) -> None:
        self.text.configure(state="normal")
        self.text.delete("1.0", "end")
        self.text.configure(state="disabled")


class InfoLine(tk.Frame):
    def __init__(self, master, label: str, value: str, fonts: Fonts,
                 bg: str = C["panel"], color: str = C["text_dim"]) -> None:
        super().__init__(master, bg=bg)
        tk.Label(self, text=label, bg=bg, fg=C["muted"],
                 font=fonts.tiny).pack(side="left")
        self.value = tk.Label(self, text=value, bg=bg, fg=color,
                              font=fonts.tiny)
        self.value.pack(side="left", padx=(5, 12))
