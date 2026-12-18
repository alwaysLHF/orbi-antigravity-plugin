"""Anti-gravity physics, 2.5D head-turn parallax, live work status, and health reminders."""

from __future__ import annotations

import math
import random
import time
from collections import deque
from dataclasses import dataclass

from pathlib import Path

from i18n import resolve_language, tr
from persona import LifeEngine
from themes import GravityMode
from topics import TopicEngine
from weather import WeatherEngine, WeatherFX


@dataclass
class Particle:
    """Subtle global-space magnetic field mote."""

    x: float
    y: float
    vx: float
    vy: float
    life: float
    max_life: float
    size: float
    accent: bool = False


@dataclass
class WaveRing:
    """Expanding luminous telemetry ripple ring."""

    radius: float
    max_radius: float
    life: float
    max_life: float


@dataclass
class ScreenBounds:
    left: float
    top: float
    right: float
    bottom: float


class PetPhysics:
    """Precision magnetic-levitation dynamics, live AI status sync, and health timers."""

    BASE_RADIUS = 44.0

    def __init__(self, start_x: float, start_y: float, data_dir: Path | None = None) -> None:
        self.x = float(start_x)
        self.y = float(start_y)
        self.vx = 30.0
        self.vy = -16.0

        # Settings
        self.lang: str = resolve_language("auto")
        self.life = LifeEngine(data_dir=data_dir)
        self.topics = TopicEngine(data_dir=data_dir)
        self.weather = WeatherEngine(data_dir=data_dir)
        self.weather_fx = WeatherFX()
        self.gravity_mode: GravityMode = GravityMode.ZERO_G
        self.edge_cling: bool = True
        self.orbit_cursor: bool = False
        self.scale: float = 1.0
        self.hat_key: str = "none"
        self.hat_clearance: float = 0.0

        # Weighted hardware recoil spring
        self.sx: float = 1.0
        self.sy: float = 1.0
        self.vsx: float = 0.0
        self.vsy: float = 0.0

        # Aerodynamic tilt & 2.5D head-turn vector in [-1, 1]
        self.tilt: float = 0.0
        self.turn_x: float = 0.0
        self.turn_y: float = 0.0
        self._curious_offset_x: float = 0.0
        self._curious_offset_y: float = 0.0
        self._curious_timer: float = 3.5

        # Animation phases
        self.time_elapsed: float = 0.0
        self.breath_phase: float = 0.0
        self.blink_timer: float = random.uniform(2.2, 4.8)
        self.blink_progress: float = 0.0
        self.dizzy_phase: float = 0.0
        self.glint_phase: float = 0.0
        self.idle_seconds: float = 0.0

        # Hover & interaction awareness
        self.hovered: bool = False
        self.hover_glow: float = 0.0

        # Antigravity live work-status sync
        self.agy_sync_enabled: bool = True
        self.agy_state: str = "idle"
        self.agy_label: str = ""
        self.agy_state_age: float = 0.0
        self.agy_spin_phase: float = 0.0
        self.agy_dot_phase: float = 0.0

        # Health care reminders (hydration & stand-up)
        # reminder_phase: "none" | "alert" (centered, waiting user tap) | "countdown" (30s break timer)
        self.health_enabled: bool = True
        self.water_enabled: bool = True
        self.stand_enabled: bool = True
        self.water_interval_min: int = 45
        self.stand_interval_min: int = 60
        self.water_elapsed: float = 0.0
        self.stand_elapsed: float = 0.0
        self.active_reminder: str | None = None
        self.reminder_phase: str = "none"
        self.reminder_age: float = 0.0
        self.reminder_countdown_total: float = 30.0
        self.reminder_countdown_left: float = 0.0
        self._pending_reminder: str | None = None

        # Cling & screen-edge state
        self.clung_edge: str | None = None
        self.cling_timer: float = 0.0
        self.hop_timer: float = random.uniform(3.2, 6.4)
        self.near_top_edge: bool = False
        self.near_bottom_edge: bool = False

        # OLED mood state (30 hollow-line expressions + optional preview lock)
        self.mood: str = "happy"
        self.mood_timer: float = 1.8
        self.mood_locked: bool = False
        self._micro_mood_timer: float = random.uniform(14.0, 24.0)

        # Compact live secretary status line shown in right-click quick dock
        self.secretary_dock_line: str = ""
        self.secretary_dock_accent: str = ""  # "" | "running" | "attention"

        # Floating status & speech bubble (with smooth typewriter reveal & optional news link)
        self.bubble_text: str = self.life.welcome_line(self.lang)
        self.bubble_timer: float = 4.2
        self.bubble_max_timer: float = 4.2
        self.bubble_typed: float = 0.0
        self.bubble_url: str | None = None

        # Drag & fling history
        self.dragging: bool = False
        self.drag_samples: deque[tuple[float, float, float]] = deque(maxlen=10)
        self.last_drag_x: float = self.x
        self.last_drag_y: float = self.y

        # Visual effects
        self.particles: list[Particle] = []
        self.waves: list[WaveRing] = []
        self._trail_accum: float = 0.0

    @property
    def radius(self) -> float:
        return self.BASE_RADIUS * self.scale

    @property
    def is_agy_busy(self) -> bool:
        return self.agy_sync_enabled and self.agy_state in (
            "thinking",
            "reading",
            "coding",
            "running",
            "searching",
            "working",
            "waiting",
            "warning",
        )

    def wake_up(self) -> None:
        self.idle_seconds = 0.0
        if self.mood == "sleepy":
            self.mood = "idle"
            self.mood_timer = 0.0

    def show_bubble(
        self,
        text: str,
        duration: float = 3.0,
        instant: bool = False,
        url: str | None = None,
    ) -> None:
        self.bubble_text = text
        self.bubble_url = url
        min_read = max(2.4, len(text) * 0.14 + 1.5)
        if url:
            min_read = max(min_read, 5.8)
        final_dur = max(duration, min(7.5, min_read)) if duration < 10.0 else duration
        self.bubble_timer = final_dur
        self.bubble_max_timer = final_dur
        self.bubble_typed = float(len(text)) if instant else 0.0

    def _life_fallback_thought(self) -> tuple[str, str]:
        slot = self.life.time_slot()
        if self.life.energy < 35.0 or (slot == "night" and random.random() < 0.5):
            return "sleepy", self.life.pick_line("sleepy", self.lang)
        pick_cat = random.choice(["idle", "idle", "curious", slot])
        mood = "curious" if pick_cat == "curious" else random.choice(["happy", "wink", "curious"])
        return mood, self.life.pick_line(pick_cat, self.lang)

    def speak_spontaneous(self, category: str | None = None) -> None:
        """Immediately lets Orbit share an in-character thought (or topic knowledge/news) above its head."""
        self.wake_up()
        if category:
            line = self.life.pick_line(category, self.lang)
            mood = "happy" if category == "intro" else "curious"
            self.set_mood(mood, 3.0)
            self.pulse_wave(max_radius=70.0, duration=0.45)
            self.show_bubble(line, duration=4.4)
            return

        item = self.topics.pick_thought(self.life.personality, self.lang, self._life_fallback_thought)
        if item.mood != "idle":
            self.set_mood(item.mood, 3.4)
        self.pulse_wave(max_radius=70.0, duration=0.45)
        # Keep spoken topic / news bubbles visible for 1.5–2 minutes so the user won't miss them
        self.show_bubble(item.text, duration=120.0 if item.url else 90.0, url=item.url)

    def set_mood(self, mood: str, duration: float = 1.8, *, force: bool = False) -> None:
        if self.mood_locked and not force:
            return
        self.mood = mood
        self.mood_timer = duration
        if mood != "sleepy":
            self.idle_seconds = 0.0

    def set_mood_preview(self, mood: str, lock: bool = False) -> None:
        self.mood_locked = lock
        self.mood = mood
        self.mood_timer = 0.0 if lock else 15.0
        self.idle_seconds = 0.0

    def pulse_wave(self, max_radius: float = 78.0, duration: float = 0.55) -> None:
        self.waves.append(WaveRing(radius=self.BASE_RADIUS, max_radius=max_radius, life=duration, max_life=duration))

    def apply_agy_status(self, state: str, label: str, timestamp: float | None = None) -> None:
        if not self.agy_sync_enabled:
            return
        if timestamp is not None and (time.time() - timestamp) > 75.0:
            return

        prev = self.agy_state
        self.agy_state = state
        self.agy_label = label
        self.agy_state_age = 0.0
        self.wake_up()

        if state == "greeting":
            self.set_mood("happy", 2.4)
            self.pulse_wave(max_radius=78.0, duration=0.55)
            self.show_bubble(label or tr(self.lang, "agy_greeting"), duration=2.6)
        elif state in ("thinking", "reading", "coding", "running", "searching", "working"):
            if prev in ("idle", "done", "canceled", "error"):
                self.pulse_wave(max_radius=72.0, duration=0.48)
            if label:
                self.show_bubble(label, duration=3.6)
        elif state == "waiting":
            self.pulse_wave(max_radius=76.0, duration=0.55)
            self.set_mood("idle", 0.5)
            self.show_bubble(label or tr(self.lang, "agy_waiting"), duration=4.5)
        elif state == "warning":
            self.pulse_wave(max_radius=78.0, duration=0.50)
            self.show_bubble(self.life.on_task_warning(self.lang) if self.life.chatter_enabled else (label or tr(self.lang, "agy_warning")), duration=3.6)
        elif state == "done":
            mood, line = self.life.on_task_done(self.lang)
            mood = random.choice([mood, "starry", "party", "fire", "laugh"])
            self.set_mood(mood, 4.2)
            self.pulse_wave(max_radius=88.0, duration=0.65)
            self.sx, self.sy = 1.09, 0.92
            if self.gravity_mode == GravityMode.NORMAL_G:
                self.vy = min(self.vy, -240.0)
            elif self.gravity_mode == GravityMode.ZERO_G:
                self.vy -= 45.0
            self.emit_burst(12, speed_min=55, speed_max=150, accent=True)
            self.show_bubble(line, duration=4.6)
        elif state == "error":
            self.set_mood(random.choice(["dizzy", "sweat", "confused", "sad"]), 3.0)
            self.pulse_wave(max_radius=82.0, duration=0.55)
            self.show_bubble(label or tr(self.lang, "agy_error"), duration=3.8)
        elif state == "canceled":
            self.set_mood("idle", 0.6)
            self.show_bubble(label or tr(self.lang, "agy_canceled"), duration=2.4)

    def set_gravity_mode(self, mode: GravityMode, announce: bool = True) -> None:
        self.wake_up()
        self.gravity_mode = mode
        self.clung_edge = None
        self.pulse_wave(max_radius=82.0, duration=0.58)

        if mode == GravityMode.ZERO_G:
            self.vx += random.uniform(-75.0, 75.0)
            self.vy = -abs(self.vy) * 0.35 - random.uniform(40.0, 80.0)
            self.sx, self.sy = 1.07, 0.94
            self.set_mood("happy", 1.8)
        elif mode == GravityMode.ANTI_G:
            self.vy = min(self.vy, -190.0)
            self.sx, self.sy = 0.93, 1.09
            self.set_mood("starry", 2.0)
        elif mode == GravityMode.NORMAL_G:
            self.vy = max(self.vy, 110.0)
            self.sx, self.sy = 0.95, 1.06
            self.set_mood("idle", 0.5)

        self.emit_burst(10, speed_min=55, speed_max=150)
        if announce:
            self.show_bubble(tr(self.lang, f"mode_{mode.value}"), duration=2.2)

    def cycle_gravity_mode(self) -> GravityMode:
        nxt = self.gravity_mode.next_mode()
        self.set_gravity_mode(nxt, announce=True)
        return nxt

    def random_launch(self) -> None:
        self.wake_up()
        self.clung_edge = None
        angle = random.uniform(0, math.tau)
        speed = random.uniform(540.0, 820.0)
        self.vx = math.cos(angle) * speed
        self.vy = math.sin(angle) * speed
        self.sx, self.sy = 1.10, 0.92
        self.set_mood("cool", 2.1)
        self.pulse_wave(max_radius=80.0, duration=0.48)
        self.emit_burst(12, speed_min=75, speed_max=190, accent=True)
        self.show_bubble(tr(self.lang, "launch_toast"), duration=1.8)

    def trigger_reminder(self, kind: str) -> None:
        """Glides Orbi to screen center and waits for the user to tap & confirm a 30s break."""
        self.wake_up()
        self.active_reminder = kind
        self.reminder_phase = "alert"
        self.reminder_age = 0.0
        self.reminder_countdown_left = 0.0
        self._pending_reminder = None
        self.clung_edge = None

        if kind == "water":
            self.water_elapsed = 0.0
            self.pulse_wave(max_radius=88.0, duration=0.65)
            self.sx, self.sy = 1.07, 0.94
            self.emit_burst(10, speed_min=45, speed_max=130, accent=True)
            self.show_bubble(random.choice(tr(self.lang, "water_prompts")), duration=9999.0)
        elif kind == "stand":
            self.stand_elapsed = 0.0
            self.pulse_wave(max_radius=92.0, duration=0.70)
            self.sx, self.sy = 0.92, 1.11
            self.emit_burst(12, speed_min=55, speed_max=145, accent=True)
            self.show_bubble(random.choice(tr(self.lang, "stand_prompts")), duration=9999.0)

    def start_reminder_countdown(self) -> bool:
        """Transitions an active alert reminder into the 30-second break countdown."""
        if self.active_reminder is None or self.reminder_phase != "alert":
            return False
        self.reminder_phase = "countdown"
        self.reminder_countdown_total = 30.0
        self.reminder_countdown_left = 30.0
        self.wake_up()
        self.pulse_wave(max_radius=86.0, duration=0.58)
        self.sx, self.sy = 1.08, 0.93
        self.emit_burst(10, speed_min=50, speed_max=140, accent=True)
        toast_key = "water_countdown_toast" if self.active_reminder == "water" else "stand_countdown_toast"
        self.show_bubble(tr(self.lang, toast_key, s=30), duration=32.0, instant=True)
        return True

    def finish_reminder_countdown(self) -> None:
        """Completes the 30-second countdown with a starry celebration and resets timers."""
        if self.active_reminder is None:
            return
        kind = self.active_reminder
        self.active_reminder = None
        self.reminder_phase = "none"
        self.reminder_age = 0.0
        self.reminder_countdown_left = 0.0
        self.wake_up()
        self.set_mood("starry", 3.0)
        self.pulse_wave(max_radius=90.0, duration=0.65)
        self.sx, self.sy = 1.11, 0.90
        self.emit_burst(16, speed_min=60, speed_max=170, accent=True)
        if kind == "water":
            self.water_elapsed = 0.0
        else:
            self.stand_elapsed = 0.0
        self.show_bubble(self.life.on_health_checkin(kind, self.lang), duration=4.0)

    def cancel_reminder(self) -> None:
        self.active_reminder = None
        self.reminder_phase = "none"
        self.reminder_age = 0.0
        self.reminder_countdown_left = 0.0

    def remaining_reminder_summary(self) -> str:
        if not self.health_enabled or (not self.water_enabled and not self.stand_enabled):
            return tr(self.lang, "rem_summary_off")
        parts: list[str] = []
        if self.water_enabled:
            rem_w = max(1, int(math.ceil((self.water_interval_min * 60.0 - self.water_elapsed) / 60.0)))
            parts.append(tr(self.lang, "rem_summary_water", m=rem_w))
        if self.stand_enabled:
            rem_s = max(1, int(math.ceil((self.stand_interval_min * 60.0 - self.stand_elapsed) / 60.0)))
            parts.append(tr(self.lang, "rem_summary_stand", m=rem_s))
        return tr(self.lang, "rem_summary_prefix") + " / ".join(parts)

    def on_click_pet(self) -> None:
        if self.active_reminder is not None:
            if self.reminder_phase == "alert":
                self.start_reminder_countdown()
            else:
                # During 30s countdown, a playful gentle pulse acknowledges without cancelling
                self.pulse_wave(max_radius=72.0, duration=0.42)
                self.sx, self.sy = 1.05, 0.96
            return
        self.wake_up()
        self.clung_edge = None
        self.sx, self.sy = 1.09, 0.92
        self.pulse_wave(max_radius=70.0, duration=0.46)

        if self.gravity_mode == GravityMode.ANTI_G:
            self.vy = max(self.vy, 150.0)
            self.vx += random.uniform(-90.0, 90.0)
        elif self.gravity_mode == GravityMode.NORMAL_G:
            self.vy = -random.uniform(220.0, 310.0)
            self.vx += random.uniform(-100.0, 100.0)
        else:
            ang = random.uniform(0, math.tau)
            self.vx += math.cos(ang) * 95.0
            self.vy += math.sin(ang) * 95.0

        mood, line = self.life.on_pet(self.lang)
        self.set_mood(mood, 2.6)
        self.emit_burst(8, speed_min=45, speed_max=120, accent=(mood in ("starry", "shy")))
        self.show_bubble(line, duration=3.4)

    def start_drag(self, gx: float, gy: float) -> None:
        self.wake_up()
        self.dragging = True
        self.clung_edge = None
        self.vx = 0.0
        self.vy = 0.0
        self.drag_samples.clear()
        now = time.perf_counter()
        self.drag_samples.append((now, gx, gy))
        self.last_drag_x = gx
        self.last_drag_y = gy
        self.sx, self.sy = 0.95, 1.06
        self.set_mood("grabbed", 99.0)

    def move_drag(self, gx: float, gy: float) -> None:
        if not self.dragging:
            return
        now = time.perf_counter()
        dx = gx - self.last_drag_x
        self.last_drag_x = gx
        self.last_drag_y = gy
        self.x = gx
        self.y = gy
        self.drag_samples.append((now, gx, gy))
        target_tilt = max(-16.0, min(16.0, dx * 1.15))
        self.tilt += (target_tilt - self.tilt) * 0.32

    def end_drag(self) -> float:
        self.dragging = False
        now = time.perf_counter()
        vx, vy = 0.0, 0.0
        recent = [s for s in self.drag_samples if now - s[0] <= 0.11]
        if len(recent) >= 2:
            t0, x0, y0 = recent[0]
            t1, x1, y1 = recent[-1]
            dt = max(0.012, t1 - t0)
            vx = (x1 - x0) / dt
            vy = (y1 - y0) / dt

        speed = math.hypot(vx, vy)
        max_speed = 1600.0
        if speed > max_speed:
            factor = max_speed / speed
            vx *= factor
            vy *= factor
            speed = max_speed

        self.vx = vx
        self.vy = vy

        if speed > 440.0:
            self.set_mood("cool", 1.8)
            self.emit_burst(10, speed_min=55, speed_max=160, accent=True)
        else:
            self.set_mood("idle", 0.3)
        return speed

    def emit_burst(
        self,
        count: int,
        speed_min: float = 40.0,
        speed_max: float = 130.0,
        accent: bool = False,
        ox: float = 0.0,
        oy: float = 0.0,
    ) -> None:
        for _ in range(count):
            if len(self.particles) >= 36:
                break
            ang = random.uniform(0, math.tau)
            spd = random.uniform(speed_min, speed_max)
            max_life = random.uniform(0.35, 0.72)
            self.particles.append(
                Particle(
                    x=self.x + ox + random.uniform(-5, 5),
                    y=self.y + oy + random.uniform(-5, 5),
                    vx=math.cos(ang) * spd,
                    vy=math.sin(ang) * spd,
                    life=max_life,
                    max_life=max_life,
                    size=random.uniform(1.8, 3.6) * self.scale,
                    accent=accent,
                )
            )

    def step(
        self,
        dt: float,
        bounds: ScreenBounds,
        cursor_x: float,
        cursor_y: float,
        dock_open: bool = False,
    ) -> None:
        dt = max(0.001, min(dt, 0.05))
        self.time_elapsed += dt
        self.breath_phase += dt * 2.1
        self.dizzy_phase += dt * 7.2
        self.glint_phase += dt * 1.4
        self.agy_spin_phase += dt * 3.6
        self.agy_dot_phase += dt * 4.5

        # Live work-status decay & auto-timeout
        if self.agy_state != "idle":
            self.agy_state_age += dt
            if self.agy_state in ("done", "greeting", "canceled", "error") and self.agy_state_age > 4.6:
                self.agy_state = "idle"
                self.agy_label = ""
            elif self.agy_state == "warning" and self.agy_state_age > 4.2:
                self.agy_state = "thinking"
                self.agy_state_age = 0.0
            elif self.is_agy_busy and self.agy_state_age > 90.0:
                self.agy_state = "idle"
                self.agy_label = ""

        # Health reminder state machine (alert stays centered until user clicks -> 30s countdown -> celebration)
        if self.active_reminder is not None:
            self.reminder_age += dt
            if self.reminder_phase == "alert":
                # Gentle attention ripple every 4.5s until the user confirms
                if int((self.reminder_age - dt) / 4.5) != int(self.reminder_age / 4.5):
                    self.pulse_wave(max_radius=82.0, duration=0.62)
                # Keep prompt bubble alive while waiting for confirmation
                if self.bubble_timer < 10.0:
                    self.bubble_timer = 9999.0
            elif self.reminder_phase == "countdown":
                prev_sec = int(math.ceil(self.reminder_countdown_left))
                self.reminder_countdown_left = max(0.0, self.reminder_countdown_left - dt)
                cur_sec = int(math.ceil(self.reminder_countdown_left))
                if cur_sec != prev_sec and cur_sec > 0:
                    toast_key = "water_countdown_toast" if self.active_reminder == "water" else "stand_countdown_toast"
                    self.bubble_text = tr(self.lang, toast_key, s=cur_sec)
                    self.bubble_typed = float(len(self.bubble_text))
                    self.bubble_timer = max(self.bubble_timer, 5.0)
                if self.reminder_countdown_left <= 0.0:
                    self.finish_reminder_countdown()
        elif self.health_enabled:
            if self.water_enabled:
                self.water_elapsed += dt
                if self.water_elapsed >= self.water_interval_min * 60.0:
                    self._pending_reminder = "water"
                    self.water_elapsed = 0.0
            if self.stand_enabled:
                self.stand_elapsed += dt
                if self.stand_elapsed >= self.stand_interval_min * 60.0:
                    self._pending_reminder = "stand"
                    self.stand_elapsed = 0.0

            if self._pending_reminder is not None and not self.is_agy_busy and not self.dragging:
                self.trigger_reminder(self._pending_reminder)

        target_hover = 1.0 if (self.hovered or dock_open or self.is_agy_busy or self.active_reminder is not None) else 0.0
        self.hover_glow += (target_hover - self.hover_glow) * min(1.0, dt * 10.0)

        if not self.dragging and not self.hovered and not dock_open and not self.is_agy_busy and self.active_reminder is None:
            self.idle_seconds += dt
            if self.idle_seconds > 32.0 and self.mood == "idle":
                self.mood = "sleepy"
        else:
            self.wake_up()

        # Advance living vitality & spontaneous topic-driven monologue
        self.life.step(dt, is_busy=self.is_agy_busy, is_sleepy=(self.mood == "sleepy"))
        can_speak = (
            not self.dragging
            and not dock_open
            and not self.is_agy_busy
            and self.active_reminder is None
            and self.bubble_timer <= 0.0
        )
        thought = self.life.pop_spontaneous_thought(dt, self.lang, can_speak=can_speak)
        if thought is not None:
            item = self.topics.pick_thought(self.life.personality, self.lang, lambda: thought)
            if item.mood != "idle":
                self.set_mood(item.mood, 3.8)
            self.show_bubble(item.text, duration=120.0 if item.url else 90.0, url=item.url)

        if self.bubble_timer > 0:
            self.bubble_timer = max(0.0, self.bubble_timer - dt)
            if self.bubble_timer == 0.0:
                self.bubble_url = None
            if self.bubble_typed < len(self.bubble_text):
                self.bubble_typed = min(float(len(self.bubble_text)), self.bubble_typed + dt * 26.0)

        if not self.dragging and not self.mood_locked and self.mood_timer > 0:
            self.mood_timer = max(0.0, self.mood_timer - dt)
            if self.mood_timer == 0.0 and self.mood != "sleepy":
                self.mood = "idle"

        # Occasional spontaneous micro-expressions from the 30-emotion library while idle
        if (
            not self.dragging
            and not self.mood_locked
            and not self.is_agy_busy
            and self.active_reminder is None
            and self.mood == "idle"
        ):
            self._micro_mood_timer -= dt
            if self._micro_mood_timer <= 0.0:
                self._micro_mood_timer = random.uniform(16.0, 28.0)
                if self.life.personality == "witty":
                    pool = ["smug", "skeptical", "cool", "mischief", "speechless", "wink", "thinking", "sweat"]
                elif self.life.personality == "energetic":
                    pool = ["happy", "laugh", "starry", "party", "music", "idea", "fire", "wink", "love"]
                else:
                    pool = ["happy", "curious", "music", "shy", "wink", "love", "thinking", "idea", "kiss"]
                self.set_mood(random.choice(pool), random.uniform(2.6, 4.2))

        self.blink_timer -= dt
        if self.blink_timer <= 0:
            self.blink_progress += dt * 12.0
            if self.blink_progress >= 2.0:
                self.blink_progress = 0.0
                self.blink_timer = random.uniform(2.5, 5.4)

        # 2.5D head-turn tracking
        dx_c = cursor_x - self.x
        dy_c = cursor_y - self.y
        dist_c = math.hypot(dx_c, dy_c)

        self._curious_timer -= dt
        if self._curious_timer <= 0:
            self._curious_timer = random.uniform(3.0, 6.5)
            self._curious_offset_x = random.uniform(-0.22, 0.22)
            self._curious_offset_y = random.uniform(-0.14, 0.14)

        if self.mood == "sleepy":
            target_tx, target_ty = 0.0, 0.25
        elif dist_c > 1.0:
            reach = min(1.0, dist_c / 260.0)
            target_tx = (dx_c / dist_c) * reach
            target_ty = (dy_c / dist_c) * reach * 0.82
            if dist_c > 500.0:
                target_tx = target_tx * 0.65 + self._curious_offset_x
                target_ty = target_ty * 0.65 + self._curious_offset_y
        else:
            target_tx, target_ty = 0.0, 0.0

        mag = math.hypot(target_tx, target_ty)
        if mag > 1.0:
            target_tx /= mag
            target_ty /= mag

        follow_speed = 9.5 if self.hovered or dist_c < 380 else 4.8
        self.turn_x += (target_tx - self.turn_x) * min(1.0, dt * follow_speed)
        self.turn_y += (target_ty - self.turn_y) * min(1.0, dt * follow_speed)

        if not self.dragging:
            if self.active_reminder is not None and not dock_open:
                # Smoothly glide Orbi to the center of the screen so the reminder is impossible to miss!
                cx_t = (bounds.left + bounds.right) * 0.5
                cy_t = (bounds.top + bounds.bottom) * 0.45
                dx_t = cx_t - self.x
                dy_t = cy_t - self.y
                self.vx += (dx_t * 16.0 - self.vx * 6.5) * dt
                self.vy += (dy_t * 16.0 - self.vy * 6.5) * dt
                self.x += self.vx * dt
                self.y += self.vy * dt
                self.clung_edge = None
                self._clamp_bounds_soft(bounds)
            elif dock_open:
                self.vx *= math.exp(-7.5 * dt)
                self.vy *= math.exp(-7.5 * dt)
                self.x += self.vx * dt
                self.y += self.vy * dt
                self._clamp_bounds_soft(bounds)
            else:
                self._step_motion(dt, bounds, cursor_x, cursor_y)

        stiffness = 190.0
        damping = 16.0
        self.vsx += ((1.0 - self.sx) * stiffness - self.vsx * damping) * dt
        self.vsy += ((1.0 - self.sy) * stiffness - self.vsy * damping) * dt
        self.sx = max(0.84, min(1.18, self.sx + self.vsx * dt))
        self.sy = max(0.84, min(1.18, self.sy + self.vsy * dt))

        if not self.dragging:
            target_tilt = max(-14.0, min(14.0, self.vx * 0.020))
            if self.clung_edge == "top" or dock_open:
                target_tilt *= 0.25
            self.tilt += (target_tilt - self.tilt) * min(1.0, dt * 8.0)

        self._step_particles(dt)
        self.weather_fx.step(
            dt,
            self.weather.effective_condition(),
            self.scale,
            self.hat_clearance,
            is_night=self.weather.is_night(),
        )
        if int((self.time_elapsed - dt) / 60.0) != int(self.time_elapsed / 60.0):
            self.weather.refresh_due_async()

        alive_waves: list[WaveRing] = []
        for w in self.waves:
            w.life -= dt
            if w.life > 0:
                prog = 1.0 - (w.life / w.max_life)
                w.radius = self.BASE_RADIUS + (w.max_radius - self.BASE_RADIUS) * (1.0 - (1.0 - prog) ** 2.2)
                alive_waves.append(w)
        self.waves = alive_waves

    def _clamp_bounds_soft(self, bounds: ScreenBounds) -> None:
        r = self.radius
        hat_top = self.hat_clearance * 0.75 * self.scale
        self.x = max(bounds.left + r + 10.0, min(bounds.right - r - 10.0, self.x))
        self.y = max(bounds.top + r + hat_top + 10.0, min(bounds.bottom - r - 10.0, self.y))
        self.near_top_edge = (self.y - bounds.top) < (125.0 + self.hat_clearance) * self.scale
        self.near_bottom_edge = (bounds.bottom - self.y) < 125.0 * self.scale

    def _step_motion(
        self,
        dt: float,
        bounds: ScreenBounds,
        cursor_x: float,
        cursor_y: float,
    ) -> None:
        r = self.radius
        hat_top = self.hat_clearance * 0.75 * self.scale
        min_x = bounds.left + r + 10.0
        max_x = bounds.right - r - 10.0
        min_y = bounds.top + r + hat_top + 10.0
        max_y = bounds.bottom - r - 10.0

        if self.orbit_cursor:
            self.clung_edge = None
            dx = cursor_x - self.x
            dy = cursor_y - self.y
            dist = max(1.0, math.hypot(dx, dy))
            desired_r = 128.0 * self.scale
            radial_err = dist - desired_r
            nx, ny = dx / dist, dy / dist
            tx, ty = -ny, nx
            self.vx += (nx * radial_err * 3.6 + tx * 195.0) * dt
            self.vy += (ny * radial_err * 3.6 + ty * 195.0) * dt
            damp = math.exp(-1.9 * dt)
            self.vx *= damp
            self.vy *= damp
        else:
            if self.gravity_mode == GravityMode.ZERO_G:
                if self.clung_edge is not None:
                    self.cling_timer -= dt
                    if self.clung_edge in ("top", "bottom"):
                        self.vx += math.sin(self.time_elapsed * 1.2) * 24.0 * dt
                        self.vx *= math.exp(-1.6 * dt)
                        self.vy = 0.0
                    else:
                        self.vy += math.cos(self.time_elapsed * 1.2) * 24.0 * dt
                        self.vy *= math.exp(-1.6 * dt)
                        self.vx = 0.0

                    if self.cling_timer <= 0:
                        push = 82.0
                        if self.clung_edge == "top":
                            self.vy = push
                        elif self.clung_edge == "bottom":
                            self.vy = -push
                        elif self.clung_edge == "left":
                            self.vx = push
                        elif self.clung_edge == "right":
                            self.vx = -push
                        self.clung_edge = None
                else:
                    t = self.time_elapsed
                    drift_ax = math.sin(t * 0.65) * 20.0 + math.cos(t * 1.15) * 10.0
                    drift_ay = math.cos(t * 0.55) * 18.0 + math.sin(t * 1.05) * 9.0
                    self.vx += drift_ax * dt
                    self.vy += drift_ay * dt
                    speed = math.hypot(self.vx, self.vy)
                    drag_rate = 0.36 if speed > 110.0 else 0.14
                    damp = math.exp(-drag_rate * dt)
                    self.vx *= damp
                    self.vy *= damp

            elif self.gravity_mode == GravityMode.ANTI_G:
                self.vy -= 920.0 * dt
                self.vx *= math.exp(-0.30 * dt)
                if self.clung_edge == "top":
                    self.vx += math.sin(self.time_elapsed * 1.6) * 42.0 * dt
                    self.vx *= math.exp(-1.3 * dt)
                    self.hop_timer -= dt
                    if self.hop_timer <= 0:
                        self.hop_timer = random.uniform(3.8, 7.2)
                        self.clung_edge = None
                        self.vy = random.uniform(210.0, 310.0)
                        self.vx += random.uniform(-120.0, 120.0)

            elif self.gravity_mode == GravityMode.NORMAL_G:
                self.vy += 960.0 * dt
                self.vx *= math.exp(-0.32 * dt)
                if self.clung_edge == "bottom":
                    self.vx *= math.exp(-2.4 * dt)
                    self.hop_timer -= dt
                    if self.hop_timer <= 0:
                        self.hop_timer = random.uniform(3.5, 6.8)
                        self.clung_edge = None
                        self.vy = -random.uniform(240.0, 360.0)
                        self.vx += random.uniform(-130.0, 130.0)

        self.x += self.vx * dt
        self.y += self.vy * dt

        restitution = 0.84 if self.gravity_mode == GravityMode.ZERO_G else 0.58

        if self.x < min_x:
            self.x = min_x
            self._handle_edge_hit("left", abs(self.vx), restitution)
        elif self.x > max_x:
            self.x = max_x
            self._handle_edge_hit("right", abs(self.vx), restitution)

        if self.y < min_y:
            self.y = min_y
            self._handle_edge_hit("top", abs(self.vy), restitution)
        elif self.y > max_y:
            self.y = max_y
            self._handle_edge_hit("bottom", abs(self.vy), restitution)

        self.near_top_edge = (self.y - bounds.top) < (125.0 + self.hat_clearance) * self.scale
        self.near_bottom_edge = (bounds.bottom - self.y) < 125.0 * self.scale

    def _handle_edge_hit(self, edge: str, impact: float, restitution: float) -> None:
        is_horiz = edge in ("left", "right")

        if self.edge_cling and not self.orbit_cursor:
            if self.gravity_mode == GravityMode.ANTI_G and edge == "top" and impact < 145.0:
                self.vy = 0.0
                self.clung_edge = "top"
                return
            if self.gravity_mode == GravityMode.NORMAL_G and edge == "bottom" and impact < 145.0:
                self.vy = 0.0
                self.clung_edge = "bottom"
                return
            if self.gravity_mode == GravityMode.ZERO_G and 10.0 < impact < 85.0:
                if is_horiz:
                    self.vx = 0.0
                else:
                    self.vy = 0.0
                self.clung_edge = edge
                self.cling_timer = random.uniform(2.8, 5.2)
                return

        if is_horiz:
            self.vx = (abs(self.vx) if edge == "left" else -abs(self.vx)) * restitution
        else:
            self.vy = (abs(self.vy) if edge == "top" else -abs(self.vy)) * restitution

        if impact > 110.0:
            recoil = min(0.14, impact / 3200.0)
            if is_horiz:
                self.sx = 1.0 - recoil
                self.sy = 1.0 + recoil * 0.7
                ox = -self.radius if edge == "left" else self.radius
                oy = 0.0
            else:
                self.sx = 1.0 + recoil * 0.7
                self.sy = 1.0 - recoil
                ox = 0.0
                oy = -self.radius if edge == "top" else self.radius

            self.emit_burst(min(10, max(3, int(impact / 120))), speed_min=45, speed_max=140, ox=ox, oy=oy)

        if impact > 620.0:
            b_mood, b_line = self.life.on_hard_bounce(self.lang)
            self.set_mood(b_mood, 2.5)
            self.show_bubble(b_line, duration=3.2)

    def _step_particles(self, dt: float) -> None:
        speed = math.hypot(self.vx, self.vy)
        emit_rate = 0.0
        if speed > 280.0:
            emit_rate = min(24.0, speed * 0.030)
        elif self.gravity_mode == GravityMode.ANTI_G:
            emit_rate = 5.5

        self._trail_accum += emit_rate * dt
        while self._trail_accum >= 1.0:
            self._trail_accum -= 1.0
            if len(self.particles) < 36:
                if self.gravity_mode == GravityMode.ANTI_G and speed < 260.0:
                    px = self.x + random.uniform(-16, 16) * self.scale
                    py = self.y + self.radius * 0.92
                    pvx = random.uniform(-12, 12)
                    pvy = random.uniform(30, 72)
                else:
                    px = self.x + random.uniform(-14, 14) * self.scale
                    py = self.y + random.uniform(-14, 14) * self.scale
                    pvx = -self.vx * 0.06 + random.uniform(-14, 14)
                    pvy = -self.vy * 0.06 + random.uniform(-14, 14)

                max_life = random.uniform(0.32, 0.65)
                self.particles.append(
                    Particle(
                        x=px,
                        y=py,
                        vx=pvx,
                        vy=pvy,
                        life=max_life,
                        max_life=max_life,
                        size=random.uniform(1.6, 3.2) * self.scale,
                        accent=(random.random() < 0.35),
                    )
                )

        alive: list[Particle] = []
        for p in self.particles:
            p.life -= dt
            if p.life > 0:
                p.x += p.vx * dt
                p.y += p.vy * dt
                p.vx *= math.exp(-2.6 * dt)
                p.vy *= math.exp(-2.6 * dt)
                alive.append(p)
        self.particles = alive
