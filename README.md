# 项目驾驶舱 · Cockpit for WorkBuddy

[中文](#中文) | [English](#english)

一个独立于 WorkBuddy 运行的 Windows 桌面悬浮窗：把对话里的想法、实验、结论与纠偏按「项目名」分档存档，随时置顶查看。配合 WorkBuddy 的 `/cabin` 按需技能，由 WorkBuddy 在每轮实质结论完成后自动写入。

> WorkBuddy5.13.2体验版没有像DeepSeekHarness一样的插件生态，所以这个悬浮窗是独立 exe，数据落在本地 JSON，悬浮窗内容在对话中的实时更新则依靠一个关联的Skill /cabin 实现，打开“项目驾驶舱”应用后在对话中输入/cabin即可使用。

## 中文

### 功能
- **右下角置顶迷你窗**：每 0.5 秒检测存档变化并自动刷新，支持高 DPI（200% 屏清晰渲染）。
- **按项目名分档**：同一工作区可以有多个项目/对话档，小窗顶部下拉切换；首次写入新档时自动一次性迁入同工作区旧档。
- **点击条目展开完整概要**：列表卡片只显示短预览，点击后弹出「条目详情 · 完整概要」，全部字段原文可滚动、可选中复制、可一键复制全文；写入层不做字符截断。
- **工作区总索引**：`build_index.py` 只读扫描工作区目录与日志，生成总索引表。
- **字段**：时间、项目、状态（已测试 / 未验证 / 讨论 / 纠偏）、想法、实验/动作、结论、指标、原文锚点；每档上限 1000 条。

### 安装（对方只需两个动作）
1. 从 [Releases](../../releases) 下载 `setup.exe`，双击后三步：选安装路径 → 安装 → 完成页。
2. 在完成页点「一键复制」，把带安装路径的指令发给 WorkBuddy，让它把 `skill/cabin/SKILL.md` 安装为技能。

桌面会生成「项目驾驶舱」快捷方式，指向安装目录下的 `cockpit.exe`。

### `/cabin` 用法
- 在需要同步的对话里输入 `/cabin` 启用；默认不自动注入，不每轮弹窗。
- 首次启用时 WorkBuddy 会询问项目名（可用对话标题），之后本对话固定使用该名字。
- 每轮产生实质想法、实验结论、纠偏或下一步时，WorkBuddy 执行写入命令；说「本对话停止驾驶舱同步」即停。

写入命令格式（安装器完成页会生成含真实路径的版本）：

```
"<安装目录>\cockpit.exe" --write --project-key "<工作区路径>" --project-name "<项目名>" --idea "完整想法" --exp "实验或动作" --conclusion "完整结论" --status 已测试
```

可选参数：`--metrics "指标1,指标2"`、`--anchor "原文锚点"`；`--list-projects` 列出项目档，`--clear-test` 清除测试条目。概要请写完整，不要自行压缩或加省略号。

### 数据与隐私
- 存档位置：`%LOCALAPPDATA%\ProjectCockpit\archives\<项目名>_<哈希>.json`（或安装目录下的 `archives/`）。
- 所有数据均为本地 JSON 原子写入；程序不联网、不上传任何对话内容。

### 从源码构建（Windows 64 位）
需要 Python 3.13+ 与 PyInstaller：

```bash
pip install pyinstaller
pyinstaller cockpit.spec --noconfirm
pyinstaller setup.spec --noconfirm   # 会把 dist/cockpit.exe 与 skill/cabin/SKILL.md 内嵌进 setup.exe
```

`.spec` 使用 `SPECPATH` 相对路径，可在仓库根目录直接执行。

### 已知限制
- Windows 64 位未签名，首次运行 `setup.exe` 可能被 SmartScreen 拦截，需点「更多信息 → 仍要运行」。
- 仅支持 Windows（依赖 Win32 API 置顶、ShellLink、剪贴板与 DPI 感知）。

---

## English

An always-on-top Windows desktop widget independent of WorkBuddy. It archives ideas, experiments, conclusions and corrections by **project name**, and works with the optional `/cabin` WorkBuddy skill so WorkBuddy can write a record after each substantive turn.

> This is not a WorkBuddy plugin and does not rely on plugin buttons or hooks: the widget is a standalone `.exe` and stores everything in local JSON.

### Features
- **Top-right compact window**: polls archives every 0.5s, DPI-aware for crisp text on 200% displays.
- **Per-project archives**: multiple projects can share one workspace, switched from the top dropdown; legacy workspace archives are migrated once on the first write to a named project.
- **Full summary on click**: list cards show a short preview; clicking opens "条目详情 · 完整概要" with every field in full, scrollable, selectable, plus a "Copy all" button. The write path never truncates fields.
- **Workspace index**: `build_index.py` read-only scans workspace folders and logs to produce a master index.
- **Fields**: timestamp, project, status (`已测试` / `未验证` / `讨论` / `纠偏`), idea, experiment/action, conclusion, metrics, source anchor; 1000 entries per archive.

### Install (two actions for the recipient)
1. Download `setup.exe` from [Releases](../../releases), double-click and follow three steps: choose install path → install → completion page.
2. On the completion page click "Copy", then send the generated instruction (which includes the chosen path) to WorkBuddy to install `skill/cabin/SKILL.md` as a skill.

A desktop shortcut "项目驾驶舱" is created pointing to `<install dir>\cockpit.exe`.

### `/cabin` usage
- Type `/cabin` in a conversation to enable sync; it is opt-in and never pops up every turn.
- On first use WorkBuddy asks for a project name (the conversation title is fine), then sticks to it for that conversation.
- After each substantive turn WorkBuddy runs the write command; saying "本对话停止驾驶舱同步" stops sync for that conversation.

```
"<install dir>\cockpit.exe" --write --project-key "<workspace path>" --project-name "<project name>" --idea "full idea" --exp "experiment or action" --conclusion "full conclusion" --status 已测试
```

Optional: `--metrics "m1,m2"`, `--anchor "source anchor"`; `--list-projects` lists archives, `--clear-test` removes test entries. Write complete summaries — do not abbreviate or add ellipses.

### Storage & privacy
- Archives live at `%LOCALAPPDATA%\ProjectCockpit\archives\<project>_<hash>.json` (or `archives/` beside the executable).
- Local atomic JSON writes only; the program never connects to the network or uploads conversation content.

### Build from source (Windows 64-bit)
Requires Python 3.13+ and PyInstaller:

```bash
pip install pyinstaller
pyinstaller cockpit.spec --noconfirm
pyinstaller setup.spec --noconfirm   # embeds dist/cockpit.exe and skill/cabin/SKILL.md
```

The `.spec` files use `SPECPATH`-relative paths and can be run from the repository root.

### Known limitations
- Unsigned 64-bit Windows binary: SmartScreen may ask for "More info → Run anyway" on first launch.
- Windows only (uses Win32 APIs for topmost window, ShellLink, clipboard and DPI awareness).

## License

MIT — see [LICENSE](LICENSE).
