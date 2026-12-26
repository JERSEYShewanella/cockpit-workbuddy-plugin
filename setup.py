#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目驾驶舱 · 单文件安装器
=====================
双击弹出路径选择，装完生成桌面快捷方式、按需 Skill 与一句给 WorkBuddy 的指令。
"""
from __future__ import annotations

import ctypes
import os
import shutil
import subprocess
import sys
import time
import tkinter as tk
import uuid
from ctypes import wintypes
from pathlib import Path
from tkinter import filedialog, font as tkfont

from dpi import apply as apply_dpi, enable_dpi_awareness, px as dpi_px, scale_padding

SYS_DPI = enable_dpi_awareness()  # 必须在创建任何 Tk 窗口前调用

APP = Path(sys.executable).resolve().parent if getattr(sys, "frozen", False) \
     else Path(__file__).resolve().parent

TITLE = "项目驾驶舱 · 安装"
DESKTOP_LNK = "项目驾驶舱.lnk"


class GUID(ctypes.Structure):
    _fields_ = [("Data1", wintypes.DWORD), ("Data2", wintypes.WORD),
                ("Data3", wintypes.WORD), ("Data4", ctypes.c_ubyte * 8)]


def guid(s):
    return GUID.from_buffer_copy(uuid.UUID(s).bytes_le)


CLSID_ShellLink = guid("00021401-0000-0000-C000-000000000046")
IID_IShellLinkW = guid("000214F9-0000-0000-C000-000000000046")
IID_IPersistFile = guid("0000010B-0000-0000-C000-000000000046")
ole32 = ctypes.OleDLL("ole32")


def vtbl(ptr, idx, restype, argtypes, *args):
    vtable = ctypes.cast(ptr, ctypes.POINTER(ctypes.c_void_p)).contents.value
    addr = ctypes.cast(vtable, ctypes.POINTER(ctypes.c_void_p))[idx]
    fn = ctypes.WINFUNCTYPE(restype, ctypes.c_void_p, *argtypes)(addr)
    return fn(ptr, *args)


def check(hr, what):
    if hr < 0:
        raise OSError(f"{what} failed: 0x{hr & 0xFFFFFFFF:08X}")


def desktop_dir() -> Path:
    buf = ctypes.create_unicode_buffer(1024)
    ctypes.windll.shell32.SHGetFolderPathW(None, 0, None, 0, buf)
    return Path(buf.value)


def make_desktop_shortcut(exe: Path):
    ole32.CoInitialize(None)
    link = ctypes.c_void_p()
    check(ole32.CoCreateInstance(ctypes.byref(CLSID_ShellLink), None, 1,
                                 ctypes.byref(IID_IShellLinkW), ctypes.byref(link)), "create")
    try:
        check(vtbl(link, 20, ctypes.c_long, [ctypes.c_wchar_p], str(exe)), "SetPath")
        check(vtbl(link, 9, ctypes.c_long, [ctypes.c_wchar_p], str(exe.parent)), "SetWorkingDirectory")
        check(vtbl(link, 7, ctypes.c_long, [ctypes.c_wchar_p], "项目驾驶舱独立悬浮窗"), "SetDescription")
        check(vtbl(link, 17, ctypes.c_long, [ctypes.c_wchar_p, ctypes.c_int], str(exe), 0), "SetIconLocation")
        pf = ctypes.c_void_p()
        check(vtbl(link, 0, ctypes.c_long, [ctypes.POINTER(GUID), ctypes.POINTER(ctypes.c_void_p)],
                   ctypes.byref(IID_IPersistFile), ctypes.byref(pf)), "QI")
        try:
            check(vtbl(pf, 6, ctypes.c_long, [ctypes.c_wchar_p, wintypes.BOOL],
                       str(desktop_dir() / DESKTOP_LNK), True), "Save")
        finally:
            vtbl(pf, 2, ctypes.c_ulong, [])
    finally:
        vtbl(link, 2, ctypes.c_ulong, [])
        ole32.CoUninitialize()


def source_exe() -> Path | None:
    for p in [Path(getattr(sys, "_MEIPASS", APP)) / "cockpit.exe",
              APP / "cockpit.exe", APP / "dist" / "cockpit.exe",
              APP.parent / "dist" / "cockpit.exe"]:
        if p.is_file():
            return p
    return None


def source_skill() -> Path | None:
    for p in [Path(getattr(sys, "_MEIPASS", APP)) / "cabin" / "SKILL.md",
              APP / "skill" / "cabin" / "SKILL.md"]:
        if p.is_file():
            return p
    return None


def command_text(skill_dir: Path) -> str:
    """给 WorkBuddy 的一句话指令，含用户刚选的安装路径。"""
    return f"把 {skill_dir} 安装为技能，以后我在需要同步的对话里用 /cabin 开启。"


def copy_to_clipboard(text: str) -> bool:
    """Win32 剪贴板写入（窗口关闭后仍保留）。"""
    CF_UNICODETEXT = 13
    GMEM_MOVEABLE = 0x0002
    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32
    kernel32.GlobalAlloc.argtypes = [ctypes.c_uint, ctypes.c_size_t]
    kernel32.GlobalAlloc.restype = ctypes.c_void_p
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    kernel32.GlobalUnlock.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.argtypes = [ctypes.c_void_p]
    user32.OpenClipboard.restype = ctypes.c_int
    user32.SetClipboardData.argtypes = [ctypes.c_uint, ctypes.c_void_p]
    user32.SetClipboardData.restype = ctypes.c_void_p
    data = text.encode("utf-16-le") + b"\x00\x00"
    h = kernel32.GlobalAlloc(GMEM_MOVEABLE, len(data))
    if not h:
        return False
    p = kernel32.GlobalLock(h)
    if not p:
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree(h)
        return False
    ctypes.memmove(p, data, len(data))
    kernel32.GlobalUnlock(h)
    for _ in range(20):
        if user32.OpenClipboard(None):
            break
        time.sleep(0.05)
    else:
        kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
        kernel32.GlobalFree(h)
        return False
    try:
        user32.EmptyClipboard()
        if not user32.SetClipboardData(CF_UNICODETEXT, h):
            kernel32.GlobalFree.argtypes = [ctypes.c_void_p]
            kernel32.GlobalFree(h)
            return False
        return True
    finally:
        user32.CloseClipboard()


def install(target: Path) -> tuple[bool, str]:
    exe_src = source_exe()
    skill_src = source_skill()
    if not exe_src or not skill_src:
        return False, "安装包缺少 cockpit.exe 或 SKILL.md 模板"
    target.mkdir(parents=True, exist_ok=True)
    (target / "archives").mkdir(exist_ok=True)
    shutil.copy2(exe_src, target / "cockpit.exe")
    skill_dir = target / "cabin"
    skill_dir.mkdir(exist_ok=True)
    skill_text = skill_src.read_text(encoding="utf-8").replace("{{APP_DIR}}", str(target))
    (skill_dir / "SKILL.md").write_text(skill_text, encoding="utf-8")
    cmd = command_text(skill_dir)
    hint = (
        "项目驾驶舱已安装。\n\n"
        f"安装目录：{target}\n"
        "桌面快捷方式：项目驾驶舱.lnk\n\n"
        "把下面这句话发给 WorkBuddy：\n\n"
        f"{cmd}\n\n"
        "说明：技能默认不自动注入；在某个对话里输入 /cabin 后会先询问本对话项目名，"
        "同一工作区可建多个独立项目档，小窗下拉按项目名切换。\n"
    )
    (target / "给 WorkBuddy 的指令.txt").write_text(hint, encoding="utf-8")
    make_desktop_shortcut(target / "cockpit.exe")
    try:
        subprocess.Popen([str(target / "cockpit.exe")],
                         creationflags=0x00000008 | 0x00000200, close_fds=True)
    except OSError:
        pass
    return True, hint


def build_wizard(root, install_fn=None):
    install_fn = install_fn or install
    scale = apply_dpi(root, SYS_DPI)
    P = lambda v: dpi_px(v, scale)
    root.title(TITLE)
    root.configure(bg="#141922")
    ww, hh = P(600), P(370)
    sw, sh = ctypes.windll.user32.GetSystemMetrics(0), ctypes.windll.user32.GetSystemMetrics(1)
    root.geometry(f"{ww}x{hh}+{max(0, (sw - ww) // 2)}+{max(0, (sh - hh) // 2)}")
    root.resizable(False, False)
    f = tkfont.Font(family="Microsoft YaHei UI", size=11, weight="bold")
    fs = tkfont.Font(family="Microsoft YaHei UI", size=9)
    default_dir = Path.home() / "AppData" / "Local" / "ProjectCockpit"
    var = tk.StringVar(value=str(default_dir))
    cmd_var = tk.StringVar(value="")

    container = tk.Frame(root, bg="#141922")
    container.pack(fill="both", expand=True)
    p1, p2, p3 = (tk.Frame(container, bg="#141922") for _ in range(3))

    def show(page):
        for p in (p1, p2, p3):
            p.pack_forget()
        page.pack(fill="both", expand=True)

    # 第 1 步：选路径
    tk.Label(p1, text="项目驾驶舱 · 安装", fg="#58b6e8", bg="#141922", font=f).pack(anchor="w", padx=18, pady=(16, 4))
    tk.Label(p1, text="第 1 步 / 共 3 步：选择安装路径", fg="#94a3b8", bg="#141922", font=fs).pack(anchor="w", padx=18)
    row = tk.Frame(p1, bg="#141922")
    row.pack(fill="x", padx=18, pady=12)
    ent = tk.Entry(row, textvariable=var, bg="#1c2330", fg="#e6edf5",
                   insertbackground="#e6edf5", relief="flat", font=fs)
    ent.pack(side="left", fill="x", expand=True, ipady=6)
    tk.Button(row, text="浏览…", command=lambda: var.set(filedialog.askdirectory(initialdir=var.get()) or var.get()),
              bg="#1c2330", fg="#e6edf5", relief="flat", font=fs, padx=10).pack(side="left", padx=(6, 0))
    tk.Label(p1, text="将安装 cockpit.exe、/cabin 技能模板，并创建桌面快捷方式",
             fg="#64748b", bg="#141922", font=fs).pack(anchor="w", padx=18)
    bar1 = tk.Frame(p1, bg="#141922")
    bar1.pack(fill="x", padx=18, pady=(0, 18), side="bottom")
    tk.Button(bar1, text="取消", command=root.destroy, bg="#1c2330", fg="#94a3b8",
              relief="flat", font=fs, padx=14, pady=5).pack(side="right", padx=(6, 0))
    tk.Button(bar1, text="安装", command=lambda: start_install(), bg="#2b6f96", fg="#ffffff",
              activebackground="#3a8ab8", relief="flat", font=f, padx=22, pady=5).pack(side="right")

    # 第 2 步：安装中
    tk.Label(p2, text="第 2 步 / 共 3 步：正在安装", fg="#58b6e8", bg="#141922", font=f).pack(anchor="w", padx=18, pady=(16, 6))
    install_lbl = tk.Label(p2, text="", fg="#e6edf5", bg="#141922", font=fs, justify="left", anchor="w", wraplength=540)
    install_lbl.pack(fill="x", padx=18)

    # 第 3 步：安装完成
    tk.Label(p3, text="安装完成", fg="#7cd6a6", bg="#141922", font=f).pack(anchor="w", padx=18, pady=(14, 6))
    tk.Label(p3,
             text="操作说明：\n1. 把下面这条指令发给 WorkBuddy，安装 /cabin 技能\n"
                  "2. 需要同步时输入 /cabin，回答本对话项目名；说「本对话停止驾驶舱同步」即停",
             fg="#cbd5e1", bg="#141922", font=fs, justify="left", anchor="w").pack(anchor="w", padx=18)
    tk.Label(p3, text="发给 WorkBuddy 的指令（已含你刚选的路径）：",
             fg="#94a3b8", bg="#141922", font=fs).pack(anchor="w", padx=18, pady=(10, 4))
    box = tk.Text(p3, height=3, wrap="word", bg="#1c2330", fg="#e6edf5",
                  insertbackground="#e6edf5", relief="flat", font=fs, padx=8, pady=6)
    box.pack(fill="x", padx=18)
    bar3 = tk.Frame(p3, bg="#141922")
    bar3.pack(fill="x", padx=18, pady=(10, 16), side="bottom")
    copy_btn = tk.Button(bar3, text="一键复制", command=lambda: do_copy(),
                         bg="#2b6f96", fg="#ffffff", activebackground="#3a8ab8",
                         relief="flat", font=fs, padx=16, pady=5)
    copy_btn.pack(side="right")
    tk.Button(bar3, text="关闭", command=root.destroy, bg="#1c2330", fg="#94a3b8",
              relief="flat", font=fs, padx=14, pady=5).pack(side="right", padx=6)

    def start_install():
        target = Path(var.get().strip())
        if not str(target):
            return
        show(p2)
        install_lbl.configure(text=f"正在安装到：{target}\n请稍候…")
        root.after(120, lambda: do_install(target))

    def do_install(target):
        ok, hint = install_fn(target)
        if not ok:
            install_lbl.configure(text="安装失败：" + hint, fg="#e8b65c")
            tk.Button(p2, text="返回", command=lambda: show(p1), bg="#1c2330", fg="#e6edf5",
                      relief="flat", font=fs, padx=14, pady=5).pack(anchor="w", padx=18, pady=12)
            return
        cmd_var.set(command_text(target / "cabin"))
        box.configure(state="normal")
        box.delete("1.0", "end")
        box.insert("1.0", cmd_var.get())
        box.configure(state="disabled")
        show(p3)

    def do_copy():
        text = cmd_var.get()
        ok = copy_to_clipboard(text)
        if not ok:
            root.clipboard_clear()
            root.clipboard_append(text)
            root.update()
        copy_btn.configure(text="已复制 ✓")
        root.after(1800, lambda: copy_btn.configure(text="一键复制"))

    scale_padding(container, scale)
    show(p1)
    return {"show": show, "start_install": start_install, "do_install": do_install,
            "do_copy": do_copy, "var": var, "cmd_var": cmd_var, "box": box,
            "pages": (p1, p2, p3), "copy_btn": copy_btn, "install_lbl": install_lbl}


def main():
    root = tk.Tk()
    build_wizard(root)
    root.mainloop()


if __name__ == "__main__":
    main()
