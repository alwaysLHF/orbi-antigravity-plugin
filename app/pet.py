"""Orbit Companion — PySide6 (LGPLv3) frameless anti-gravity desktop companion."""

from __future__ import annotations

import ctypes
import json
import math
import random
import sys
import time
import webbrowser
from pathlib import Path

from PySide6.QtCore import QPointF, Qt, QTimer
from PySide6.QtGui import (
    QAction,
    QActionGroup,
    QColor,
    QCursor,
    QGuiApplication,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPixmap,
)
from PySide6.QtWidgets import QApplication, QMenu, QSystemTrayIcon, QWidget

from autostart import SingleInstanceLock, is_windows_startup_enabled, set_windows_startup
from expressions import EMOTION_ORDER
from hats import HAT_ORDER, HATS, build_hat_icon, hat_top_clearance
from i18n import SUPPORTED_LANG_MODES, resolve_language, tr
from persona import PERSONALITY_ORDER
from physics import PetPhysics, ScreenBounds
from renderer import POD_CY_RATIO, OrbitRenderer
from secretary import SecretaryEngine
from secretary_ui import ReportViewerWindow, SecretaryWindow, _focus_antigravity_window, open_report_in_file_preview
from settings_panel import OrbitSettingsPanel
from themes import FINISH_ORDER, FINISHES, GravityMode, ShellFinish
from topics import topic_display_name
from weather import WEATHER_MODES


MENU_STYLESHEET = """
QMenu {
    background-color: rgba(13, 17, 25, 244);
    color: #EEF4FF;
    border: 1px solid rgba(255, 255, 255, 38);
    border-radius: 12px;
    padding: 6px 4px;
    font-family: "Microsoft YaHei UI";
    font-size: 9pt;
}
QMenu::item {
    padding: 6px 18px 6px 14px;
    border-radius: 7px;
    margin: 1px 5px;
}
QMenu::item:selected {
    background-color: rgba(56, 189, 248, 95);
    color: #FFFFFF;
}
QMenu::separator {
    height: 1px;
    background: rgba(255, 255, 255, 24);
    margin: 5px 12px;
}
"""

if sys.platform == "win32":
    from ctypes import wintypes

    _USER32 = ctypes.windll.user32
    _USER32.SetWindowPos.argtypes = [
        wintypes.HWND,
        wintypes.HWND,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        ctypes.c_int,
        wintypes.UINT,
    ]
    _USER32.SetWindowPos.restype = wintypes.BOOL
    _USER32.GetWindow.argtypes = [wintypes.HWND, wintypes.UINT]
    _USER32.GetWindow.restype = wintypes.HWND
    _USER32.IsWindowVisible.argtypes = [wintypes.HWND]
    _USER32.IsWindowVisible.restype = wintypes.BOOL
    _USER32.GetWindowRect.argtypes = [wintypes.HWND, ctypes.POINTER(wintypes.RECT)]
    _USER32.GetWindowRect.restype = wintypes.BOOL


def _win32_set_topmost(widget: QWidget, topmost: bool) -> None:
    """Asserts 64-bit safe Windows HWND_TOPMOST without stealing keyboard focus."""
    if sys.platform != "win32":
        return
    try:
        hwnd = wintypes.HWND(int(widget.winId()))
        hwnd_insert = wintypes.HWND(-1 if topmost else -2)
        flags = 0x0002 | 0x0001 | 0x0010  # SWP_NOMOVE | SWP_NOSIZE | SWP_NOACTIVATE
        _USER32.SetWindowPos(hwnd, hwnd_insert, 0, 0, 0, 0, flags)
    except Exception:
        pass


def _win32_has_visible_window_above(widget: QWidget, ignore_hwnds: set[int] | None = None) -> bool:
    if sys.platform != "win32":
        return False
    try:
        hwnd = wintypes.HWND(int(widget.winId()))
        GW_HWNDPREV = 3
        cur = _USER32.GetWindow(hwnd, GW_HWNDPREV)
        ignored = ignore_hwnds or set()
        steps = 0
        while cur and steps < 28:
            steps += 1
            if int(cur) not in ignored and _USER32.IsWindowVisible(cur):
                r = wintypes.RECT()
                if _USER32.GetWindowRect(cur, ctypes.byref(r)) and (r.right - r.left) > 20 and (r.bottom - r.top) > 20:
                    return True
            cur = _USER32.GetWindow(cur, GW_HWNDPREV)
    except Exception:
        return False
    return False


def build_tray_icon(finish: ShellFinish, hat_key: str = "none") -> QIcon:
    img = QImage(64, 64, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    mini_pet = PetPhysics(32.0, 32.0)
    mini_pet.hat_key = hat_key if hat_key in HATS else "none"
    mini_pet.scale = 0.44 if mini_pet.hat_key != "none" else 0.56
    mini_pet.mood = "idle"
    mini_pet.bubble_timer = 0.0
    painter = QPainter(img)
    OrbitRenderer().render(painter, 64, 64, mini_pet, finish)
    painter.end()
    return QIcon(QPixmap.fromImage(img))


class OrbitCompanionWindow(QWidget):
    """Frameless translucent always-on-top Orbit Companion window."""

    CANVAS_W = 372
    CANVAS_H = 404

    def __init__(self) -> None:
        super().__init__()
        self.finish_key: str = "titanium"
        self.hat_key: str = "none"
        self.lang_mode: str = "auto"
        self.always_on_top: bool = True
        self.auto_launch: bool = False
        self._last_conv_id: str = ""

        self._data_dir = Path(__file__).resolve().parent / "data"
        self._data_dir.mkdir(parents=True, exist_ok=True)
        self._settings_path = self._data_dir / "settings.json"
        self._status_path = self._data_dir / "agy_status.json"
        self._manual_quit_path = self._data_dir / "manual_quit.json"

        # Clear any prior manual-quit flag on fresh launch
        try:
            if self._manual_quit_path.exists():
                self._manual_quit_path.unlink()
        except OSError:
            pass

        primary = QGuiApplication.primaryScreen()
        geo = primary.availableGeometry() if primary else None
        start_x = (geo.left() + geo.width() * 0.50) if geo else 960.0
        start_y = (geo.top() + geo.height() * 0.44) if geo else 460.0

        self.pet = PetPhysics(start_x, start_y, data_dir=self._data_dir)
        self.secretary = SecretaryEngine(data_dir=self._data_dir)
        self._load_settings()
        self.pet.lang = resolve_language(self.lang_mode)
        self._sync_secretary_dock_line()
        self.pet.topics.refresh_due_async(self.pet.lang)
        self.pet.weather.refresh_due_async()
        self.pet.show_bubble(self.pet.life.welcome_line(self.pet.lang), duration=4.2)
        self.pet.pulse_wave(max_radius=82.0, duration=0.6)
        self.renderer = OrbitRenderer()

        # Quick dock & bubble hover state
        self.dock_open: bool = False
        self.dock_progress: float = 0.0
        self.dock_idle_timer: float = 0.0
        self.hovered_btn: str | None = None
        self.bubble_hovered: bool = False
        self._seen_weather_version: int = self.pet.weather.state_version
        self._notify_next_weather: bool = False

        # Click vs drag tracking
        self._press_global: QPointF | None = None
        self._press_time: float = 0.0
        self._drag_offset_x: float = 0.0
        self._drag_offset_y: float = 0.0
        self._moved_far: bool = False

        self._setup_window()
        self.settings_panel = OrbitSettingsPanel(self)
        self.secretary_window = SecretaryWindow(self)
        self.secretary_window.setWindowIcon(build_tray_icon(self.finish, self.hat_key))
        self.report_window = ReportViewerWindow()
        self.report_window.setWindowIcon(build_tray_icon(self.finish, self.hat_key))
        self._setup_tray()
        self._sync_window_position()

        # 60 FPS animation loop
        self._last_tick = time.perf_counter()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.timeout.connect(self._on_tick)
        self._timer.start()

        # Live Antigravity status file watcher
        self._last_status_mtime: int = 0
        self._last_status_sig: tuple[str, str, float] | None = None
        self._status_timer = QTimer(self)
        self._status_timer.setInterval(180)
        self._status_timer.timeout.connect(self._poll_agy_status)
        self._status_timer.start()
        self._poll_agy_status(initial=True)

        # Secretary watcher: polls AI task callbacks, due scheduled web tasks, and custom daily briefings
        self._secretary_timer = QTimer(self)
        self._secretary_timer.setInterval(2000)
        self._secretary_timer.timeout.connect(self._poll_secretary)
        self._secretary_timer.start()

        # Settings file hot-reload watcher (allows Antigravity skill commands to update live settings!)
        self._last_settings_mtime: int = self._settings_mtime()
        self._settings_watch_timer = QTimer(self)
        self._settings_watch_timer.setInterval(500)
        self._settings_watch_timer.timeout.connect(self._poll_external_settings)
        self._settings_watch_timer.start()

        # Topmost watchdog (keeps Orbit above other topmost windows without stealing focus)
        self._topmost_timer = QTimer(self)
        self._topmost_timer.setInterval(350)
        self._topmost_timer.timeout.connect(self._enforce_topmost)
        self._topmost_timer.start()

    @property
    def finish(self) -> ShellFinish:
        return FINISHES[self.finish_key]

    def _settings_mtime(self) -> int:
        try:
            return self._settings_path.stat().st_mtime_ns
        except OSError:
            return 0

    def _load_settings(self) -> None:
        try:
            if not self._settings_path.exists():
                return
            data = json.loads(self._settings_path.read_text(encoding="utf-8"))
        except Exception:
            return
        if data.get("finish_key") in FINISHES:
            self.finish_key = data["finish_key"]
        if data.get("hat_key") in HATS:
            self.hat_key = data["hat_key"]
            self.pet.hat_key = self.hat_key
            self.pet.hat_clearance = hat_top_clearance(self.hat_key)
        if isinstance(data.get("scale"), (int, float)):
            self.pet.scale = max(0.75, min(1.35, float(data["scale"])))
        if isinstance(data.get("agy_sync_enabled"), bool):
            self.pet.agy_sync_enabled = data["agy_sync_enabled"]
        if isinstance(data.get("health_enabled"), bool):
            self.pet.health_enabled = data["health_enabled"]
        if isinstance(data.get("water_enabled"), bool):
            self.pet.water_enabled = data["water_enabled"]
        if isinstance(data.get("stand_enabled"), bool):
            self.pet.stand_enabled = data["stand_enabled"]
        if isinstance(data.get("water_interval_min"), int):
            self.pet.water_interval_min = max(1, min(360, data["water_interval_min"]))
        if isinstance(data.get("stand_interval_min"), int):
            self.pet.stand_interval_min = max(1, min(360, data["stand_interval_min"]))
        if isinstance(data.get("always_on_top"), bool):
            self.always_on_top = data["always_on_top"]
        if isinstance(data.get("auto_launch"), bool):
            self.auto_launch = data["auto_launch"]
        else:
            self.auto_launch = is_windows_startup_enabled()
        if data.get("language") in SUPPORTED_LANG_MODES:
            self.lang_mode = data["language"]
        if data.get("personality") in PERSONALITY_ORDER:
            self.pet.life.set_personality(data["personality"])
        if isinstance(data.get("chatter_enabled"), bool):
            self.pet.life.chatter_enabled = data["chatter_enabled"]
        if isinstance(data.get("chatter_interval_min"), int):
            self.pet.life.set_chatter_interval_min(data["chatter_interval_min"])
        if isinstance(data.get("topics"), list):
            self.pet.topics.set_topics(data["topics"])
        if isinstance(data.get("online_news_enabled"), bool):
            self.pet.topics.online_news_enabled = data["online_news_enabled"]
        if isinstance(data.get("weather_enabled"), bool):
            self.pet.weather.enabled = data["weather_enabled"]
        raw_wmode = data.get("weather_mode")
        if raw_wmode == "off":
            self.pet.weather.enabled = False
            self.pet.weather.mode = "auto"
        elif raw_wmode in WEATHER_MODES:
            self.pet.weather.mode = raw_wmode
        if isinstance(data.get("weather_city"), str):
            self.pet.weather.city = data["weather_city"].strip()

    def _save_settings(self) -> None:
        data = {
            "finish_key": self.finish_key,
            "hat_key": self.hat_key,
            "weather_enabled": self.pet.weather.enabled,
            "weather_mode": self.pet.weather.mode,
            "weather_city": self.pet.weather.city,
            "language": self.lang_mode,
            "personality": self.pet.life.personality,
            "chatter_enabled": self.pet.life.chatter_enabled,
            "chatter_interval_min": self.pet.life.chatter_interval_min,
            "topics": list(self.pet.topics.topics),
            "online_news_enabled": self.pet.topics.online_news_enabled,
            "scale": self.pet.scale,
            "agy_sync_enabled": self.pet.agy_sync_enabled,
            "health_enabled": self.pet.health_enabled,
            "water_enabled": self.pet.water_enabled,
            "stand_enabled": self.pet.stand_enabled,
            "water_interval_min": self.pet.water_interval_min,
            "stand_interval_min": self.pet.stand_interval_min,
            "always_on_top": self.always_on_top,
            "auto_launch": self.auto_launch,
        }
        try:
            self._settings_path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
            self._last_settings_mtime = self._settings_mtime()
        except Exception:
            pass

    def _poll_external_settings(self) -> None:
        mtime = self._settings_mtime()
        if mtime and mtime != self._last_settings_mtime:
            self._last_settings_mtime = mtime
            self._load_settings()
            self.pet.lang = resolve_language(self.lang_mode)
            self.pet.weather.refresh_due_async(force=False)
            self.tray.setIcon(build_tray_icon(self.finish, self.hat_key))
            self.tray.setToolTip(tr(self.pet.lang, "tray_tooltip"))
            self.tray.setContextMenu(self._build_tray_menu())
            if self.settings_panel.isVisible():
                self.settings_panel.sync_from_host()
            self.pet.pulse_wave(max_radius=74.0, duration=0.45)
            self.pet.show_bubble(tr(self.pet.lang, "settings_synced"), 1.8)

    def _setup_window(self) -> None:
        flags = Qt.WindowType.FramelessWindowHint | Qt.WindowType.Tool
        if self.always_on_top:
            flags |= Qt.WindowType.WindowStaysOnTopHint
        self.setWindowFlags(flags)
        self.setAttribute(Qt.WidgetAttribute.WA_TranslucentBackground, True)
        self.setAttribute(Qt.WidgetAttribute.WA_NoSystemBackground, True)
        self.setMouseTracking(True)
        self.setFixedSize(self.CANVAS_W, self.CANVAS_H)
        self.setWindowTitle("Orbi")
        self.setCursor(Qt.CursorShape.OpenHandCursor)

    def _setup_tray(self) -> None:
        self.tray = QSystemTrayIcon(self)
        self.tray.setIcon(build_tray_icon(self.finish, self.hat_key))
        self.tray.setToolTip(tr(self.pet.lang, "tray_tooltip"))
        self.tray.activated.connect(self._on_tray_activated)
        self.tray.setContextMenu(self._build_tray_menu())
        self.tray.show()

    def _on_tray_activated(self, reason: QSystemTrayIcon.ActivationReason) -> None:
        if reason in (
            QSystemTrayIcon.ActivationReason.Trigger,
            QSystemTrayIcon.ActivationReason.DoubleClick,
        ):
            self.open_secretary_window()

    def _active_screen_bounds(self) -> ScreenBounds:
        pt = QPointF(self.pet.x, self.pet.y).toPoint()
        screen = QGuiApplication.screenAt(pt) or QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        return ScreenBounds(
            left=float(geo.left()),
            top=float(geo.top()),
            right=float(geo.right()),
            bottom=float(geo.bottom()),
        )

    def _sync_window_position(self) -> None:
        wx = int(round(self.pet.x - self.CANVAS_W * 0.5))
        wy = int(round(self.pet.y - self.CANVAS_H * POD_CY_RATIO))
        self.move(wx, wy)

    def _poll_agy_status(self, initial: bool = False) -> None:
        if not self.pet.agy_sync_enabled:
            return
        try:
            st = self._status_path.stat()
        except OSError:
            return
        if st.st_mtime_ns == self._last_status_mtime:
            return
        self._last_status_mtime = st.st_mtime_ns

        try:
            data = json.loads(self._status_path.read_text(encoding="utf-8"))
        except Exception:
            return

        state = str(data.get("state") or "idle")
        label_key = str(data.get("labelKey") or "")
        label = tr(self.pet.lang, label_key) if label_key else str(data.get("label") or "")
        ts = float(data.get("timestamp") or 0.0)
        conv_id = str(data.get("conversationId") or "")
        if conv_id:
            self._last_conv_id = conv_id
        sig = (state, label_key or label, ts)
        if sig == self._last_status_sig:
            return
        self._last_status_sig = sig

        if initial and (time.time() - ts) > 12.0:
            return
        self.pet.apply_agy_status(state, label, timestamp=ts)

    def _enforce_topmost(self) -> None:
        if not self.always_on_top or not self.isVisible():
            return
        # Never push our windows above an active modal dialog, popup menu, or dropdown!
        if (
            QApplication.activeModalWidget() is not None
            or QApplication.activePopupWidget() is not None
            or self.settings_panel.wx_city_combo.view().isVisible()
        ):
            return
        panel_vis = self.settings_panel.isVisible()
        panel_hwnd = int(self.settings_panel.winId()) if panel_vis else 0
        pet_hwnd = int(self.winId())
        sec_hwnd = int(self.secretary_window.winId()) if self.secretary_window.isVisible() else 0

        ignore_for_pet = {h for h in (panel_hwnd, sec_hwnd) if h}
        ignore_for_panel = {h for h in (pet_hwnd, sec_hwnd) if h}

        if _win32_has_visible_window_above(self, ignore_hwnds=ignore_for_pet or None):
            _win32_set_topmost(self, True)

    def _on_tick(self) -> None:
        now = time.perf_counter()
        dt = max(0.001, min(now - self._last_tick, 0.05))
        self._last_tick = now

        target_dock = 1.0 if self.dock_open else 0.0
        speed = 9.0 if self.dock_open else 11.0
        self.dock_progress += (target_dock - self.dock_progress) * min(1.0, dt * speed)
        if abs(target_dock - self.dock_progress) < 0.01:
            self.dock_progress = target_dock

        if self.dock_open:
            if not self.pet.hovered and self.hovered_btn is None:
                self.dock_idle_timer += dt
                if self.dock_idle_timer > 3.2:
                    self.dock_open = False
                    self.dock_idle_timer = 0.0
            else:
                self.dock_idle_timer = 0.0

        cursor = QCursor.pos()
        bounds = self._active_screen_bounds()
        self.pet.step(dt, bounds, float(cursor.x()), float(cursor.y()), dock_open=self.dock_open)

        # React immediately when an async weather fetch finishes (updates panel + toast!)
        cur_wx_ver = self.pet.weather.state_version
        if cur_wx_ver != self._seen_weather_version:
            self._seen_weather_version = cur_wx_ver
            if self.settings_panel.isVisible():
                self.settings_panel.sync_from_host()
            if self._notify_next_weather:
                self._notify_next_weather = False
                summary = self.pet.weather.status_summary(
                    self.pet.lang, lambda c: tr(self.pet.lang, f"wx_cond_{c}")
                )
                self.pet.show_bubble(summary, 3.2)

        self._sync_window_position()
        self.update()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        self.renderer.render(
            painter,
            self.width(),
            self.height(),
            self.pet,
            self.finish,
            dock_progress=self.dock_progress,
            hovered_btn=self.hovered_btn,
            bubble_hovered=self.bubble_hovered,
        )
        painter.end()

    def _hit_dock_button(self, local_pos: QPointF) -> str | None:
        if self.dock_progress < 0.25:
            return None
        for btn in self.renderer.last_dock_buttons:
            if btn.rect.contains(local_pos):
                return btn.key
        return None

    def _hit_pod(self, local_pos: QPointF) -> bool:
        cx = self.CANVAS_W * 0.5
        cy = self.CANVAS_H * POD_CY_RATIO
        if math.hypot(local_pos.x() - cx, local_pos.y() - cy) <= (self.pet.radius + 8.0):
            return True
        if self.hat_key != "none":
            hat_h = hat_top_clearance(self.hat_key) * self.pet.scale
            if abs(local_pos.x() - cx) <= self.pet.radius * 1.15 and (cy - self.pet.radius - hat_h) <= local_pos.y() <= cy:
                return True
        return False

    def enterEvent(self, event) -> None:  # noqa: N802
        self.pet.hovered = True
        self.pet.wake_up()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:  # noqa: N802
        self.pet.hovered = False
        self.hovered_btn = None
        self.bubble_hovered = False
        super().leaveEvent(event)

    def _hit_clickable_bubble(self, local_pos: QPointF) -> bool:
        return bool(self.pet.bubble_url) and self.renderer.last_bubble_rect.contains(local_pos)

    def mousePressEvent(self, event) -> None:  # noqa: N802
        local_pos = event.position()

        if event.button() == Qt.MouseButton.LeftButton:
            # Always prioritize visible quick-dock buttons first so bubbles never steal clicks!
            btn_key = self._hit_dock_button(local_pos)
            if btn_key is not None:
                self._trigger_dock_action(btn_key)
                event.accept()
                return

            if self._hit_clickable_bubble(local_pos):
                url = self.pet.bubble_url
                if url:
                    if url.startswith("orbi-report://"):
                        rep_path = url[len("orbi-report://") :]
                        if rep_path and Path(rep_path).is_file():
                            self.open_report_viewer(
                                title=Path(rep_path).stem,
                                report_path=rep_path,
                            )
                        else:
                            self.pet.show_bubble(tr(self.pet.lang, "sec_no_report"), 4.0)
                    else:
                        webbrowser.open(url)
                    self.pet.set_mood("happy", 1.8)
                    self.pet.pulse_wave(max_radius=74.0, duration=0.45)
                event.accept()
                return

            if (
                self.pet.bubble_timer > 0.35
                and not self.pet.bubble_url
                and self.pet.active_reminder is None
                and self.renderer.last_bubble_rect.contains(local_pos)
            ):
                # Clicking a plain long-staying speech bubble gently fades it out early
                self.pet.bubble_timer = 0.35
                event.accept()
                return

            if self._hit_pod(local_pos):
                self.dock_open = False
                gpos = event.globalPosition()
                self._press_global = gpos
                self._press_time = time.perf_counter()
                self._moved_far = False
                self._drag_offset_x = self.pet.x - gpos.x()
                self._drag_offset_y = self.pet.y - gpos.y()
                self.setCursor(Qt.CursorShape.ClosedHandCursor)
                self.pet.start_drag(self.pet.x, self.pet.y)
                event.accept()
                return

            if self.dock_open:
                self.dock_open = False
                event.accept()

        elif event.button() == Qt.MouseButton.RightButton:
            self.dock_open = not self.dock_open
            self.dock_idle_timer = 0.0
            if self.dock_open:
                self.pet.wake_up()
                self.pet.pulse_wave(max_radius=68.0, duration=0.42)
            event.accept()

    def mouseMoveEvent(self, event) -> None:  # noqa: N802
        local_pos = event.position()

        if self.pet.dragging and self._press_global is not None:
            gpos = event.globalPosition()
            dist = math.hypot(
                gpos.x() - self._press_global.x(),
                gpos.y() - self._press_global.y(),
            )
            if dist > 6.0:
                self._moved_far = True
            self.pet.move_drag(
                gpos.x() + self._drag_offset_x,
                gpos.y() + self._drag_offset_y,
            )
            self._sync_window_position()
            self.update()
            event.accept()
            return

        b_hov = self._hit_clickable_bubble(local_pos)
        btn_key = self._hit_dock_button(local_pos)
        if btn_key != self.hovered_btn or b_hov != self.bubble_hovered:
            self.hovered_btn = btn_key
            self.bubble_hovered = b_hov
            if btn_key is not None:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
                for b in self.renderer.last_dock_buttons:
                    if b.key == btn_key:
                        self.pet.show_bubble(b.tooltip, duration=1.5, instant=True)
                        break
            elif b_hov:
                self.setCursor(Qt.CursorShape.PointingHandCursor)
            else:
                self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.update()

    def mouseReleaseEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self.pet.dragging:
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            held = time.perf_counter() - self._press_time
            self.pet.end_drag()
            if not self._moved_far and held < 0.28:
                self.pet.on_click_pet()
            self._press_global = None
            event.accept()

    def mouseDoubleClickEvent(self, event) -> None:  # noqa: N802
        if event.button() == Qt.MouseButton.LeftButton and self._hit_pod(event.position()):
            if self.pet.dragging:
                self.pet.end_drag()
            self.setCursor(Qt.CursorShape.OpenHandCursor)
            self.pet.cycle_gravity_mode()
            self.tray.setContextMenu(self._build_tray_menu())
            event.accept()

    def _trigger_dock_action(self, key: str) -> None:
        self.dock_idle_timer = 0.0
        if key == "zero_g":
            self._select_gravity(GravityMode.ZERO_G)
            self.dock_open = False
        elif key == "anti_g":
            self._select_gravity(GravityMode.ANTI_G)
            self.dock_open = False
        elif key == "normal_g":
            self._select_gravity(GravityMode.NORMAL_G)
            self.dock_open = False
        elif key == "secretary":
            self.dock_open = False
            self.toggle_secretary_window()
        elif key == "settings":
            self.dock_open = False
            self.toggle_settings_panel()
        elif key == "launch":
            self.dock_open = False
            self.pet.random_launch()
        elif key == "quit":
            self._quit_app()

    def _build_tray_menu(self) -> QMenu:
        lang = self.pet.lang
        menu = QMenu(self)
        menu.setStyleSheet(MENU_STYLESHEET)

        open_sec_act = QAction(tr(lang, "tray_open_secretary"), menu)
        open_sec_act.triggered.connect(self.open_secretary_window)
        menu.addAction(open_sec_act)

        open_panel_act = QAction(tr(lang, "tray_open_panel"), menu)
        open_panel_act.triggered.connect(self.open_settings_panel)
        menu.addAction(open_panel_act)

        menu.addSeparator()

        grav_group = QActionGroup(menu)
        grav_group.setExclusive(True)
        for mode in (GravityMode.ZERO_G, GravityMode.ANTI_G, GravityMode.NORMAL_G):
            act = QAction(tr(lang, f"mode_{mode.value}"), menu)
            act.setCheckable(True)
            act.setChecked(self.pet.gravity_mode == mode)
            act.triggered.connect(lambda checked=False, m=mode: self._select_gravity(m))
            grav_group.addAction(act)
            menu.addAction(act)

        menu.addSeparator()

        sync_act = QAction(tr(lang, "tray_sync"), menu)
        sync_act.setCheckable(True)
        sync_act.setChecked(self.pet.agy_sync_enabled)
        sync_act.triggered.connect(self._toggle_agy_sync)
        menu.addAction(sync_act)

        orbit_act = QAction(tr(lang, "tray_orbit"), menu)
        orbit_act.setCheckable(True)
        orbit_act.setChecked(self.pet.orbit_cursor)
        orbit_act.triggered.connect(self._toggle_orbit)
        menu.addAction(orbit_act)

        cling_act = QAction(tr(lang, "tray_cling"), menu)
        cling_act.setCheckable(True)
        cling_act.setChecked(self.pet.edge_cling)
        cling_act.triggered.connect(self._toggle_cling)
        menu.addAction(cling_act)

        top_act = QAction(tr(lang, "tray_top"), menu)
        top_act.setCheckable(True)
        top_act.setChecked(self.always_on_top)
        top_act.triggered.connect(self._toggle_always_on_top)
        menu.addAction(top_act)

        auto_act = QAction(tr(lang, "tray_autostart"), menu)
        auto_act.setCheckable(True)
        auto_act.setChecked(self.auto_launch)
        auto_act.triggered.connect(self._toggle_autostart)
        menu.addAction(auto_act)

        menu.addSeparator()

        finish_menu = menu.addMenu(tr(lang, "tray_finish"))
        finish_menu.setStyleSheet(MENU_STYLESHEET)
        finish_group = QActionGroup(finish_menu)
        finish_group.setExclusive(True)
        for key in FINISH_ORDER:
            f_act = QAction(tr(lang, f"finish_{key}"), finish_menu)
            f_act.setCheckable(True)
            f_act.setChecked(self.finish_key == key)
            f_act.triggered.connect(lambda checked=False, k=key: self._select_finish(k))
            finish_group.addAction(f_act)
            finish_menu.addAction(f_act)

        hat_menu = menu.addMenu(tr(lang, "tray_hat"))
        hat_menu.setStyleSheet(MENU_STYLESHEET)
        hat_group = QActionGroup(hat_menu)
        hat_group.setExclusive(True)
        for hkey in HAT_ORDER:
            h_act = QAction(build_hat_icon(hkey, 18), tr(lang, f"hat_{hkey}"), hat_menu)
            h_act.setCheckable(True)
            h_act.setChecked(self.hat_key == hkey)
            h_act.triggered.connect(lambda checked=False, k=hkey: self._select_hat(k))
            hat_group.addAction(h_act)
            hat_menu.addAction(h_act)

        wx_menu = menu.addMenu(tr(lang, "tray_weather"))
        wx_menu.setStyleSheet(MENU_STYLESHEET)
        wx_toggle_act = QAction(tr(lang, "tray_weather_toggle"), wx_menu)
        wx_toggle_act.setCheckable(True)
        wx_toggle_act.setChecked(self.pet.weather.enabled)
        wx_toggle_act.triggered.connect(self._toggle_weather)
        wx_menu.addAction(wx_toggle_act)
        wx_menu.addSeparator()
        wx_group = QActionGroup(wx_menu)
        wx_group.setExclusive(True)
        for wmode in WEATHER_MODES:
            w_act = QAction(tr(lang, f"wx_{wmode}"), wx_menu)
            w_act.setCheckable(True)
            w_act.setChecked(self.pet.weather.enabled and self.pet.weather.mode == wmode)
            w_act.triggered.connect(lambda checked=False, m=wmode: self._select_weather_mode(m))
            wx_group.addAction(w_act)
            wx_menu.addAction(w_act)

        lang_menu = menu.addMenu(tr(lang, "tray_lang"))
        lang_menu.setStyleSheet(MENU_STYLESHEET)
        lang_group = QActionGroup(lang_menu)
        lang_group.setExclusive(True)
        for lmode in SUPPORTED_LANG_MODES:
            l_act = QAction(tr(lang, f"lang_{lmode}"), lang_menu)
            l_act.setCheckable(True)
            l_act.setChecked(self.lang_mode == lmode)
            l_act.triggered.connect(lambda checked=False, lm=lmode: self._select_language(lm))
            lang_group.addAction(l_act)
            lang_menu.addAction(l_act)

        menu.addSeparator()

        launch_act = QAction(tr(lang, "tray_launch"), menu)
        launch_act.triggered.connect(self.pet.random_launch)
        menu.addAction(launch_act)

        center_act = QAction(tr(lang, "tray_center"), menu)
        center_act.triggered.connect(self.recenter_pet)
        menu.addAction(center_act)

        quit_act = QAction(tr(lang, "tray_quit"), menu)
        quit_act.triggered.connect(self._quit_app)
        menu.addAction(quit_act)

        return menu

    def _select_gravity(self, mode: GravityMode) -> None:
        self.pet.set_gravity_mode(mode, announce=True)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_agy_sync(self, checked: bool) -> None:
        self.pet.agy_sync_enabled = checked
        if not checked:
            self.pet.agy_state = "idle"
            self.pet.agy_label = ""
        self._save_settings()
        self.pet.pulse_wave(max_radius=74.0, duration=0.45)
        self.pet.show_bubble(tr(self.pet.lang, "sync_on" if checked else "sync_off"), 2.0)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_water(self, checked: bool) -> None:
        self.pet.water_enabled = checked
        self.pet.water_elapsed = 0.0
        if not checked and self.pet.active_reminder == "water":
            self.pet.cancel_reminder()
        self._save_settings()
        key = "water_on_toast" if checked else "water_off_toast"
        self.pet.show_bubble(tr(self.pet.lang, key, m=self.pet.water_interval_min), 2.0)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_stand(self, checked: bool) -> None:
        self.pet.stand_enabled = checked
        self.pet.stand_elapsed = 0.0
        if not checked and self.pet.active_reminder == "stand":
            self.pet.cancel_reminder()
        self._save_settings()
        key = "stand_on_toast" if checked else "stand_off_toast"
        self.pet.show_bubble(tr(self.pet.lang, key, m=self.pet.stand_interval_min), 2.0)
        self.tray.setContextMenu(self._build_tray_menu())

    def _set_water_interval(self, mins: int) -> None:
        self.pet.water_interval_min = mins
        self.pet.water_enabled = True
        self.pet.health_enabled = True
        self.pet.water_elapsed = 0.0
        self._save_settings()
        self.pet.show_bubble(tr(self.pet.lang, "water_set_toast", m=mins), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _set_stand_interval(self, mins: int) -> None:
        self.pet.stand_interval_min = mins
        self.pet.stand_enabled = True
        self.pet.health_enabled = True
        self.pet.stand_elapsed = 0.0
        self._save_settings()
        self.pet.show_bubble(tr(self.pet.lang, "stand_set_toast", m=mins), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_orbit(self, checked: bool) -> None:
        self.pet.orbit_cursor = checked
        self.pet.pulse_wave(max_radius=74.0, duration=0.45)
        self.pet.show_bubble(tr(self.pet.lang, "orbit_on" if checked else "orbit_off"), 2.0)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_cling(self, checked: bool) -> None:
        self.pet.edge_cling = checked
        if not checked:
            self.pet.clung_edge = None
        self.pet.show_bubble(tr(self.pet.lang, "cling_on" if checked else "cling_off"), 1.8)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_always_on_top(self, checked: bool) -> None:
        self.always_on_top = checked
        self._save_settings()
        self.setWindowFlag(Qt.WindowType.WindowStaysOnTopHint, checked)
        self.show()
        _win32_set_topmost(self, checked)
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_autostart(self, checked: bool) -> None:
        self.auto_launch = checked
        set_windows_startup(checked)
        self._save_settings()
        self.pet.pulse_wave(max_radius=74.0, duration=0.45)
        self.pet.show_bubble(tr(self.pet.lang, "autostart_on" if checked else "autostart_off"), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _select_finish(self, key: str) -> None:
        self.finish_key = key
        self._save_settings()
        self.tray.setIcon(build_tray_icon(self.finish, self.hat_key))
        self.pet.pulse_wave(max_radius=76.0, duration=0.48)
        self.pet.set_mood("wink", 1.6)
        fname = tr(self.pet.lang, f"finish_{key}")
        self.pet.show_bubble(tr(self.pet.lang, "finish_switched", name=fname), 2.0)
        self.tray.setContextMenu(self._build_tray_menu())

    def _select_hat(self, key: str) -> None:
        if key not in HATS:
            key = "none"
        self.hat_key = key
        self.pet.hat_key = key
        self.pet.hat_clearance = hat_top_clearance(key)
        self._save_settings()
        self.tray.setIcon(build_tray_icon(self.finish, self.hat_key))
        self.pet.pulse_wave(max_radius=78.0, duration=0.50)
        self.pet.sx, self.pet.sy = 1.07, 0.94
        if key == "none":
            self.pet.set_mood("happy", 1.8)
            self.pet.show_bubble(tr(self.pet.lang, "hat_removed"), 2.0)
        else:
            self.pet.set_mood(random.choice(["starry", "happy", "wink"]), 2.2)
            self.pet.emit_burst(8, speed_min=45, speed_max=130, accent=True)
            hname = tr(self.pet.lang, f"hat_{key}")
            self.pet.show_bubble(tr(self.pet.lang, "hat_switched", name=hname), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _select_random_hat(self) -> None:
        choices = [k for k in HAT_ORDER if k != "none" and k != self.hat_key]
        if choices:
            self._select_hat(random.choice(choices))

    def _select_mood(self, key: str) -> None:
        if key not in EMOTION_ORDER:
            key = "idle"
        self.pet.set_mood_preview(key, lock=self.pet.mood_locked)
        self.pet.pulse_wave(max_radius=74.0, duration=0.42)
        self.pet.sx, self.pet.sy = 1.05, 0.96
        mname = tr(self.pet.lang, f"mood_{key}")
        self.pet.show_bubble(tr(self.pet.lang, "mood_switched", name=mname), 2.0)

    def _select_random_mood(self) -> None:
        choices = [k for k in EMOTION_ORDER if k != self.pet.mood]
        if choices:
            self._select_mood(random.choice(choices))

    def _toggle_mood_lock(self) -> None:
        self.pet.mood_locked = not self.pet.mood_locked
        if not self.pet.mood_locked and self.pet.mood != "idle":
            self.pet.mood_timer = 4.0

    def _reset_mood_auto(self) -> None:
        self.pet.mood_locked = False
        self.pet.set_mood("idle", 0.5, force=True)
        self.pet.show_bubble(tr(self.pet.lang, "mood_auto_toast"), 2.0)

    # --- Secretary / Work Assistant actions ---
    def _sync_secretary_dock_line(self) -> None:
        c = self.secretary.counts()
        lang = self.pet.lang
        if c["total_tasks"] == 0 and c["open_todos"] == 0:
            self.pet.secretary_dock_line = ""
            self.pet.secretary_dock_accent = ""
            return
        if c["needs_attention"] > 0:
            self.pet.secretary_dock_line = tr(lang, "sec_dock_attn", todos=c["open_todos"], attn=c["needs_attention"])
            self.pet.secretary_dock_accent = "attention"
        elif c["running"] > 0:
            self.pet.secretary_dock_line = tr(lang, "sec_dock_run", todos=c["open_todos"], run=c["running"])
            self.pet.secretary_dock_accent = "running"
        else:
            self.pet.secretary_dock_line = tr(
                lang, "sec_dock_fmt", todos=c["open_todos"], done=c["done_tasks"], total=c["total_tasks"]
            )
            self.pet.secretary_dock_accent = ""

    def _poll_secretary(self) -> None:
        events = self.secretary.poll(self.pet.lang)
        self._sync_secretary_dock_line()
        if not events:
            if self.secretary_window.isVisible():
                self.secretary_window.sync_from_host()
            return

        lang = self.pet.lang
        for ev in events:
            self.pet.wake_up()
            url_arg = f"orbi-report://{ev.report_path}" if ev.report_path else (ev.url or None)
            if ev.kind == "briefing":
                self.pet.set_mood("idea", 4.5)
                self.pet.pulse_wave(max_radius=88.0, duration=0.65)
                self.pet.show_bubble(ev.summary, duration=120.0, url=url_arg)
            elif ev.kind in ("task_attention", "todo_attention"):
                self.pet.set_mood("surprised", 5.0)
                self.pet.pulse_wave(max_radius=90.0, duration=0.65)
                self.pet.show_bubble(
                    tr(lang, "sec_attn_toast", name=ev.title, msg=ev.summary),
                    duration=120.0,
                    url=url_arg,
                )
            elif ev.kind == "task_failed":
                self.pet.set_mood("sad", 4.2)
                self.pet.pulse_wave(max_radius=82.0, duration=0.55)
                self.pet.show_bubble(
                    tr(lang, "sec_fail_toast", name=ev.title, msg=ev.summary),
                    duration=90.0,
                    url=url_arg,
                )
            elif ev.kind in ("task_done", "todo_done"):
                self.pet.set_mood("starry", 3.6)
                self.pet.pulse_wave(max_radius=82.0, duration=0.55)
                self.pet.emit_burst(10, speed_min=45, speed_max=135, accent=True)
                self.pet.show_bubble(
                    tr(lang, "sec_done_toast", name=ev.title, msg=ev.summary),
                    duration=60.0,
                    url=url_arg,
                )

        if self.settings_panel.isVisible():
            self.settings_panel.sync_from_host()
        if self.secretary_window.isVisible():
            self.secretary_window.sync_from_host(force_rebuild=True)

    def open_secretary_window(self) -> None:
        self.secretary_window.setWindowIcon(build_tray_icon(self.finish, self.hat_key))
        self.secretary_window.open_board()

    def open_report_viewer(
        self,
        title: str,
        report_path: str,
        subtitle: str = "",
        fallback_summary: str = "",
        url: str = "",
    ) -> None:
        # Silently queue to Antigravity File Preview (no focus stealing) while popping Orbi's instant HD viewer
        if report_path:
            open_report_in_file_preview(report_path, focus_agy=False)
        self.report_window.setWindowIcon(build_tray_icon(self.finish, self.hat_key))
        self.report_window.open_report(
            lang=self.pet.lang,
            title=title,
            report_path=report_path,
            subtitle=subtitle,
            fallback_summary=fallback_summary,
            url=url,
        )

    def toggle_secretary_window(self) -> None:
        if self.secretary_window.isVisible() and not self.secretary_window.isMinimized():
            self.secretary_window.hide()
        else:
            self.open_secretary_window()

    def _toggle_secretary_briefing(self) -> None:
        nxt = not self.secretary.briefing_enabled
        self.secretary.set_briefing_config(nxt)
        self.pet.show_bubble(tr(self.pet.lang, "sec_briefing_on" if nxt else "sec_briefing_off"), 2.4)

    def _update_secretary_briefing_times(self, raw_times: str) -> None:
        from secretary import parse_briefing_times

        parsed = parse_briefing_times(raw_times)
        if not parsed:
            self.pet.set_mood("confused", 2.0)
            self.pet.show_bubble(tr(self.pet.lang, "sec_briefing_invalid"), 2.8)
            return
        self.secretary.set_briefing_config(self.secretary.briefing_enabled, raw_times)
        self.pet.set_mood("happy", 2.0)
        self.pet.show_bubble(tr(self.pet.lang, "sec_briefing_saved", times=", ".join(parsed)), 2.8)

    def _announce_secretary_briefing(self) -> tuple[str, str]:
        headline, rep_path = self.secretary.generate_briefing(self.pet.lang)
        self.pet.set_mood("idea", 3.5)
        self.pet.pulse_wave(max_radius=82.0, duration=0.55)
        self.pet.show_bubble(headline, duration=90.0, url=f"orbi-report://{rep_path}")
        return headline, rep_path

    def _add_scheduled_task(
        self, title: str, url: str, schedule_kind: str, schedule_value: str, instructions: str
    ) -> None:
        self.secretary.add_scheduled_task(title, url, schedule_kind, schedule_value, instructions)
        self._sync_secretary_dock_line()
        self.pet.set_mood("happy", 2.0)
        self.pet.show_bubble(tr(self.pet.lang, "sec_task_added", name=title), 2.5)

    def _run_scheduled_task(self, task_id: str) -> None:
        task = self.secretary.get_task(task_id)
        if task is None:
            return
        ok, err = self.secretary.dispatch_scheduled_task(task_id, lang=self.pet.lang)
        self._sync_secretary_dock_line()
        if ok:
            self.pet.set_mood("focus", 3.2)
            self.pet.pulse_wave(max_radius=80.0, duration=0.5)
            self.pet.show_bubble(tr(self.pet.lang, "sec_dispatched", name=task.title), 3.2)
        else:
            self.pet.set_mood("sad", 2.8)
            self.pet.show_bubble(tr(self.pet.lang, "sec_fail_toast", name=task.title, msg=err), 3.6)

    def _confirm_plan_fill(self, task_id: str, feedback: str = "", updated_data: dict | None = None) -> None:
        task = self.secretary.get_task(task_id)
        if task is None:
            return
        ok, _err, prompt = self.secretary.confirm_and_dispatch_plan_fill(
            task_id=task_id,
            feedback=feedback,
            updated_data=updated_data,
            lang=self.pet.lang,
        )
        self._sync_secretary_dock_line()
        if ok:
            self.pet.set_mood("focus", 3.5)
            self.pet.pulse_wave(max_radius=82.0, duration=0.55)
            self.pet.show_bubble(tr(self.pet.lang, "sec_plan_dispatched", name=task.title), 3.6)
        else:
            cb = QGuiApplication.clipboard()
            if cb and prompt:
                cb.setText(prompt)
            _focus_antigravity_window()
            self.pet.set_mood("idea", 3.5)
            self.pet.show_bubble(tr(self.pet.lang, "sec_plan_fallback_clip"), 5.5)

    def _add_secretary_todo(self, title: str, due_text: str = "") -> None:
        self.secretary.add_todo(title, due_text)
        self._sync_secretary_dock_line()
        self.pet.set_mood("wink", 1.6)

    def _toggle_secretary_todo(self, todo_id: str) -> None:
        td = self.secretary.toggle_todo_done(todo_id)
        self._sync_secretary_dock_line()
        if td and td.status == "done":
            self.pet.set_mood("happy", 2.2)
            self.pet.emit_burst(8, speed_min=45, speed_max=120, accent=True)
            self.pet.show_bubble(tr(self.pet.lang, "sec_todo_done_toast", name=td.title), 2.4)

    def _delegate_secretary_todo(self, todo_id: str) -> None:
        td = self.secretary.get_todo(todo_id)
        if td is None:
            return
        ok, err = self.secretary.delegate_todo_to_ai(todo_id, lang=self.pet.lang)
        self._sync_secretary_dock_line()
        if ok:
            self.pet.set_mood("focus", 3.2)
            self.pet.pulse_wave(max_radius=80.0, duration=0.5)
            self.pet.show_bubble(tr(self.pet.lang, "sec_dispatched", name=td.title), 3.2)
        else:
            self.pet.set_mood("sad", 2.8)
            self.pet.show_bubble(tr(self.pet.lang, "sec_fail_toast", name=td.title, msg=err), 3.6)

    def _toggle_weather(self, checked: bool) -> None:
        self.pet.weather.enabled = checked
        if checked and self.pet.weather.mode == "auto":
            self.pet.weather.refresh_due_async(force=False)
        self._save_settings()
        self.pet.pulse_wave(max_radius=74.0, duration=0.45)
        self.pet.show_bubble(tr(self.pet.lang, "wx_on_toast" if checked else "wx_off_toast"), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _select_weather_mode(self, mode: str) -> None:
        if mode == "off":
            self._toggle_weather(False)
            return
        if mode not in WEATHER_MODES:
            mode = "auto"
        self.pet.weather.enabled = True
        self.pet.weather.mode = mode
        if mode == "auto":
            self.pet.weather.refresh_due_async(force=True)
        self._save_settings()
        self.pet.pulse_wave(max_radius=76.0, duration=0.48)
        line = self.pet.weather.announce_line(self.pet.life.personality, self.pet.lang)
        self.pet.set_mood("starry" if mode in ("snow", "sunny") else "curious", 2.4)
        self.pet.show_bubble(line, 4.8)
        self.tray.setContextMenu(self._build_tray_menu())

    def _set_weather_city(self, raw_city: str) -> None:
        from weather import _normalize_city_name

        city = _normalize_city_name(raw_city)
        self.pet.weather.city = city
        self.pet.weather.enabled = True
        self.pet.weather.mode = "auto"
        self._notify_next_weather = True
        self.pet.weather.refresh_due_async(force=True)
        self._save_settings()
        self.pet.pulse_wave(max_radius=72.0, duration=0.45)
        if city:
            self.pet.show_bubble(tr(self.pet.lang, "wx_city_updated", city=city), 2.8)
        else:
            self.pet.show_bubble(tr(self.pet.lang, "wx_city_auto"), 2.6)
        self.tray.setContextMenu(self._build_tray_menu())

    def _announce_weather(self) -> None:
        if self.pet.weather.mode == "auto":
            self.pet.weather.refresh_due_async(force=False)
        line = self.pet.weather.announce_line(self.pet.life.personality, self.pet.lang)
        self.pet.wake_up()
        self.pet.set_mood("happy", 2.6)
        self.pet.pulse_wave(max_radius=76.0, duration=0.48)
        self.pet.show_bubble(line, 90.0)

    def _select_personality(self, key: str) -> None:
        self.pet.life.set_personality(key)
        self._save_settings()
        self.pet.speak_spontaneous(category="intro")
        self.tray.setContextMenu(self._build_tray_menu())

    def _toggle_chatter(self, checked: bool) -> None:
        self.pet.life.chatter_enabled = checked
        self._save_settings()
        self.pet.pulse_wave(max_radius=70.0, duration=0.42)
        self.pet.show_bubble(tr(self.pet.lang, "chatter_on" if checked else "chatter_off"), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _set_chatter_interval(self, mins: int) -> None:
        self.pet.life.chatter_enabled = True
        self.pet.life.set_chatter_interval_min(mins)
        self._save_settings()
        self.pet.show_bubble(tr(self.pet.lang, "chatter_set_toast", m=self.pet.life.chatter_interval_min), 2.2)
        self.tray.setContextMenu(self._build_tray_menu())

    def _add_topic(self, raw: str) -> bool:
        added = self.pet.topics.add_topic(raw, self.pet.lang)
        if not added:
            return False
        self._save_settings()
        disp = topic_display_name(added, self.pet.lang)
        self.pet.pulse_wave(max_radius=72.0, duration=0.45)
        self.pet.set_mood("curious", 2.0)
        self.pet.show_bubble(tr(self.pet.lang, "topic_added", name=disp), 2.4)
        return True

    def _remove_topic(self, topic: str) -> None:
        if not self.pet.topics.remove_topic(topic):
            return
        self._save_settings()
        disp = topic_display_name(topic, self.pet.lang)
        self.pet.show_bubble(tr(self.pet.lang, "topic_removed", name=disp), 2.0)

    def _toggle_online_news(self, checked: bool) -> None:
        self.pet.topics.online_news_enabled = checked
        if checked:
            self.pet.topics.refresh_due_async(self.pet.lang)
        self._save_settings()
        self.pet.pulse_wave(max_radius=70.0, duration=0.42)
        self.pet.show_bubble(tr(self.pet.lang, "online_news_on" if checked else "online_news_off"), 2.2)

    def _select_scale(self, scale: float) -> None:
        self.pet.scale = scale
        self._save_settings()
        self.pet.pulse_wave(max_radius=74.0, duration=0.42)
        self.tray.setContextMenu(self._build_tray_menu())

    def _select_language(self, mode: str) -> None:
        if mode not in SUPPORTED_LANG_MODES:
            mode = "auto"
        self.lang_mode = mode
        self.pet.lang = resolve_language(mode)
        self._save_settings()
        self.tray.setToolTip(tr(self.pet.lang, "tray_tooltip"))
        self.tray.setContextMenu(self._build_tray_menu())
        self._sync_secretary_dock_line()
        if self.settings_panel.isVisible():
            self.settings_panel.sync_from_host()
        if self.secretary_window.isVisible():
            self.secretary_window.sync_from_host(force_rebuild=True)
        self.pet.pulse_wave(max_radius=74.0, duration=0.45)
        lname = tr(self.pet.lang, f"lang_{mode}")
        self.pet.show_bubble(tr(self.pet.lang, "lang_switched", name=lname), 2.0)

    def recenter_pet(self) -> None:
        screen = QGuiApplication.primaryScreen()
        geo = screen.availableGeometry()
        self.pet.x = geo.left() + geo.width() * 0.5
        self.pet.y = geo.top() + geo.height() * 0.44
        self.pet.vx = 0.0
        self.pet.vy = 0.0
        self.pet.clung_edge = None
        self.dock_open = False
        self.pet.set_mood("happy", 1.8)
        self.pet.pulse_wave(max_radius=80.0, duration=0.55)
        self.pet.show_bubble(tr(self.pet.lang, "recenter_toast"), 1.8)
        self._sync_window_position()
        self.show()
        if self.always_on_top:
            _win32_set_topmost(self, True)

    def open_settings_panel(self) -> None:
        self.settings_panel.open_beside_pet()
        if self.always_on_top:
            _win32_set_topmost(self, True)

    def toggle_settings_panel(self) -> None:
        if self.settings_panel.isVisible():
            self.settings_panel.hide()
        else:
            self.open_settings_panel()

    def _quit_app(self) -> None:
        self.pet.life.save_state()
        # Record manual dismissal so hooks won't immediately pop Orbit back up in the same chat
        try:
            self._manual_quit_path.write_text(
                json.dumps({"conversationId": self._last_conv_id, "timestamp": time.time()}),
                encoding="utf-8",
            )
        except Exception:
            pass
        self.settings_panel.hide()
        self.secretary_window.hide()
        self.report_window.hide()
        self.tray.hide()
        QApplication.quit()


def render_preview_sheet(out_path: Path) -> None:
    """Renders a 2x2 showcase of Orbit's living emotions (shy, annoyed, curious, starry) & speech bubbles."""
    img = QImage(740, 680, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)

    bg = QLinearGradient(0, 0, 740, 680)
    bg.setColorAt(0.0, QColor("#181D27"))
    bg.setColorAt(1.0, QColor("#0F131B"))
    painter.fillRect(0, 0, 740, 680, bg)

    renderer = OrbitRenderer()
    configs = [
        (0, 10, "titanium", "shy", 0.1, 0.0, "哎呀别一直摸啦，屏幕都要脸红了…"),
        (370, 10, "obsidian", "annoyed", -0.2, 0.05, "喂！我是航天器不是弹力球好吗！！"),
        (0, 345, "glacier", "curious", 0.35, -0.1, "我在认真思考：我是桌宠还是你的监工？"),
        (370, 345, "pearl", "starry", 0.0, -0.1, "耶！！任务大成功！！放烟花庆祝！！"),
    ]
    for ox, oy, fkey, mood, tx, ty, toast in configs:
        pet = PetPhysics(185.0, 160.0)
        pet.mood = mood
        pet.turn_x = tx
        pet.turn_y = ty
        pet.hover_glow = 0.75
        pet.show_bubble(toast, 10.0, instant=True)
        pet.bubble_timer = 5.0
        painter.save()
        painter.translate(ox, oy)
        renderer.render(painter, 370, 320, pet, FINISHES[fkey], dock_progress=0.0, hovered_btn=None)
        painter.restore()

    painter.end()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path))


def render_hats_preview_sheet(out_path: Path) -> None:
    """Renders a full showcase grid of all 10 wearable hats on Orbit Companion."""
    hats = [k for k in HAT_ORDER if k != "none"]
    cols = 5
    rows = (len(hats) + cols - 1) // cols
    cell_w, cell_h = 220, 240
    W, H = cols * cell_w, rows * cell_h + 36
    img = QImage(W, H, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    bg = QLinearGradient(0, 0, W, H)
    bg.setColorAt(0.0, QColor("#181E2B"))
    bg.setColorAt(1.0, QColor("#0E121A"))
    painter.fillRect(0, 0, W, H, bg)

    renderer = OrbitRenderer()
    finishes = ["obsidian", "titanium", "glacier", "pearl"]
    moods = ["happy", "starry", "wink", "idle", "curious"]

    for idx, hkey in enumerate(hats):
        r = idx // cols
        c = idx % cols
        ox = c * cell_w
        oy = 14 + r * cell_h

        pet = PetPhysics(cell_w * 0.5, cell_h * 0.5)
        pet.hat_key = hkey
        pet.hat_clearance = hat_top_clearance(hkey)
        pet.mood = moods[idx % len(moods)]
        pet.turn_x = (-0.18 if idx % 2 == 0 else 0.16)
        pet.turn_y = -0.05
        pet.hover_glow = 0.65
        pet.show_bubble(tr("zh", f"hat_{hkey}"), 10.0, instant=True)
        pet.bubble_timer = 5.0

        painter.save()
        painter.translate(ox, oy)
        renderer.render(painter, cell_w, cell_h, pet, FINISHES[finishes[idx % len(finishes)]], dock_progress=0.0)
        painter.restore()

    painter.end()
    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(str(out_path))


def main() -> int:
    app = QApplication(sys.argv)
    app.setQuitOnLastWindowClosed(False)

    if len(sys.argv) >= 3 and sys.argv[1] == "--preview":
        render_preview_sheet(Path(sys.argv[2]))
        return 0

    if len(sys.argv) >= 3 and sys.argv[1] == "--preview-hats":
        render_hats_preview_sheet(Path(sys.argv[2]))
        return 0

    if len(sys.argv) >= 3 and sys.argv[1] in ("--preview-panel", "--preview-panel-en", "--preview-panel-tab2"):
        win = OrbitCompanionWindow()
        if sys.argv[1] == "--preview-panel-en":
            win.lang_mode = "en"
            win.pet.lang = "en"
        panel = win.settings_panel
        if sys.argv[1] == "--preview-panel-tab2":
            panel.switch_tab(1)
        panel.sync_from_host()
        panel.adjustSize()
        out = Path(sys.argv[2])
        out.parent.mkdir(parents=True, exist_ok=True)
        panel.grab().save(str(out))
        win.tray.hide()
        return 0

    # Single-instance guard for live runs (allows headless --preview commands cleanly)
    lock = SingleInstanceLock()
    if not lock.acquire():
        return 0

    win = OrbitCompanionWindow()
    win.show()
    if win.always_on_top:
        _win32_set_topmost(win, True)
    if "--open-settings" in sys.argv:
        QTimer.singleShot(250, win.open_settings_panel)
    try:
        return app.exec()
    finally:
        lock.release()


if __name__ == "__main__":
    raise SystemExit(main())
