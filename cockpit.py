#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
项目驾驶舱 · 单程序双模式（独立悬浮窗 + 按项目分档写入）
=====================================================
默认运行：右下角置顶迷你窗，按项目分档显示，可下拉切换。
--write ：写入一条结论到指定项目档（供 WorkBuddy 调用，成功退出码 0，失败 2）。

项目档位置：<应用目录>/archives/<项目名>_<哈希>.json（按项目名分档，显示对话/项目名）
"""
from __future__ import annotations

import argparse
import ctypes
import hashlib
import json
import os
import re
import sqlite3
import sys
import tempfile
import time
import tkinter as tk
import uuid
from datetime import datetime
from pathlib import Path
from tkinter import font as tkfont, ttk

from dpi import apply as apply_dpi, enable_dpi_awareness, px as dpi_px, scale_padding

SYS_DPI = enable_dpi_awareness()  # 必须在创建任何 Tk 窗口前调用

MAX_ENTRIES = 1000
TITLE = "项目驾驶舱 · 迷你版"
BG, PANEL, LINE = "#141922", "#1c2330", "#2c3748"
TEXT, MUTED, ACCENT, OK, WARN, QC = "#e6edf5", "#94a3b8", "#58b6e8", "#7cd6a6", "#e8b65c", "#d7a8f0"

user32 = ctypes.windll.user32
EnumWindowsProc = ctypes.WINFUNCTYPE(ctypes.c_bool, ctypes.c_void_p, ctypes.c_void_p)


def app_dir() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


APP = app_dir()
ARCHIVES = APP / "archives"
LEGACY_INBOX = APP / "inbox.json"
LAST_WRITE = APP / "last_write.json"


def now_str() -> str:
    return datetime.now().strftime("%Y-%m-%d %H:%M:%S")


def clip(s: str, n: int) -> str:
    """仅用于列表卡片的短预览，不参与存档。"""
    s = (s or "").replace("\n", " ").strip()
    return s if len(s) <= n else s[: n - 1] + "…"


def full_text(s: str) -> str:
    """存档与详情窗一律保留完整文本，不做任何字符截断。"""
    return (s or "").replace("\r\n", "\n").replace("\r", "\n").strip()


def short_ts(ts: str) -> str:
    return (ts or "")[5:16]


def safe_name(s: str, limit: int = 40) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", (s or "").strip())[:limit] or "default"


def is_timestamp_name(s: str) -> bool:
    return bool(re.fullmatch(r"\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2}(_[0-9a-f]{6})?", (s or "").strip()))


def archive_file(key: str, display: str | None = None) -> Path:
    """按项目名（优先）或项目键映射到唯一存档文件。"""
    base = (display or key or "default").strip() or "default"
    h = hashlib.sha1(base.encode("utf-8")).hexdigest()[:6]
    return ARCHIVES / f"{safe_name(base)}_{h}.json"


def legacy_archive_file(key: str) -> Path:
    """旧版按工作区路径末段命名的档路径，仅用于一次性历史迁移。"""
    key = (key or "default").strip() or "default"
    h = hashlib.sha1(key.encode("utf-8")).hexdigest()[:6]
    name = Path(key.replace("\\", "/")).name or "default"
    name = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", name)[:40]
    return ARCHIVES / f"{name}_{h}.json"


def session_title_for(cwd: str = "", like_ts: str = "") -> str:
    """只读查 workbuddy.db，按工作区路径或目录时间戳前缀取会话标题。"""
    db = Path.home() / ".workbuddy" / "workbuddy.db"
    if not db.is_file():
        return ""
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        try:
            row = None
            if cwd:
                row = con.execute(
                    "select custom_title,title from sessions where cwd=? "
                    "and (custom_title is not null or title is not null) "
                    "order by coalesce(last_activity_at,updated_at,created_at) desc limit 1",
                    (cwd,)).fetchone()
            if not row and like_ts:
                row = con.execute(
                    "select custom_title,title from sessions where cwd like ? "
                    "and (custom_title is not null or title is not null) "
                    "order by coalesce(last_activity_at,updated_at,created_at) desc limit 1",
                    (f"%{like_ts}%",)).fetchone()
        finally:
            con.close()
        if row:
            return (row[0] or row[1] or "").strip()
    except (sqlite3.Error, OSError):
        pass
    return ""


def display_name(path: Path, d: dict | None = None) -> str:
    """存档的显示名：项目名 → 条目项目名 → 会话标题 → 文件名。"""
    d = d if d is not None else read_archive(path)
    dn = (d.get("display_name") or "").strip()
    if dn:
        return dn
    for e in d.get("entries", []):
        pr = (e.get("project") or "").strip()
        if pr and not is_timestamp_name(pr):
            return pr
    t = session_title_for(d.get("project_key", ""))
    if t:
        return t
    m = re.match(r"(\d{4}-\d{2}-\d{2}-\d{2}-\d{2}-\d{2})_", path.stem)
    if m:
        t = session_title_for(like_ts=m.group(1))
        if t:
            return t
    return path.stem


def blank(key: str, display: str = "") -> dict:
    return {"version": 1, "project_key": key, "display_name": display,
            "updated_at": "", "entries": []}


def atomic_write(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp = tempfile.mkstemp(prefix=".arc_", suffix=".tmp", dir=str(path.parent))
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            json.dump(data, f, ensure_ascii=False, indent=2)
            f.flush()
            os.fsync(f.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            try:
                os.unlink(tmp)
            except OSError:
                pass


def read_archive(path: Path, key: str = "") -> dict:
    try:
        d = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(d, dict) and isinstance(d.get("entries"), list):
            return d
    except (ValueError, OSError):
        pass
    return blank(key)


def list_archives() -> list[tuple[Path, str, str, int]]:
    if not ARCHIVES.is_dir():
        return []
    out = []
    for p in sorted(ARCHIVES.glob("*.json"), key=lambda x: x.stat().st_mtime, reverse=True):
        d = read_archive(p)
        if d.get("migrated_to"):
            continue  # 已迁入项目档的旧档仅留作备份，不在下拉重复显示
        out.append((p, display_name(p, d), d.get("updated_at", ""), len(d.get("entries", []))))
    return out


def migrate_legacy():
    """首次运行把旧 inbox.json 迁成 default 档，不丢历史"""
    if LEGACY_INBOX.is_file() and not ARCHIVES.is_dir():
        d = read_archive(LEGACY_INBOX, "default")
        d["project_key"] = "default"
        atomic_write(archive_file("default"), d)


def find_windows() -> list:
    hits = []
    buf = ctypes.create_unicode_buffer(512)

    def cb(hwnd, _):
        if user32.IsWindowVisible(hwnd):
            user32.GetWindowTextW(hwnd, buf, 512)
            if TITLE in buf.value:
                hits.append(hwnd)
        return True

    user32.EnumWindows(EnumWindowsProc(cb), 0)
    return hits


def set_topmost(hwnd, on: bool = True):
    user32.SetWindowPos(ctypes.c_void_p(hwnd), ctypes.c_void_p(-1 if on else -2),
                        0, 0, 0, 0, 0x0003)


def full_html_path() -> Path | None:
    cfg = APP / "full_html_path.txt"
    if cfg.is_file():
        p = Path(cfg.read_text(encoding="utf-8").strip()).expanduser()
        if p.is_file():
            return p
    local = APP / "project_cockpit" / "index.html"
    if local.is_file():
        return local
    if not getattr(sys, "frozen", False):
        dev = APP.parent / "project_cockpit" / "index.html"
        if dev.is_file():
            return dev
    return None


# ---------------- 写入模式 ----------------

def resolve_project(args) -> str:
    """项目名优先取 --project-name / --project；缺省按工作区查最近会话标题。"""
    name = clip(args.project_name or args.project or "", 40).strip()
    if name:
        return name
    key = args.project_key or ""
    t = session_title_for(cwd=key) if key and key != "default" else ""
    if t:
        return clip(t, 40)
    return Path(key.replace("\\", "/")).name or "default"


def migrate_workspace_archive(key: str, project_name: str, target: Path, d: dict):
    """把同工作区的旧时间戳档历史一次性迁入新项目档（保留旧档，不重复迁）。"""
    if not key or key == "default" or not project_name or d.get("migrated_from"):
        return
    legacy = legacy_archive_file(key)
    if legacy == target or not legacy.is_file():
        return
    old = read_archive(legacy, key)
    if old.get("migrated_to") or not old.get("entries"):
        return
    d["entries"] = list(old["entries"]) + d["entries"]
    d["updated_at"] = d["updated_at"] or old.get("updated_at", "")
    old["migrated_to"] = target.name
    atomic_write(legacy, old)
    d["migrated_from"] = legacy.name


def do_write(args) -> int:
    project_name = resolve_project(args)
    p = archive_file(project_name)

    if args.clear_test:
        d = read_archive(p, args.project_key)
        before = len(d["entries"])
        d["entries"] = [e for e in d["entries"]
                        if not str(e.get("anchor", "")).startswith("demo-")
                        and not str(e.get("id", "")).startswith("demo-")]
        d["updated_at"] = now_str()
        atomic_write(p, d)
        atomic_write(LAST_WRITE, {"ok": True, "op": "clear-test", "file": p.name,
                                  "removed": before - len(d["entries"]), "ts": d["updated_at"]})
        print(f"OK cleared, remaining={len(d['entries'])} file={p.name}")
        return 0

    if not any([args.idea, args.exp, args.conclusion]):
        atomic_write(LAST_WRITE, {"ok": False, "error": "empty payload", "ts": now_str()})
        print("ERROR: --idea / --exp / --conclusion 至少填一个", file=sys.stderr)
        return 2

    d = read_archive(p, args.project_key)
    if not p.exists():
        migrate_workspace_archive(args.project_key, project_name, p, d)
    metrics = [full_text(m) for m in re.split(r"[,，;；]", args.metrics or "") if full_text(m)]
    entry = {
        "id": f"c-{int(time.time() * 1000)}-{uuid.uuid4().hex[:6]}",
        "ts": now_str(),
        "project": project_name,
        "project_key": args.project_key,
        "idea": full_text(args.idea),
        "exp": full_text(args.exp),
        "conclusion": full_text(args.conclusion),
        "status": args.status,
        "metrics": metrics,
        "anchor": full_text(args.anchor),
        "source": "workbuddy",
    }
    d["entries"].append(entry)
    if len(d["entries"]) > MAX_ENTRIES:
        d["entries"] = d["entries"][-MAX_ENTRIES:]
    d["project_key"] = args.project_key
    d["display_name"] = project_name
    d["updated_at"] = entry["ts"]
    atomic_write(p, d)
    atomic_write(LAST_WRITE, {"ok": True, "id": entry["id"], "file": p.name,
                              "project": project_name, "entries": len(d["entries"]), "ts": entry["ts"]})
    print(f"OK id={entry['id']} project={project_name} file={p.name} entries={len(d['entries'])}")
    return 0


# ---------------- 小窗模式 ----------------

class App:
    def __init__(self, root: tk.Tk, scale: float = 1.0):
        self.root = root
        self.scale = scale
        self.root.title(TITLE)
        self.root.configure(bg=BG)
        self.topmost = tk.BooleanVar(value=True)
        self.cur_path = None
        self.cur_sig = None
        self.dir_sig = None
        self.entries = []
        self.f_ui = tkfont.Font(family="Microsoft YaHei UI", size=9)
        self.f_b = tkfont.Font(family="Microsoft YaHei UI", size=10, weight="bold")
        self.f_s = tkfont.Font(family="Microsoft YaHei UI", size=8)
        self._build()
        scale_padding(self.root, scale)
        w, h = user32.GetSystemMetrics(0), user32.GetSystemMetrics(1)
        ww, hh = dpi_px(450, scale), dpi_px(410, scale)
        self.root.geometry(f"{ww}x{hh}+{max(0, w - ww - dpi_px(18, scale))}+{max(0, h - hh - dpi_px(40, scale))}")
        self.root.update_idletasks()
        set_topmost(int(self.root.winfo_id()), True)
        self.reload_projects()
        self.poll()

    def _build(self):
        head = tk.Frame(self.root, bg=BG, padx=10, pady=8)
        head.pack(fill="x")
        tk.Label(head, text="项目驾驶舱", fg=ACCENT, bg=BG, font=self.f_b).pack(side="left")
        tk.Checkbutton(head, text="置顶", variable=self.topmost, command=self._topmost_toggle,
                       fg=MUTED, bg=BG, activebackground=BG, selectcolor=PANEL,
                       highlightthickness=0, font=self.f_s).pack(side="right")
        self.lbl_sync = tk.Label(head, text="等待同步", fg=MUTED, bg=BG, font=self.f_s)
        self.lbl_sync.pack(side="right", padx=8)

        bar = tk.Frame(self.root, bg=BG, padx=10)
        bar.pack(fill="x")
        tk.Label(bar, text="项目", fg=MUTED, bg=BG, font=self.f_s).pack(side="left")
        style = ttk.Style()
        try:
            style.theme_use("clam")
        except tk.TclError:
            pass
        style.configure("C.TCombobox", fieldbackground=PANEL, background=PANEL,
                        foreground=TEXT, selectbackground=LINE, selectforeground=TEXT,
                        arrowcolor=MUTED, padding=2)
        self.combo = ttk.Combobox(bar, state="readonly", style="C.TCombobox",
                                  font=self.f_s, height=8)
        self.combo.pack(side="left", fill="x", expand=True, padx=6)
        self.combo.bind("<<ComboboxSelected>>", lambda _e: self.select_project())

        self.wrap = tk.Frame(self.root, bg=BG, padx=8)
        self.wrap.pack(fill="both", expand=True, pady=(6, 0))
        self.canvas = tk.Canvas(self.wrap, bg=BG, highlightthickness=0, bd=0)
        self.scroll = tk.Scrollbar(self.wrap, orient="vertical", command=self.canvas.yview,
                                   bg=PANEL, troughcolor=BG, bd=0, width=8)
        self.canvas.configure(yscrollcommand=self.scroll.set)
        self.scroll.pack(side="right", fill="y")
        self.canvas.pack(side="left", fill="both", expand=True)
        self.list_frame = tk.Frame(self.canvas, bg=BG)
        self.win = self.canvas.create_window((0, 0), window=self.list_frame, anchor="nw")
        self.list_frame.bind("<Configure>", lambda e: self.canvas.configure(
            scrollregion=self.canvas.bbox("all")))
        self.canvas.bind("<Configure>", lambda e: self.canvas.itemconfigure(
            self.win, width=e.width))
        self.canvas.bind_all("<MouseWheel>", lambda e: self.canvas.yview_scroll(
            -1 if e.delta > 0 else 1, "units"))

        foot = tk.Frame(self.root, bg=BG, padx=10, pady=8)
        foot.pack(fill="x")
        tk.Button(foot, text="打开全图", command=self.open_full, bg=PANEL, fg=TEXT,
                  activebackground=LINE, activeforeground=TEXT, relief="flat",
                  font=self.f_s, padx=10, pady=4).pack(side="left")
        tk.Button(foot, text="刷新", command=self.refresh, bg=PANEL, fg=TEXT,
                  activebackground=LINE, activeforeground=TEXT, relief="flat",
                  font=self.f_s, padx=10, pady=4).pack(side="left", padx=6)
        tk.Button(foot, text="关闭", command=self.root.destroy, bg=PANEL, fg=MUTED,
                  activebackground=LINE, activeforeground=TEXT, relief="flat",
                  font=self.f_s, padx=10, pady=4).pack(side="right")

    def _topmost_toggle(self):
        set_topmost(int(self.root.winfo_id()), self.topmost.get())

    def dir_signature(self):
        try:
            return tuple(sorted((p.name, p.stat().st_mtime_ns) for p in ARCHIVES.glob("*.json")))
        except OSError:
            return ()

    def file_signature(self, p: Path):
        try:
            st = p.stat()
            return (st.st_mtime_ns, st.st_size)
        except OSError:
            return (0, 0)

    def reload_projects(self):
        items = list_archives()
        names = [x[1] for x in items]
        self.combo["values"] = names
        if names:
            cur = display_name(self.cur_path) if self.cur_path and self.cur_path.is_file() else ""
            if cur in names:
                self.combo.set(cur)
            else:
                self.combo.current(0)
            self.select_project()
        else:
            self.cur_path = None
            self.cur_sig = None
            self.refresh()
        self.dir_sig = self.dir_signature()

    def select_project(self):
        name = self.combo.get()
        items = list_archives()
        hit = next((p for p, n, _, _ in items if n == name), None)
        if hit:
            self.cur_path = hit
            self.cur_sig = self.file_signature(hit)
            self.refresh()

    def poll(self):
        ds = self.dir_signature()
        if ds != self.dir_sig:
            self.dir_sig = ds
            self.reload_projects()
        elif self.cur_path:
            s = self.file_signature(self.cur_path)
            if s != self.cur_sig:
                self.cur_sig = s
                self.refresh()
        self.root.after(500, self.poll)

    def refresh(self):
        d = read_archive(self.cur_path, "") if self.cur_path else blank("")
        self.entries = list(reversed(d.get("entries", [])))
        self.cur_sig = self.file_signature(self.cur_path) if self.cur_path else None
        self.lbl_sync.configure(text="同步 " + (d.get("updated_at") or "尚无记录")[-8:])
        for w in self.list_frame.winfo_children():
            w.destroy()
        if not self.entries:
            tk.Label(self.list_frame,
                     text="暂无条目。\n在需要记录的对话里输入 /cabin 启用同步，\n回答项目名后，每轮结论自动写入该项目档。",
                     fg=MUTED, bg=BG, font=self.f_ui, justify="left").pack(anchor="w", pady=16, padx=4)
            return
        for e in self.entries[:40]:
            self._row(e)

    def _row(self, e: dict):
        card = tk.Frame(self.list_frame, bg=PANEL, padx=8, pady=6)
        card.pack(fill="x", pady=(0, 6))
        st = e.get("status", "未验证")
        col = OK if st == "已测试" else (QC if st == "纠偏" else WARN)
        top = tk.Frame(card, bg=PANEL)
        top.pack(fill="x")
        tk.Label(top, text=short_ts(e.get("ts", "")), fg=MUTED, bg=PANEL, font=self.f_s).pack(side="left")
        tk.Label(top, text=" " + st, fg=col, bg=PANEL, font=self.f_s).pack(side="left")
        if e.get("project"):
            tk.Label(top, text=clip(e["project"], 16), fg=MUTED, bg=PANEL,
                     font=self.f_s).pack(side="right")
        tk.Label(card, text=clip(e.get("exp") or e.get("idea") or "（无题）", 44),
                 fg=TEXT, bg=PANEL, font=self.f_b, anchor="w", justify="left").pack(fill="x", pady=(3, 1))
        conc = clip(e.get("conclusion") or e.get("idea") or "", 60)
        if conc:
            tk.Label(card, text=conc, fg=MUTED, bg=PANEL, font=self.f_ui,
                     anchor="w", justify="left").pack(fill="x")
        for w in [card] + list(card.winfo_children()):
            w.bind("<Button-1>", lambda _ev, item=e: self.detail(item))

    def detail(self, e: dict):
        """点击条目弹出完整概要：存档全字段原文，可滚动、可选中复制，绝不截断。"""
        win = tk.Toplevel(self.root)
        win.title("条目详情 · 完整概要")
        win.configure(bg=BG)
        win.geometry(f"{dpi_px(620, self.scale)}x{dpi_px(640, self.scale)}")
        win.minsize(dpi_px(420, self.scale), dpi_px(320, self.scale))
        set_topmost(int(win.winfo_id()), True)
        box = tk.Frame(win, bg=PANEL, padx=12, pady=10)
        box.pack(fill="both", expand=True, padx=10, pady=10)

        body = tk.Frame(box, bg=PANEL)
        body.pack(fill="both", expand=True)
        sb = tk.Scrollbar(body, orient="vertical", bg=LINE, troughcolor=PANEL,
                          activebackground=ACCENT, width=dpi_px(12, self.scale))
        sb.pack(side="right", fill="y")
        txt = tk.Text(body, wrap="word", bg=PANEL, fg=TEXT, font=self.f_ui,
                      relief="flat", highlightthickness=0, padx=6, pady=4,
                      yscrollcommand=sb.set, cursor="arrow", spacing1=0, spacing3=0)
        txt.pack(side="left", fill="both", expand=True)
        sb.configure(command=txt.yview)
        txt.tag_configure("head", foreground=ACCENT, font=self.f_s)
        txt.tag_configure("main", foreground=TEXT, font=self.f_ui)
        txt.tag_configure("sub", foreground=MUTED, font=self.f_ui)
        txt.tag_configure("gap", font=self.f_s)
        for k, v in [("时间", e.get("ts", "")), ("项目", e.get("project", "")),
                     ("状态", e.get("status", "")), ("想法", e.get("idea", "")),
                     ("实验/动作", e.get("exp", "")), ("结论", e.get("conclusion", "")),
                     ("指标", " · ".join(e.get("metrics") or [])), ("原文锚点", e.get("anchor", ""))]:
            txt.insert("end", k + " ·\n", "head")
            txt.insert("end", (v or "（无）") + "\n", "main" if k in ("想法", "实验/动作", "结论") else "sub")
            txt.insert("end", "\n", "gap")
        txt.configure(state="disabled")

        def _wheel(ev):
            txt.yview_scroll(int(-1 * (ev.delta / 120)), "units")
            return "break"

        txt.bind("<MouseWheel>", _wheel)
        box.bind("<MouseWheel>", _wheel)
        win.bind("<MouseWheel>", _wheel)

        bar = tk.Frame(box, bg=PANEL)
        bar.pack(fill="x", pady=(8, 0))
        all_text = "\n".join([
            f"时间：{e.get('ts', '')}", f"项目：{e.get('project', '')}", f"状态：{e.get('status', '')}",
            f"想法：{e.get('idea', '')}", f"实验/动作：{e.get('exp', '')}",
            f"结论：{e.get('conclusion', '')}", f"指标：{' · '.join(e.get('metrics') or [])}",
            f"原文锚点：{e.get('anchor', '')}",
        ])
        def _copy(text):
            win.clipboard_clear()
            win.clipboard_append(text)
        tk.Button(bar, text="复制全文", command=lambda: _copy(all_text), bg=LINE, fg=TEXT,
                  relief="flat", font=self.f_s, padx=8, pady=3).pack(side="left")
        tk.Button(bar, text="打开全图", command=self.open_full, bg=LINE, fg=TEXT,
                  relief="flat", font=self.f_s, padx=8, pady=3).pack(side="left", padx=6)
        if e.get("anchor"):
            tk.Button(bar, text="复制锚点", command=lambda: _copy(e["anchor"]),
                      bg=LINE, fg=TEXT, relief="flat", font=self.f_s, padx=8, pady=3).pack(side="left", padx=6)
        tk.Button(bar, text="关闭", command=win.destroy, bg=LINE, fg=MUTED,
                  relief="flat", font=self.f_s, padx=8, pady=3).pack(side="right")
        scale_padding(win, self.scale)

    def open_full(self):
        p = full_html_path()
        if p:
            os.startfile(str(p))
        else:
            self.lbl_sync.configure(text="未配置全图路径")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--close", action="store_true")
    ap.add_argument("--write", action="store_true", help="写入模式（供 WorkBuddy 调用）")
    ap.add_argument("--project-key", default="default", help="工作区路径（用于溯源与旧档迁移）")
    ap.add_argument("--project-name", default="", help="项目/存档显示名（/cabin 首次启用时向用户询问）")
    ap.add_argument("--project", default="", help="项目显示名（--project-name 的别名）")
    ap.add_argument("--idea", default="")
    ap.add_argument("--exp", default="")
    ap.add_argument("--conclusion", default="")
    ap.add_argument("--status", default="未验证", choices=["已测试", "未验证", "讨论", "纠偏"])
    ap.add_argument("--metrics", default="")
    ap.add_argument("--anchor", default="")
    ap.add_argument("--clear-test", action="store_true")
    ap.add_argument("--list-projects", action="store_true")
    args = ap.parse_args()

    # --console 打包时：小窗模式隐藏控制台，写入模式保留控制台（保证任何 shell 下同步等待与退出码可靠）
    if not (args.write or args.clear_test or args.list_projects or args.close):
        try:
            chwnd = ctypes.windll.kernel32.GetConsoleWindow()
            if chwnd:
                user32.ShowWindow(chwnd, 0)  # SW_HIDE
        except OSError:
            pass

    if args.write or args.clear_test or args.list_projects:
        if args.list_projects:
            for p, name, ts, cnt in list_archives():
                print(f"{name}\t{ts}\t{cnt} 条")
            return 0
        return do_write(args)

    if args.close:
        hits = find_windows()
        for hwnd in hits:
            user32.PostMessageW(ctypes.c_void_p(hwnd), 0x0010, 0, 0)
        print(f"已发送关闭信号：{len(hits)} 个窗口")
        return

    migrate_legacy()
    if find_windows():
        print("小窗已在运行")
        return
    root = tk.Tk()
    App(root, apply_dpi(root, SYS_DPI))
    root.mainloop()


if __name__ == "__main__":
    raise SystemExit(main())
