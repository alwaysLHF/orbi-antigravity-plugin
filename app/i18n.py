"""Internationalization (i18n) catalog and OS locale detection for Orbit Companion."""

from __future__ import annotations

import ctypes
import locale
import sys
from typing import Any

SUPPORTED_LANG_MODES = ("auto", "zh", "en")


def detect_system_language() -> str:
    """Detects OS UI language and resolves to 'zh' or 'en'."""
    # Prefer native Windows UI language ID on win32 (more reliable than CRT locale)
    if sys.platform == "win32":
        try:
            lang_id = ctypes.windll.kernel32.GetUserDefaultUILanguage()
            primary_lang = lang_id & 0x3FF
            # 0x04 == LANG_CHINESE
            return "zh" if primary_lang == 0x04 else "en"
        except Exception:
            pass

    try:
        loc = locale.getlocale()[0] or locale.getdefaultlocale()[0] or ""
        if str(loc).lower().startswith("zh"):
            return "zh"
    except Exception:
        pass
    return "en"


def resolve_language(mode: str) -> str:
    """Resolves stored language setting ('auto' | 'zh' | 'en') to active code ('zh' | 'en')."""
    if mode in ("zh", "en"):
        return mode
    return detect_system_language()


STRINGS: dict[str, dict[str, Any]] = {
    "zh": {
        "app_title": "Orbi",
        "panel_title": "Orbi 控制中心",
        "tray_tooltip": "Orbi 反重力伴侣（左键召回 / 右键完整设置）",
        "welcome_toast": "Hi，Orbi 已就绪",
        "settings_synced": "设置已同步更新",
        "recenter_toast": "Hi，我回到中央啦",
        "launch_toast": "磁悬浮弹射启动",
        # Gravity modes
        "mode_zero_g": "0G 失重漂浮",
        "mode_anti_g": "-G 反重力上浮",
        "mode_normal_g": "+G 正常重力",
        # Shell finishes
        "finish_titanium": "钛空银",
        "finish_obsidian": "曜石黑",
        "finish_glacier": "晴空蓝",
        "finish_pearl": "陶瓷白",
        "finish_switched": "已切换 {name}",
        # Control Center labels
        "sec_water": "喝水提醒",
        "sec_stand": "久坐站立提醒",
        "sec_finish": "机身材质",
        "sec_personality": "性格与说话",
        "sec_topics": "关注主题",
        "tab_life": "生活与性格",
        "tab_topics": "主题与外观",
        "topic_placeholder": "输入关键词或 RSS 链接，回车添加...",
        "btn_add": "添加",
        "sw_online_news": "联网资讯",
        "online_news_on": "已开启联网资讯抓取",
        "online_news_off": "已切为纯离线模式",
        "topic_added": "已添加主题：{name}",
        "topic_removed": "已移除主题：{name}",
        "sec_size": "尺寸",
        "sec_lang": "语言",
        "pers_warm": "温柔治愈",
        "pers_witty": "傲娇毒舌",
        "pers_energetic": "元气满满",
        "btn_talk": "聊一句",
        "chatter_on": "自主说话已开启",
        "chatter_off": "已切换安静模式",
        "chatter_set_toast": "自主说话间隔已设为每 {m} 分钟",
        "vital_fmt": "{emotion} · 心情 {mood}% · 电量 {energy}%",
        "state_on": "已开启",
        "state_off": "已关闭",
        "btn_preview": "试看",
        "size_s": "小",
        "size_m": "标准",
        "size_l": "大",
        "lang_auto": "跟随系统",
        "lang_zh": "中文",
        "lang_en": "English",
        "lang_switched": "语言已切换为 {name}",
        "sw_sync": "AI 联动",
        "sw_autostart": "自动启动",
        "sw_cling": "边缘吸附",
        "sw_top": "窗口置顶",
        "spin_suffix": " 分钟",
        "spin_tooltip": "输入自定义分钟数（1–360）并按回车生效",
        # Countdowns & reminders
        "countdown_water": "下次喝水 {m} 分钟",
        "countdown_stand": "站立 {m} 分钟",
        "countdown_off": "健康提醒已关闭",
        "rem_summary_off": "健康提醒已暂停（点击设置）",
        "rem_summary_prefix": "下次提醒：",
        "rem_summary_water": "喝水 {m}m",
        "rem_summary_stand": "站立 {m}m",
        "water_on_toast": "喝水提醒已开启（每 {m} 分钟）",
        "water_off_toast": "喝水提醒已关闭",
        "water_set_toast": "喝水提醒已设为每 {m} 分钟",
        "stand_on_toast": "站立提醒已开启（每 {m} 分钟）",
        "stand_off_toast": "站立提醒已关闭",
        "stand_set_toast": "站立提醒已设为每 {m} 分钟",
        "water_checkin": "补水打卡成功，继续加油！",
        "stand_checkin": "起身拉伸打卡成功！",
        "water_prompts": [
            "该喝口水啦 · 点我开始 30 秒补水",
            "喝口温水润润嗓 · 点我开始 30 秒补水",
            "补水时间到 · 点我确认开始 30 秒",
        ],
        "stand_prompts": [
            "坐久啦，站起来活动 · 点我开始 30 秒",
            "起身伸个懒腰吧 · 点我开始 30 秒倒计时",
            "离开椅子站一会儿 · 点我确认开始 30 秒",
        ],
        "water_countdown_toast": "慢慢喝口温水，顺便放松眼睛… ({s}s)",
        "stand_countdown_toast": "站起来伸个懒腰，活动一下肩颈… ({s}s)",
        # Toggles
        "sync_on": "已开启 Antigravity 状态联动",
        "sync_off": "已暂停状态联动",
        "orbit_on": "已开启环绕鼠标",
        "orbit_off": "已恢复自由漂浮",
        "cling_on": "边缘吸附已开启",
        "cling_off": "边缘吸附已关闭",
        "autostart_on": "已开启开机与对话自动启动",
        "autostart_off": "已关闭自动启动",
        # Dock tooltips
        "dock_zero_g": "零重力漂浮",
        "dock_anti_g": "反重力上浮",
        "dock_normal_g": "正常重力",
        "dock_sync": "Antigravity 状态联动",
        "dock_health": "控制中心 · {summary}",
        "dock_orbit": "环绕鼠标",
        "dock_finish": "切换外壳材质",
        "dock_launch": "磁悬浮弹射",
        "dock_quit": "退出伴侣",
        # Tray menu
        "tray_open_panel": "打开 Orbi 控制中心...",
        "tray_sync": "Antigravity 状态联动",
        "tray_orbit": "环绕鼠标模式",
        "tray_cling": "屏幕边缘吸附",
        "tray_top": "始终置顶显示",
        "tray_autostart": "开机与对话自动启动",
        "tray_finish": "机身材质",
        "tray_lang": "界面语言",
        "tray_launch": "磁悬浮弹射",
        "tray_center": "召回屏幕中央",
        "tray_quit": "退出 Orbi",
        # Interactive click & bounce phrases
        "click_zero_g": [
            "Hi，我在轨待命",
            "0G 悬浮巡航中",
            "右键可唤出控制条",
            "失重状态很舒服",
            "轻轻甩我一下试试",
        ],
        "click_anti_g": [
            "反重力力场已稳定",
            "顶部轨道视野不错",
            "正在克服地球引力",
            "双击可切换重力模式",
        ],
        "click_normal_g": [
            "已切换常规重力",
            "随时准备出发",
            "要不要切回 0G 漂浮？",
            "任务栏上坐得很稳",
        ],
        "bounce_phrases": [
            "缓冲力场已介入",
            "速度有点快哦",
            "精准反弹",
            "有点转晕啦",
        ],
        # Live Antigravity status labels
        "agy_greeting": "新对话已开启",
        "agy_thinking": "正在思考...",
        "agy_thinking_next": "正在继续推进...",
        "agy_thinking_result": "正在整理结果...",
        "agy_reading": "正在阅读代码",
        "agy_reading_outline": "正在浏览结构",
        "agy_reading_search": "正在检索代码",
        "agy_reading_files": "正在查找文件",
        "agy_coding_edit": "正在修改代码",
        "agy_coding_write": "正在编写文件",
        "agy_coding_image": "正在生成图像",
        "agy_running": "正在执行命令",
        "agy_searching": "正在搜索资料",
        "agy_browser": "正在操作浏览器",
        "agy_subagent": "正在派发子任务",
        "agy_working": "正在调用工具",
        "agy_waiting": "等你确认一下",
        "agy_warning": "工具遇到报错，正在排查",
        "agy_done": "任务完成啦",
        "agy_error": "任务执行出错",
        "agy_canceled": "任务已暂停",
    },
    "en": {
        "app_title": "Orbi",
        "panel_title": "Orbi Control Center",
        "tray_tooltip": "Orbi Anti-Gravity Companion (Click to recenter / Right-click menu)",
        "welcome_toast": "Hi, Orbi is online",
        "settings_synced": "Settings updated",
        "recenter_toast": "Back in the center!",
        "launch_toast": "Maglev launch!",
        # Gravity modes
        "mode_zero_g": "0G Zero-G Float",
        "mode_anti_g": "-G Anti-Gravity",
        "mode_normal_g": "+G Normal Gravity",
        # Shell finishes
        "finish_titanium": "Titanium",
        "finish_obsidian": "Obsidian",
        "finish_glacier": "Glacier",
        "finish_pearl": "Pearl",
        "finish_switched": "Finish: {name}",
        # Control Center labels
        "sec_water": "Hydration Reminder",
        "sec_stand": "Stand-Up Reminder",
        "sec_finish": "Shell Finish",
        "sec_personality": "Personality & Speech",
        "sec_topics": "Topics",
        "tab_life": "Life & Mood",
        "tab_topics": "Topics & Look",
        "topic_placeholder": "Add keyword or RSS URL, press Enter...",
        "btn_add": "Add",
        "sw_online_news": "Live News",
        "online_news_on": "Live RSS news enabled",
        "online_news_off": "Switched to offline-only mode",
        "topic_added": "Added topic: {name}",
        "topic_removed": "Removed topic: {name}",
        "sec_size": "Size",
        "sec_lang": "Language",
        "pers_warm": "Warm",
        "pers_witty": "Witty",
        "pers_energetic": "Bubbly",
        "btn_talk": "Talk",
        "chatter_on": "Spontaneous speech on",
        "chatter_off": "Quiet mode on",
        "chatter_set_toast": "Speech interval set to every {m} min",
        "vital_fmt": "{emotion} · Mood {mood}% · Energy {energy}%",
        "state_on": "On",
        "state_off": "Off",
        "btn_preview": "Test",
        "size_s": "S",
        "size_m": "M",
        "size_l": "L",
        "lang_auto": "System",
        "lang_zh": "中文",
        "lang_en": "English",
        "lang_switched": "Language: {name}",
        "sw_sync": "AI Sync",
        "sw_autostart": "Auto Start",
        "sw_cling": "Edge Cling",
        "sw_top": "On Top",
        "spin_suffix": " min",
        "spin_tooltip": "Enter custom minutes (1–360) and press Enter",
        # Countdowns & reminders
        "countdown_water": "Drink in {m}m",
        "countdown_stand": "Stand in {m}m",
        "countdown_off": "Health reminders off",
        "rem_summary_off": "Reminders paused (click to configure)",
        "rem_summary_prefix": "Next: ",
        "rem_summary_water": "Drink {m}m",
        "rem_summary_stand": "Stand {m}m",
        "water_on_toast": "Hydration reminder on (every {m}m)",
        "water_off_toast": "Hydration reminder off",
        "water_set_toast": "Hydration set to every {m} min",
        "stand_on_toast": "Stand-up reminder on (every {m}m)",
        "stand_off_toast": "Stand-up reminder off",
        "stand_set_toast": "Stand-up set to every {m} min",
        "water_checkin": "Hydration checked in!",
        "stand_checkin": "Stretch complete — nice job!",
        "water_prompts": [
            "Time for water · Tap to start 30s break",
            "Stay hydrated · Tap for a 30s sip break",
            "Hydration check · Tap to confirm (30s)",
        ],
        "stand_prompts": [
            "Time to stand up · Tap for 30s stretch",
            "Stand & stretch · Tap to start 30s timer",
            "Escape chair gravity · Tap to confirm (30s)",
        ],
        "water_countdown_toast": "Sip some water & rest your eyes… ({s}s)",
        "stand_countdown_toast": "Stand tall & stretch it out… ({s}s)",
        # Toggles
        "sync_on": "Antigravity live sync on",
        "sync_off": "Live sync paused",
        "orbit_on": "Cursor orbit enabled",
        "orbit_off": "Free float resumed",
        "cling_on": "Edge cling enabled",
        "cling_off": "Edge cling disabled",
        "autostart_on": "Auto-launch on boot & chat enabled",
        "autostart_off": "Auto-launch disabled",
        # Dock tooltips
        "dock_zero_g": "Zero-G Float",
        "dock_anti_g": "Anti-Gravity Up",
        "dock_normal_g": "Normal Gravity",
        "dock_sync": "Antigravity Live Sync",
        "dock_health": "Control Center · {summary}",
        "dock_orbit": "Orbit Cursor",
        "dock_finish": "Switch Shell Finish",
        "dock_launch": "Maglev Launch",
        "dock_quit": "Quit Orbi",
        # Tray menu
        "tray_open_panel": "Open Orbi Control Center...",
        "tray_sync": "Antigravity Live Sync",
        "tray_orbit": "Orbit Cursor Mode",
        "tray_cling": "Screen Edge Cling",
        "tray_top": "Always on Top",
        "tray_autostart": "Auto-Launch on Boot & Chat",
        "tray_finish": "Shell Finish",
        "tray_lang": "Language",
        "tray_launch": "Maglev Launch",
        "tray_center": "Recenter on Screen",
        "tray_quit": "Quit Orbi",
        # Interactive click & bounce phrases
        "click_zero_g": [
            "Hi, ready in orbit",
            "Cruising in 0G",
            "Right-click for quick controls",
            "Weightless feels great",
            "Try flinging me across the screen",
        ],
        "click_anti_g": [
            "Anti-gravity field locked",
            "Nice view from the ceiling",
            "Defying gravity!",
            "Double-click to switch gravity",
        ],
        "click_normal_g": [
            "Standard gravity active",
            "Ready whenever you are",
            "Switch back to 0G?",
            "Resting on the taskbar",
        ],
        "bounce_phrases": [
            "Magnetic buffer engaged!",
            "Whoa, fast throw!",
            "Clean rebound!",
            "Feeling a little dizzy...",
        ],
        # Live Antigravity status labels
        "agy_greeting": "New session started",
        "agy_thinking": "Thinking...",
        "agy_thinking_next": "Working on next step...",
        "agy_thinking_result": "Reviewing results...",
        "agy_reading": "Reading code",
        "agy_reading_outline": "Inspecting structure",
        "agy_reading_search": "Searching codebase",
        "agy_reading_files": "Finding files",
        "agy_coding_edit": "Editing code",
        "agy_coding_write": "Writing file",
        "agy_coding_image": "Generating image",
        "agy_running": "Running command",
        "agy_searching": "Searching the web",
        "agy_browser": "Using browser",
        "agy_subagent": "Running sub-task",
        "agy_working": "Running tool",
        "agy_waiting": "Waiting for your input",
        "agy_warning": "Tool error, investigating",
        "agy_done": "Task complete!",
        "agy_error": "Task encountered an error",
        "agy_canceled": "Task paused",
    },
}


def tr(lang: str, key: str, **kwargs: Any) -> Any:
    """Translates a key for resolved language ('zh' | 'en') with optional format args."""
    table = STRINGS.get(lang, STRINGS["en"])
    val = table.get(key, STRINGS["en"].get(key, key))
    if isinstance(val, str) and kwargs:
        return val.format(**kwargs)
    return val
