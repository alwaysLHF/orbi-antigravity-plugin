---
name: orbit-companion
description: >-
  Launch, stop, and configure Orbi (Orbit Companion) — the anti-gravity desktop
  AI secretary, floating pet, and productivity companion for Antigravity. Use
  when the user asks to launch/open/close Orbi, manage Orbi's Desktop Secretary
  Board (work to-dos, daily/weekly scheduled AI web checks & weekly report
  audits, morning/evening daily briefings, direct File Preview report handoff),
  adjust hydration or stand-up break reminders, switch 30 hollow-line OLED
  expressions, wear 12 procedural 3D hats (Wukong, Lady Liberty, Dr. Doom,
  Officer Bunny, Shaun Sheep, Mr. Popo, Ushanka, Santa, Cowboy, Beanie, Plush
  Bug, Sprout Chick), toggle live day/night weather VFX, or change personality,
  custom topics, shell finish, size, or language. 当用户要求召唤/打开/关闭桌面伴侣或
  桌面宠物 Orbi、管理桌面秘书看板（工作待办、每日/每周定时 AI 网页巡检与周报检查、
  早晚报汇总时间、推送报告到文件预览）、设置喝水/站立提醒、切换 30 种空心线条情绪表情、
  更换 12 款 3D 头饰、开启天气动效或调整性格与关注主题时自动使用。
---

# Orbi — Desktop AI Secretary & Anti-Gravity Companion Skill

Use this skill whenever the user wants to launch, stop, open, or configure **Orbi** (`orbit-companion`), including its standalone taskbar **Secretary Board**, work to-dos, scheduled AI web tasks, custom daily briefings, health reminders, 30 hollow-line OLED expressions, 12 procedural 3D hats, live weather VFX, or companion settings.

## Locations

The plugin lives at `~/.gemini/config/plugins/orbit-companion/`.

- App directory: `app/`
- Cross-platform auto-bootstrapping launcher: `app/launcher.py` (automatically creates `app/.venv` and installs `PySide6-Essentials` on first run if missing)
- Live settings file (hot-reloaded by the running app within 500ms): `app/data/settings.json`
- Secretary store (hot-reloaded every 2s): `app/data/secretary.json` & Markdown reports in `app/data/reports/`
- Atomic secretary callback CLI (for reporting task/to-do results back to Orbi): `app/secretary_report.py`
- Live status file (updated automatically by bundled `hooks.json`): `app/data/agy_status.json`
- Persistent vitality state (mood, energy, bond): `app/data/life_state.json`

## Launching and Stopping

- **Launch (cross-platform background daemon)**:
  Run `python app/launcher.py` (or `python3 app/launcher.py` on macOS/Linux)
  inside the plugin directory with `IsDaemon: true`. Add `--open-settings` if
  the user wants the Control Center opened immediately.
- **Silent manual launch**:
  - Windows: double-click `app/start_pet.vbs`
  - macOS / Linux: run `bash app/start_pet.sh`
- **Stop running instance**: Stop the `orbit-companion` `pet.py` process.

## Managing Secretary Tasks, To-Dos & Daily Briefings

- Orbi's standalone **Secretary Board** (`SecretaryWindow`) appears directly on the taskbar (open via system tray icon click or right-click dock `📋` button), supports daily/weekly/interval/manual schedules and automatically links & deduplicates native Antigravity scheduled automations (`sidecars`).
- Clicking **📄 Report** or **📢 Brief Now** hands Markdown reports directly to Antigravity's **File Preview** (`file-preview`) plugin via `pending_open.json` and foregrounds Antigravity.
- To add/update scheduled web tasks, to-dos, or custom briefing times (`briefing_times`, e.g. `["09:30", "18:00"]`) programmatically, update `app/data/secretary.json` cleanly or invoke `app/secretary_report.py`:
  ```bash
  python app/secretary_report.py --kind task --id <id> --status done --summary "<1-sentence summary>" --report "<report_path>"
  ```

## Updating Live Settings Directly

Edit `app/data/settings.json` cleanly (preserving unspecified fields). The
running Orbit Companion watches this file and applies updates live without a
restart:

```json
{
  "finish_key": "titanium",
  "hat_key": "none",
  "weather_enabled": true,
  "weather_mode": "auto",
  "weather_city": "",
  "language": "auto",
  "personality": "warm",
  "chatter_enabled": true,
  "chatter_interval_min": 5,
  "topics": ["life", "knowledge", "tech_news", "world_news", "AI"],
  "online_news_enabled": false,
  "scale": 1.0,
  "agy_sync_enabled": true,
  "health_enabled": true,
  "water_enabled": true,
  "stand_enabled": true,
  "water_interval_min": 45,
  "stand_interval_min": 60,
  "always_on_top": true,
  "auto_launch": true
}
```

Valid values:
- `finish_key`: `"titanium"` (钛空银), `"obsidian"` (曜石黑), `"glacier"` (晴空蓝), `"pearl"` (陶瓷白)
- `hat_key`: `"none"` (不戴帽), `"sprout_chick"` (蒜鸟帽), `"cockroach"` (小强套), `"cowboy"` (牛仔帽), `"beanie"` (毛线帽), `"doom"` (毁灭博士), `"christmas"` (圣诞帽), `"ushanka"` (雷锋帽), `"liberty"` (自由女神), `"wukong"` (紧箍咒), `"sheep"` (小黑羊), `"judy"` (警官兔), `"popo"` (波波先生)
- `weather_enabled`: boolean (`true` / `false`)
- `weather_mode`: `"auto"` (实时自动), `"sunny"` (晴天), `"cloudy"` (多云), `"rain"` (下雨), `"thunder"` (雷雨), `"snow"` (下雪), `"wind"` (大风), `"fog"` (雾天), `"off"` (关闭)
- `weather_city`: string (empty `""` for auto IP geolocation, or any city name like `"北京"`, `"苏州"`, `"Tokyo"`)
- `language`: `"auto"` (follow OS locale), `"zh"` (Chinese), `"en"` (English)
- `personality`: `"warm"` (温柔治愈), `"witty"` (傲娇毒舌), `"energetic"` (元气满满)
- `chatter_interval_min`: integer `1`–`180` (minutes)
- `topics`: list of built-in keys (`"life"`, `"knowledge"`, `"tech_news"`, `"world_news"`) and/or arbitrary custom keywords (e.g. `"AI"`, `"Coffee"`) or direct `https://` RSS feed URLs
- `online_news_enabled`: boolean (`false` by default — offline-only until user opts in)
- `scale`: `0.8` (S), `1.0` (M), `1.25` (L)
- `water_interval_min` / `stand_interval_min`: integer `1`–`360` (minutes)
