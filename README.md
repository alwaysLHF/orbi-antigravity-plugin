# Orbi — Anti-Gravity Desktop Companion

> **Your living anti-gravity AI co-pilot on the desktop** — glance at live Antigravity progress, enjoy playful zero-G physics, get gentle hydration & stretch reminders, and hear thoughts on topics you love.
>
> **把 Antigravity 变成桌面上会呼吸的反重力伙伴**：余光一眼看懂 AI 思考与完工、温和提醒喝水站立、支持自定义主题与 3 种性格陪你聊天。

---

## Why You'll Love Orbi / 为什么你会爱上 Orbi

- **Glanceable AI Progress / 切屏不焦虑，余光知进度**
  Switch to your browser or chat while Antigravity runs long tasks. One glance at Orbi tells you everything: a rotating cyan light arc means thinking or editing code, an amber pulse alerts you to tool errors, and **starry eyes with a glowing ripple** celebrate task completion.
- **Minimalist Hardware Craft & 15 3D Hats / 极简硬件美学与 15 套 3D 立体头饰**
  Pure vector-rendered brushed metal & ceramic finishes (`Titanium / Obsidian / Glacier / Pearl`) with a pitch-black 2.5D curved OLED face that turns naturally toward your cursor. Dress Orbi in **15 procedural 3D spherical-wrapped hats & masks** (Wizard, Fortune Caishen, Watermelon, Lion Dance, Bunny Ears, Afro, Pineapple, Sprout Chick, Royal Crown, Artist Beret, Plush Bug, Ace Cowboy, Knit Pom Beanie, Dr. Doom Hood + Cut-out Iron Mask, and Christmas Antler Hat + Rudolph Red Nose) that rotate 1:1 with Orbi's gaze and cast sphere-clipped shadows.
- **Live Day/Night Weather VFX / 实时天气联动与 7 套昼夜动效**
  Syncs local real-time weather automatically (or pick/type any city via the built-in searchable dropdown) with 60 FPS ambient animations for **Sunny (switches automatically to a glowing crescent moon & twinkling stars at night!) / Cloudy / Rain (with crown splashes) / Thunderstorm (with forked lightning) / Snow / Wind / Fog**, plus an independent one-click ON/OFF toggle and preview mode.
- **Real Personality, Moods & Dynamic Topics / 有脾气、懂作息、聊你关心的事**
  Tracks persistent mood, energy, and circadian rhythm across 3 distinct personalities (**Warm / Witty / Bubbly**). Tap gently and it blushes (`shy`); fling it hard into walls and it pouts (`annoyed`). Customize your own **Topics array** (built-in Life & Fun Facts + optional live RSS news & custom keywords/RSS URLs) with clickable `↗` links and comfortable 1.5–2 minute bubble readability.
- **Zero-Interruption Health Care / 懂节奏的健康守护**
  Independent **Hydration** and **Stand-Up** reminders (`1–360 min` custom input) that wait politely if Antigravity is busy, then glide Orbi smoothly to the **center of your screen** so you won't miss it — tap once to confirm and start a guided **30-second OLED countdown** before returning to orbit.
- **Bilingual Auto-Locale / 中英文自动跟随系统**
  Matches your OS language automatically on first run (`System / 中文 / English`) and switches live without restart.

---

## Quick Install & First Run / 安装与首次运行

### Option 1: Install via Antigravity CLI (after publishing to GitHub)
```bash
agy plugin install https://github.com/alwaysLHF/orbi-antigravity-plugin
```

### Option 2: Manual Local Install
1. Clone or copy this directory into `~/.gemini/config/plugins/orbit-companion/`.
2. Launch once — the bundled cross-platform `app/launcher.py` automatically creates `app/.venv` and installs `PySide6-Essentials`:
   - **Windows**: Double-click `app/start_pet.vbs`, or ask Antigravity *"召唤 Orbi 到桌面"*.
   - **macOS / Linux**: Run `bash app/start_pet.sh`, or ask Antigravity *"Launch Orbi"*.

---

## Controls / 交互一览

- **Left-click**: Pet Orbi (tap 3× fast to make it blush; tap during a reminder to check in)
- **Left-drag & fling**: Throw across your screen with zero-G bounce physics
- **Double-click**: Cycle `0G` Zero-G Float → `-G` Anti-Gravity Ceiling → `+G` Normal Gravity
- **Right-click**: Toggle the streamlined frosted-glass quick bar (`0G` / `-G` / `+G` / `⚙ Control Center` / `Launch` / `Quit`)
- **Click speech bubble**: Open the full article in your browser when `↗` is shown, or gently dismiss plain long-stay bubbles early

---

## Platform Support / 平台支持矩阵

| Capability | Windows 10/11 | macOS / Linux |
| :--- | :---: | :---: |
| Transparent frameless anti-gravity UI & Control Center | Full | Full |
| Cross-platform Antigravity `hooks.json` live sync | Full | Full |
| Single-instance lock | Win32 Named Mutex | POSIX `flock` |
| Always-on-top over other topmost windows | Native 64-bit Win32 Guard | Standard Qt `WindowStaysOnTopHint` |
| OS boot auto-start toggle | Automatic Startup `.lnk` | Chat auto-launch supported |

---

## Privacy & Network Disclosure / 隐私与联网说明

- **100% Local by Default**：Bundled Antigravity hooks run locally using Python's standard library and only write normalized status tags (e.g., `thinking`, `coding`, `done`) to local `app/data/agy_status.json`. **Prompts, code, and conversation contents are never uploaded or transmitted.**
- **Optional Live News (Opt-In)**：Fresh installations default to offline-only mode (`online_news_enabled: false`). Enabling **Live News / 联网资讯** fetches public RSS/Atom feeds directly in a background thread and caches headlines locally in `app/data/topic_cache.json`.
- **Live Weather Sync (Toggleable)**：When Weather FX is enabled in `Auto` mode, Orbi queries Open-Meteo (and IP geolocation only if no city is specified) every 25 minutes and caches the summary locally in `app/data/weather_cache.json`. Toggle Weather FX off anytime in the Control Center or tray menu.

---

## License & Third-Party Notices / 开源许可

- Original plugin source code and vector artwork are licensed under the **MIT License** (see [LICENSE](./LICENSE)).
- GUI rendering dynamically imports **PySide6-Essentials** (Qt for Python), distributed separately under **LGPLv3**.
