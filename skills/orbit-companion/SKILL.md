---
name: orbit-companion
description: >-
  Launch, stop, and configure Orbi (Orbit Companion), the floating anti-gravity
  desktop companion — including live Antigravity status sync, hydration/stand-up
  reminder intervals, personality, custom topics, language, shell finish, wearable
  hats, live weather VFX, size, and auto-start behavior.
---

# Orbi (Orbit Companion) Control Skill

Use this skill whenever the user asks to launch, close, open settings for, or
configure **Orbi** / **Orbit Companion** (such as changing shell finishes,
personality, custom topics, language, resizing, toggling Antigravity work-status
sync, or adjusting hydration/stand-up/speech intervals).

## Locations

The plugin lives at `~/.gemini/config/plugins/orbit-companion/`.

- App directory: `app/`
- Cross-platform auto-bootstrapping launcher: `app/launcher.py` (automatically creates `app/.venv` and installs `PySide6-Essentials` on first run if missing)
- Live settings file (hot-reloaded by the running app within 500ms): `app/data/settings.json`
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
- `hat_key`: `"none"` (不戴帽), `"wizard"` (魔法帽), `"caishen"` (财神帽), `"watermelon"` (西瓜帽), `"lion"` (醒狮帽), `"bunny"` (兔耳帽), `"afro"` (爆炸头), `"pineapple"` (菠萝帽), `"sprout_chick"` (蒜鸟帽), `"crown"` (小皇冠), `"beret"` (画家帽), `"cockroach"` (小强套), `"cowboy"` (牛仔帽), `"beanie"` (毛线帽), `"doom"` (毁灭博士), `"christmas"` (圣诞帽)
- `weather_enabled`: boolean (`true` / `false`)
- `weather_mode`: `"auto"` (实时自动), `"sunny"` (晴天), `"cloudy"` (多云), `"rain"` (下雨), `"thunder"` (雷雨), `"snow"` (下雪), `"wind"` (大风), `"fog"` (雾天), `"off"` (关闭)
- `weather_city`: string (empty `""` for auto IP geolocation, or any city name like `"北京"`, `"南京"`, `"Tokyo"`)
- `language`: `"auto"` (follow OS locale), `"zh"` (Chinese), `"en"` (English)
- `personality`: `"warm"` (温柔治愈), `"witty"` (傲娇毒舌), `"energetic"` (元气满满)
- `chatter_interval_min`: integer `1`–`180` (minutes)
- `topics`: list of built-in keys (`"life"`, `"knowledge"`, `"tech_news"`, `"world_news"`) and/or arbitrary custom keywords (e.g. `"AI"`, `"Coffee"`) or direct `https://` RSS feed URLs
- `scale`: `0.8` (S), `1.0` (M), `1.25` (L)
- `water_interval_min` / `stand_interval_min`: integer `1`–`360` (minutes)
