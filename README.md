<div align="center">

# Orbi — Desktop AI Secretary & Anti-Gravity Companion

### Stop Alt-Tabbing to Check Your AI Agent — Let Orbi Watch Tasks, Run Daily Briefings & Keep You in Flow.

A pure-Python, zero-Electron **desktop AI secretary & floating co-pilot** for **Google Antigravity** — track scheduled AI web tasks and delegate to-dos in 1 click from a dedicated taskbar board, glance at live agent progress with **30 minimalist hollow-line OLED expressions**, wear **12 procedural 3D hats**, and enjoy 60 FPS live day/night weather VFX.

[![License: MIT](https://img.shields.io/badge/License-MIT-34D399.svg)](./LICENSE)
[![Release](https://img.shields.io/badge/Version-v1.4.1-FBBF24.svg)](https://github.com/alwaysLHF/orbi-antigravity-plugin/releases)
[![Platform](https://img.shields.io/badge/Platform-Windows%20%7C%20macOS%20%7C%20Linux-38BDF8.svg)](#platform-support)
[![Runtime](https://img.shields.io/badge/Pure%20PySide6-Zero%20Electron-A78BFA.svg)](#architecture--privacy)
[![Privacy](https://img.shields.io/badge/Privacy-100%25%20Local%20Hooks-2DD4BF.svg)](#architecture--privacy)

<br />

![Orbi 15-Second Demo](./assets/orbi-demo.gif)

<br />

```bash
agy plugin install https://github.com/alwaysLHF/orbi-antigravity-plugin
```

[Features](#why-orbi) · [3D Hats & Weather](#12-procedural-3d-hats--7-live-daynight-weather-vfx) · [Install](#quick-install--first-run) · [Architecture & Privacy](#architecture--privacy) · [中文简介](#中文简介-chinese-overview)

</div>

---

## Why Orbi?

When an AI coding agent runs a 2-minute refactor or test suite, you switch to docs, Slack, or a browser — and then end up **Alt-Tabbing back every 15 seconds** just to check if it finished or hit an error.

| Pain Point | Without Orbi | With Orbi |
| :--- | :--- | :--- |
| **Long AI Agent Runs** | Compulsive Alt-Tabbing breaks flow | Peripheral-vision **cyan arc** (coding), **amber pulse** (error), and **starry eyes** (done) |
| **Recurring Web Tasks & To-Dos** | Scattered browser tabs & forgotten follow-ups | Standalone **Taskbar Secretary Board** with daily/weekly schedules, 1-click AI dispatch (`Run / Retry / Ask AI`), direct **File Preview** Markdown reports & custom **Daily Briefings** |
| **Desktop Widget Bloat** | 250–400 MB Electron / Chromium apps | Pure **PySide6 `QPainter`** vector engine — zero Electron, zero browser runtime |
| **Avatar Customization** | Flat 2D PNG stickers pasted on top | **12 procedural 3D spherical-wrapped hats & masks** synced 1:1 with cursor gaze |
| **Break & Health Timers** | Intrusive full-screen popups mid-compile | Waits politely while your AI is active, then glides to center for a **30s OLED countdown** |
| **Code & Prompt Privacy** | Cloud telemetry or opaque background daemons | **100% local `hooks.json`** writes normalized state tags only — zero code ever leaves your disk |

---

## 12 Procedural 3D Hats & 7 Live Day/Night Weather VFX

Every hat, mask, shadow, raindrop, snowflake, forked lightning bolt, and crescent moon is **100% procedurally drawn in Python with Qt `QPainter`** — zero PNG sprite sheets, razor-sharp at any DPI.

<div align="center">

![Orbi 12 Procedural 3D Hats & 7 Live Weather VFX](./assets/orbi-showcase.png)

</div>

- **Desktop AI Secretary Board (`app/secretary.py`, `app/secretary_ui.py`)**: A dedicated, taskbar-visible mission control window for **Scheduled AI Web Tasks** (daily, weekly e.g. `Every Fri 11:00`, interval, and auto-deduplicated Antigravity native `sidecars` Automations with humanized cron labels) and **Work To-Dos**. Dispatch any task or to-do to local Antigravity in 1 click via `agy`, monitor 5 live states (`Pending / Running / Done / Needs Attention / Failed`), hand full Markdown reports straight into Antigravity's **[File Preview](https://github.com/alwaysLHF/file-preview)** panel with zero cramped popups, and configure custom **Morning & Evening Briefing** times (`09:30, 18:00` or any `HH:MM` slots).
- **True 3D Spherical Projection (`app/hats.py`)**: Computes 3D head pose (`yaw`, `pitch`) every frame and renders in 3 depth layers (`draw_hat_back` → sphere-clipped ambient occlusion `draw_hat_shadow` → `draw_hat_front`). Includes **Wukong Golden Headband**, **Lady Liberty Crown + Glowing Torch**, **Dr. Doom Hood + Cut-out Iron Mask**, **Mr. Popo Turban + Gold Hoops**, **Officer Bunny (with carrot & badge)**, **Shaun Sheep Plush**, **Ushanka (Red Star)**, **Christmas Antlers + Rudolph Red Nose**, **Ace Cowboy**, **Knit Pom Beanie**, **Plush Bug**, and **Sprout Chick**.
- **Live Day/Night Weather VFX (`app/weather.py`)**: Syncs real-time local weather via free Open-Meteo (no API key) or lets you pick/type any city via the built-in searchable dropdown. Features 60 FPS animations for **Sunny** (*auto-switches to a glowing crescent moon & twinkling stars at night*), **Cloudy**, **Rain** (with crown splashes), **Thunderstorm** (with forked lightning), **Snow** (6-point crystals), **Wind**, and **Fog**, plus a 1-click ON/OFF toggle.
- **30 Minimalist Hollow-Line OLED Expressions (`app/expressions.py`)**: Crisp vector hollow-capsule (`0 0`) OLED eye aesthetic with 30 animated moods — from Calm, Happy, Wink, Laugh, Starry, and Love to Shy, Kiss, Smug, Mischief, Cool, Party, Curious, Thinking, Idea, Focused, Skeptical, Music, Surprised, Panic, Dizzy, Awkward, Confused, Deadpan, Annoyed, Angry, Sad, Crying, Sleepy, and Fired Up. Browse, preview, lock, or randomize all 30 right inside the Control Center's **Expressions** tab.
- **Anti-Gravity Physics & Personality**: Switch live between **`0G` Zero-G Float**, **`-G` Ceiling Anti-Gravity**, and **`+G` Normal Gravity**. Fling Orbi across your screen to watch it bounce and pout, or pet it 3× fast to make it blush. Comes with 4 brushed-metal/ceramic hardware finishes (`Titanium / Obsidian / Glacier / Pearl`), 3 personalities (`Warm / Witty / Bubbly`), and automatic OS language detection (`English / 中文`).

---

## Quick Install & First Run

### Option 1: Antigravity CLI (Recommended)

```bash
agy plugin install https://github.com/alwaysLHF/orbi-antigravity-plugin
```

Then ask Antigravity **"Launch Orbi"** (or *"召唤 Orbi 到桌面"*).

### Option 2: Manual / Standalone Local Run

1. Clone this repository into `~/.gemini/config/plugins/orbit-companion/`:
   ```bash
   git clone https://github.com/alwaysLHF/orbi-antigravity-plugin.git ~/.gemini/config/plugins/orbit-companion
   ```
2. Launch once — the bundled cross-platform `app/launcher.py` automatically creates an isolated `app/.venv` and installs `PySide6-Essentials`:
   - **Windows**: Double-click `app/start_pet.vbs`, or run `python app/launcher.py`.
   - **macOS / Linux**: Run `bash app/start_pet.sh`.

### Works Great Together

Pair **Orbi** with **[File Preview for Antigravity](https://github.com/alwaysLHF/file-preview)** to view Orbi's Markdown weekly reports, daily briefings, and local Excel/Word/PPT/PDF files full-width right inside Antigravity (clicking **📄 Report** in Orbi hands the report straight to File Preview automatically):

```bash
agy plugin install https://github.com/alwaysLHF/file-preview
```

---

## Controls

| Action | Behavior |
| :--- | :--- |
| **Left-click** | Pet Orbi (tap 3× fast to blush; tap during a break reminder to start the 30s OLED check-in) |
| **Left-drag & fling** | Toss Orbi across your monitor with zero-G wall bounce physics |
| **Double-click** | Cycle gravity modes: `0G` Zero-G → `-G` Ceiling → `+G` Normal Gravity |
| **Right-click** | Open the steady frosted-glass status & quick bar (live mood, energy, break countdowns, secretary badge + `0G` / `-G` / `+G` / `📋 Secretary Board` / `⚙ Control Center` / `↗ Launch`) |
| **System tray icon** | Left-click to open the standalone **Secretary Board** on the taskbar; right-click for full quick menu & Quit |
| **Click speech bubble** | Open full Markdown briefing/task reports or source articles when `↗` is shown, or dismiss plain bubbles early |

---

## Architecture & Privacy

Orbi is built to be auditable, tiny, and respectful of developer privacy:

- **Zero Telemetry & 100% Local AI Sync**: Bundled Antigravity `hooks.json` runs a local Python stdlib script (`hooks/agy_hook.py`) that only writes normalized status tags (`thinking`, `coding`, `done`, `error`) to `app/data/agy_status.json`. **Prompts, source code, and conversation history are never read, stored, or uploaded.**
- **Opt-In Live News**: Fresh installs default to offline-only topics (`online_news_enabled: false`). Enabling **Live News** fetches public RSS/Atom feeds directly from your machine and caches headlines in `app/data/topic_cache.json`.
- **Toggleable Weather Sync**: When Weather VFX is enabled in `Auto` mode, Orbi queries [Open-Meteo](https://open-meteo.com/) (and IP geolocation only if no city is configured) every 25 minutes, caching locally in `app/data/weather_cache.json`. Disable anytime in one click.

### Platform Support

| Capability | Windows 10/11 | macOS / Linux |
| :--- | :---: | :---: |
| Transparent frameless anti-gravity UI & Control Center | Full | Full |
| Cross-platform Antigravity `hooks.json` live sync | Full | Full |
| Single-instance lock | Win32 Named Mutex | POSIX `flock` |
| Always-on-top over other topmost windows | Native 64-bit Win32 Guard | Qt `WindowStaysOnTopHint` |
| OS boot auto-start toggle | Automatic Startup `.lnk` | Chat auto-launch supported |

---

## License & Third-Party Notices

- Original plugin source code and procedural vector artwork are licensed under the **MIT License** (see [LICENSE](./LICENSE)).
- GUI rendering dynamically imports **PySide6-Essentials** (Qt for Python), distributed separately under **LGPLv3**.

---

<details>
<summary><h2>中文简介 (Chinese Overview)</h2></summary>

**Orbi** 是一款基于纯 Python (`PySide6`) 打造的反重力桌面 AI 伴侣插件，专为 **Google Antigravity** 设计（无需 Electron，轻巧低占内存，默认 100% 本地运行）：

- **桌面 AI 秘书看板（独立任务栏窗口）**：一屏统管**每日 / 每周定时 AI 网页巡检任务**（自动识别并去重合并 Antigravity 原生定时自动化，自动美化 Cron 时间展示）与**工作待办**，支持一键「执行 / 重试 / 暂停 / 交 AI 办」直接派发给本机 Antigravity 执行、实时红黄蓝绿状态灯、**直连 Antigravity「[文件预览](https://github.com/alwaysLHF/file-preview)」全屏看 Markdown 表格报告**（不再弹窄窗口），以及**可自定义时间的每日早报 / 晚报汇总**；点击系统托盘图标或右键操作栏 `📋` 即可直达。
- **切屏不焦虑，余光知进度**：AI 写代码或执行长任务时，你可以放心切去浏览器或聊天窗口。瞄一眼 Orbi 即可掌握状态——蓝色旋转光弧表示正在思考/改代码，琥珀色提示报错，**星星眼 + 扩散光波**代表任务已完工。
- **极简空心线条 OLED 与 30 种动态情绪表情**：采用清爽锐利的空心胶囊眼（`0 0`）与纯线条几何微动画，内置 30 种情绪（平静、开心、大笑、心动、害羞、飞吻、得意、坏笑、墨镜、狂欢、好奇、思考、灵感、专注、怀疑、听歌、惊讶、慌张、眩晕、尴尬、困惑、无语、傲娇、生气、委屈、大哭、犯困、燃起来等），支持在控制中心「情绪表情」页一键试看、锁定与随机切换。
- **12 套纯数学 3D 立体头饰与面具**：非平面贴图，基于 3D 球面投影与视线 1:1 同步旋转（含黑神话紧箍咒、自由女神与发光火炬、毁灭博士铁面兜帽、波波先生头巾、警官兔、小黑羊、雷锋帽、圣诞麋鹿角 + 红鼻子、艾斯牛仔帽、小强套、毛线帽、蒜鸟帽）。
- **实时昼夜天气动效（7 套 60 FPS）**：支持自动定位或下拉搜索/输入全国热门与全球城市；晴天夜晚自动切换为发光弯月与闪烁星辰，另有下雪、雷雨闪电、降雨水花、多云、大风、雾天，并支持一键开关。
- **有温度的健康守护与自定义话题**：支持喝水/站立独立定时提醒（AI 忙碌时自动延后，不打断心流），点击后开启 30 秒屏幕倒计时；支持自定义关注话题与可选 RSS 联网资讯。
- **一键安装**：
  ```bash
  agy plugin install https://github.com/alwaysLHF/orbi-antigravity-plugin
  ```

</details>
