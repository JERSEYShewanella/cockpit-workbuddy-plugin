#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""只读生成 WorkBuddy 工作区总索引：时间戳目录 → 对话名称 / 产出 / 日志份数。"""
from __future__ import annotations

import argparse
import sqlite3
from collections import defaultdict
from datetime import datetime
from pathlib import Path

DEFAULT_ROOT = Path.home() / "WorkBuddy"


def load_titles() -> dict[str, list[str]]:
    """按 cwd（小写归一化）收集去重后的会话标题，按最近活动排序。"""
    db = Path.home() / ".workbuddy" / "workbuddy.db"
    out: dict[str, list[str]] = defaultdict(list)
    if not db.is_file():
        return out
    try:
        con = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True)
        rows = con.execute(
            "select cwd,custom_title,title,coalesce(last_activity_at,updated_at,created_at) "
            "from sessions order by 4 desc").fetchall()
        con.close()
    except (sqlite3.Error, OSError):
        return out
    for cwd, custom, title, _ in rows:
        if not cwd:
            continue
        t = (custom or title or "").strip()
        if t and t not in out[cwd.replace("\\", "/").lower()]:
            out[cwd.replace("\\", "/").lower()].append(t)
    return out


def cell(s: str, n: int = 46) -> str:
    s = (s or "").replace("|", "\\|").replace("\n", " ")
    return (s if len(s) <= n else s[: n - 1] + "…") or "—"


def build(root: Path, out: Path) -> dict:
    titles = load_titles()
    dirs = sorted([p for p in root.iterdir() if p.is_dir()])
    rich, bare = [], []
    total_files = total_logs = empty = 0
    for d in dirs:
        key = str(d).replace("\\", "/").lower()
        names = titles.get(key, [])
        logs = sorted(d.rglob(".workbuddy/memory/*.md"))
        total_logs += len(logs)
        files = [p for p in d.rglob("*") if p.is_file()]
        total_files += len(files)
        visible = sorted([p.name for p in d.iterdir() if not p.name.startswith(".")])
        if not files:
            empty += 1
            bare.append((d, names, "完全空目录（对应无文件产出的会话）"))
        elif not visible:
            bare.append((d, names, "仅含工作日志，无可见文件产出"))
        else:
            rich.append((d, names, visible, len(files), len(logs), logs[-1].stem if logs else ""))
    lines = [
        "# WorkBuddy 工作区索引",
        "",
        f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ｜ "
        f"目录 {len(dirs)} 个（有产出 {len(rich)}、空/仅日志 {len(bare)}、完全空 {empty}）｜ "
        f"文件 {total_files} 个 ｜ 工作日志 {total_logs} 份",
        "",
        "> 目录名是客户端新建会话时按启动时间自动生成的，**不建议重命名**："
        "会话数据库 `~/.workbuddy/workbuddy.db` 的 `cwd` 存完整路径，改名会让历史对话与工作区失联。",
        "> 「对话名称」只读自 `sessions` 表的 `custom_title` / `title`；"
        "工作日志在各工作区 `.workbuddy/memory/YYYY-MM-DD.md`。",
        "",
        "## 一、有文件产出的工作区",
        "",
        "| 目录 | 对话名称 | 顶层产出（前 4 项） | 文件数 | 日志份数 / 最新 |",
        "|---|---|---|---:|---|",
    ]
    for d, names, visible, nfiles, nlogs, last in sorted(rich, key=lambda x: x[0].name):
        lines.append(f"| `{d.name}` | {cell(' / '.join(names), 56)} | "
                     f"{cell('、'.join(visible[:4]), 48)} | {nfiles} | "
                     f"{nlogs} / {last or '—'} |")
    lines += ["", "## 二、空目录与仅日志目录", "",
              "| 目录 | 对话名称 | 说明 |", "|---|---|---|"]
    for d, names, note in sorted(bare, key=lambda x: x[0].name):
        lines.append(f"| `{d.name}` | {cell(' / '.join(names), 56)} | {note} |")
    lines += ["", "## 三、维护", "",
              "刷新命令：在本脚本所在目录执行 `python build_index.py`",
              ""]
    out.write_text("\n".join(lines), encoding="utf-8")
    return {"dirs": len(dirs), "rich": len(rich), "bare": len(bare),
            "empty": empty, "files": total_files, "logs": total_logs, "out": str(out)}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(DEFAULT_ROOT))
    ap.add_argument("--out", default="")
    args = ap.parse_args()
    root = Path(args.root)
    out = Path(args.out) if args.out else root / "工作区索引.md"
    print(build(root, out))


if __name__ == "__main__":
    main()
