# -*- coding: utf-8 -*-
"""Windows DPI 感知：避免 tkinter 窗口在高分屏下被系统位图拉伸变模糊。"""
from __future__ import annotations

import ctypes


def enable_dpi_awareness() -> int:
    """必须在创建任何 Tk 窗口前调用；返回系统 DPI（96/120/144...）。"""
    try:
        ctypes.windll.shcore.SetProcessDpiAwareness(2)  # PER_MONITOR_AWARE
    except Exception:
        try:
            ctypes.windll.user32.SetProcessDPIAware()
        except Exception:
            pass
    dpi = 96
    try:
        dpi = int(ctypes.windll.user32.GetDpiForSystem())
    except Exception:
        try:
            u = ctypes.windll.user32
            hdc = u.GetDC(0)
            dpi = int(ctypes.windll.gdi32.GetDeviceCaps(hdc, 90))  # LOGPIXELSY
            u.ReleaseDC(0, hdc)
        except Exception:
            dpi = 96
    return max(96, min(dpi, 384))


def apply(root, dpi: int) -> float:
    """让 Tk 按真实 DPI 渲染字体，返回物理像素缩放系数。"""
    try:
        root.tk.call("tk", "scaling", dpi / 72.0)
    except Exception:
        pass
    return dpi / 96.0


def px(value: float, scale: float) -> int:
    return max(1, int(round(value * scale)))


def scale_padding(widget, scale: float):
    """构建完界面后调用一次，把 pack 间距与控件内边距按 DPI 缩放。"""
    if abs(scale - 1.0) < 0.01:
        return
    try:
        info = widget.pack_info()
    except Exception:
        info = None
    if info:
        kw = {}
        for key in ("padx", "pady"):
            v = info.get(key)
            if isinstance(v, (tuple, list)):
                kw[key] = tuple(px(float(x), scale) for x in v)
            elif v not in (None, ""):
                kw[key] = px(float(v), scale)
        if kw:
            try:
                widget.pack_configure(**kw)
            except Exception:
                pass
    for key in ("padx", "pady"):
        try:
            v = widget.cget(key)
            if v not in (None, ""):
                widget.configure(**{key: px(float(v), scale)})
        except Exception:
            pass
    for child in widget.winfo_children():
        scale_padding(child, scale)
