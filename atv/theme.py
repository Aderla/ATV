"""界面配色与 ttk 样式（深色、跨平台一致）。"""
from __future__ import annotations

import sys
import tkinter as tk
from tkinter import font as tkfont
from tkinter import ttk

C = {
    "bg": "#0e1117",
    "sidebar": "#12161f",
    "panel": "#161b25",
    "card": "#1b2130",
    "card_hover": "#222a3b",
    "input": "#0f141c",
    "border": "#2a3346",
    "border_light": "#38445c",
    "text": "#e8ecf4",
    "text_dim": "#a7b1c4",
    "muted": "#77839a",
    "accent": "#4c8dff",
    "accent_hover": "#6aa3ff",
    "accent_dark": "#2f6fe0",
    "success": "#3ddc97",
    "danger": "#ff6b6b",
    "warn": "#ffc857",
    "selection": "#22304a",
    "white": "#ffffff",
}


def _pick_family(candidates, fallback="TkDefaultFont"):
    try:
        available = set(tkfont.families())
    except Exception:
        return fallback
    for name in candidates:
        if name in available:
            return name
    return fallback


class Fonts:
    def __init__(self) -> None:
        mac = sys.platform == "darwin"
        win = sys.platform.startswith("win")
        self.ui_family = _pick_family(
            (["PingFang SC", "Helvetica Neue", "Microsoft YaHei UI",
              "Microsoft YaHei", "Segoe UI", "Noto Sans CJK SC", "Arial"]),
            "TkDefaultFont",
        )
        self.mono_family = _pick_family(
            (["SF Mono", "Menlo", "Consolas", "DejaVu Sans Mono", "Courier New"]),
            "TkFixedFont",
        )
        base = 13 if mac else (10 if win else 11)
        self.base = (self.ui_family, base)
        self.small = (self.ui_family, max(9, base - 2))
        self.tiny = (self.ui_family, max(8, base - 3))
        self.title = (self.ui_family, base + 8, "bold")
        self.h2 = (self.ui_family, base + 3, "bold")
        self.h3 = (self.ui_family, base + 1, "bold")
        self.mono = (self.mono_family, max(9, base - 2))


def apply_theme(root: tk.Misc) -> Fonts:
    fonts = Fonts()
    root.configure(bg=C["bg"])

    # 全局默认字体：让原生控件也跟随
    for name in ("TkDefaultFont", "TkTextFont", "TkMenuFont", "TkHeadingFont",
                 "TkCaptionFont", "TkSmallCaptionFont", "TkTooltipFont"):
        try:
            tkfont.nametofont(name).configure(family=fonts.ui_family, size=fonts.base[1])
        except Exception:
            pass
    try:
        tkfont.nametofont("TkFixedFont").configure(family=fonts.mono_family,
                                                   size=fonts.mono[1])
    except Exception:
        pass

    style = ttk.Style(root)
    try:
        style.theme_use("clam")
    except tk.TclError:
        pass

    style.configure(".", background=C["bg"], foreground=C["text"],
                    fieldbackground=C["input"], bordercolor=C["border"],
                    lightcolor=C["border"], darkcolor=C["border"],
                    troughcolor=C["input"], focuscolor=C["accent"],
                    selectbackground=C["selection"], selectforeground=C["text"],
                    font=fonts.base)
    style.configure("TFrame", background=C["bg"])
    style.configure("Panel.TFrame", background=C["panel"])
    style.configure("Card.TFrame", background=C["card"])
    style.configure("Sidebar.TFrame", background=C["sidebar"])
    style.configure("TLabel", background=C["bg"], foreground=C["text"],
                    font=fonts.base)
    style.configure("Panel.TLabel", background=C["panel"], foreground=C["text"])
    style.configure("Muted.TLabel", background=C["bg"], foreground=C["muted"],
                    font=fonts.small)
    style.configure("MutedPanel.TLabel", background=C["panel"], foreground=C["muted"],
                    font=fonts.small)
    style.configure("CardMuted.TLabel", background=C["card"], foreground=C["muted"],
                    font=fonts.small)
    style.configure("H1.TLabel", background=C["bg"], foreground=C["text"],
                    font=fonts.title)
    style.configure("H2.TLabel", background=C["bg"], foreground=C["text"],
                    font=fonts.h2)
    style.configure("H3.TLabel", background=C["bg"], foreground=C["text"],
                    font=fonts.h3)
    style.configure("Accent.TLabel", background=C["bg"], foreground=C["accent"],
                    font=fonts.small)

    style.configure("TButton", background=C["card"], foreground=C["text"],
                    bordercolor=C["border"], lightcolor=C["card"],
                    darkcolor=C["card"], relief="flat", padding=(12, 6),
                    font=fonts.base)
    style.map("TButton",
              background=[("active", C["card_hover"]), ("pressed", C["selection"]),
                          ("disabled", C["panel"])],
              foreground=[("disabled", C["muted"])],
              bordercolor=[("focus", C["accent"])])
    style.configure("Accent.TButton", background=C["accent"], foreground="#ffffff",
                    bordercolor=C["accent"], lightcolor=C["accent"],
                    darkcolor=C["accent"], padding=(18, 8),
                    font=(fonts.ui_family, fonts.base[1], "bold"))
    style.map("Accent.TButton",
              background=[("active", C["accent_hover"]), ("pressed", C["accent_dark"]),
                          ("disabled", "#2a3446")],
              foreground=[("disabled", "#7d879b")],
              bordercolor=[("active", C["accent_hover"])])
    style.configure("Danger.TButton", background="#3a1f26", foreground=C["danger"],
                    bordercolor="#5a2b34", padding=(12, 6))
    style.map("Danger.TButton", background=[("active", "#4a252e")])
    style.configure("Ghost.TButton", background=C["panel"], foreground=C["text_dim"],
                    bordercolor=C["border"], padding=(8, 4), font=fonts.small)
    style.map("Ghost.TButton", background=[("active", C["card"])])

    style.configure("TEntry", fieldbackground=C["input"], foreground=C["text"],
                    insertcolor=C["text"], bordercolor=C["border"],
                    lightcolor=C["border"], darkcolor=C["border"],
                    padding=(8, 5), relief="flat")
    style.map("TEntry",
              bordercolor=[("focus", C["accent"])],
              lightcolor=[("focus", C["accent"])])
    style.configure("TCombobox", fieldbackground=C["input"], background=C["input"],
                    foreground=C["text"], arrowcolor=C["text_dim"],
                    bordercolor=C["border"], lightcolor=C["border"],
                    darkcolor=C["border"], padding=(6, 4))
    style.map("TCombobox",
              fieldbackground=[("readonly", C["input"])],
              foreground=[("readonly", C["text"])],
              bordercolor=[("focus", C["accent"])],
              arrowcolor=[("active", C["accent"])])
    style.configure("TCheckbutton", background=C["bg"], foreground=C["text"],
                    indicatorcolor=C["input"], indicatorbackground=C["input"],
                    focuscolor=C["accent"], padding=(2, 3))
    style.map("TCheckbutton",
              background=[("active", C["bg"])],
              indicatorcolor=[("selected", C["accent"])],
              foreground=[("disabled", C["muted"])])
    style.configure("Card.TCheckbutton", background=C["card"], foreground=C["text"],
                    indicatorcolor=C["input"])
    style.map("Card.TCheckbutton", background=[("active", C["card"])],
              indicatorcolor=[("selected", C["accent"])])

    style.configure("TNotebook", background=C["panel"], borderwidth=0,
                    tabmargins=(0, 0, 0, 0))
    style.configure("TNotebook.Tab", background=C["panel"], foreground=C["muted"],
                    padding=(14, 6), borderwidth=0, font=fonts.small)
    style.map("TNotebook.Tab",
              background=[("selected", C["card"])],
              foreground=[("selected", C["text"])])

    style.configure("TProgressbar", background=C["accent"],
                    troughcolor=C["card"], bordercolor=C["card"],
                    lightcolor=C["card"], darkcolor=C["card"], thickness=8)
    style.configure("Vertical.TScrollbar", background=C["card"],
                    troughcolor=C["bg"], bordercolor=C["bg"],
                    arrowcolor=C["muted"], width=10)
    style.map("Vertical.TScrollbar", background=[("active", C["border_light"])])
    style.configure("TSeparator", background=C["border"])

    root.option_add("*TCombobox*Listbox.background", C["card"])
    root.option_add("*TCombobox*Listbox.foreground", C["text"])
    root.option_add("*TCombobox*Listbox.selectBackground", C["selection"])
    root.option_add("*TCombobox*Listbox.selectForeground", C["text"])
    root.option_add("*TCombobox*Listbox.font", fonts.base)
    root.option_add("*Menu.background", C["card"])
    root.option_add("*Menu.foreground", C["text"])
    root.option_add("*Menu.activeBackground", C["selection"])
    root.option_add("*Menu.activeForeground", C["text"])
    return fonts
