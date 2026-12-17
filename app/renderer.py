"""Original Orbit Companion squircle-pod QPainter renderer & floating glass dock (PySide6)."""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QConicalGradient,
    QFont,
    QFontMetrics,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QRadialGradient,
)

from hats import draw_hat_back, draw_hat_front, draw_hat_shadow, hat_top_clearance
from i18n import tr
from physics import PetPhysics
from themes import GravityMode, ShellFinish
from weather import draw_weather_back, draw_weather_front, weather_top_clearance

POD_CY_RATIO = 0.58


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


@dataclass
class DockButton:
    key: str
    label: str
    tooltip: str
    rect: QRectF
    active: bool = False
    danger: bool = False


class OrbitRenderer:
    """Renders the original chamfered squircle Orbit pod, 2.5D OLED screen, toast, and quick dock."""

    def __init__(self) -> None:
        self.last_dock_buttons: list[DockButton] = []
        self.last_dock_rect: QRectF = QRectF()
        self.last_bubble_rect: QRectF = QRectF()

    def _effective_oled_colors(self, pet: PetPhysics, finish: ShellFinish) -> tuple[str, str]:
        if pet.agy_sync_enabled and pet.agy_state in ("warning", "error"):
            return "#FEF3C7", "#F59E0B"
        if pet.active_reminder == "water":
            return "#E0F7FF", "#06B6D4"
        if pet.active_reminder == "stand":
            return "#DCFCE7", "#10B981"
        if pet.mood == "annoyed":
            return "#FFE4E6", "#FB7185"
        if pet.mood == "shy":
            return "#FCE7F3", "#F472B6"
        return finish.oled_core, finish.oled_glow

    def render(
        self,
        painter: QPainter,
        width: int,
        height: int,
        pet: PetPhysics,
        finish: ShellFinish,
        dock_progress: float = 0.0,
        hovered_btn: str | None = None,
        bubble_hovered: bool = False,
    ) -> None:
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        painter.setRenderHint(QPainter.RenderHint.TextAntialiasing, True)

        cx = width * 0.5
        cy = height * POD_CY_RATIO
        scale = pet.scale

        bob_amp = 2.8 if pet.gravity_mode == GravityMode.ZERO_G else 1.4
        if pet.dragging or dock_progress > 0.2:
            bob_amp *= 0.35
        bob = math.sin(pet.breath_phase) * bob_amp * scale
        body_cx = cx
        body_cy = cy + bob

        # 1. Subtle global-space magnetic motes
        self._draw_particles(painter, body_cx, body_cy, pet, finish)

        # 2. Telemetry ripple waves
        self._draw_waves(painter, body_cx, body_cy, pet, finish)

        # 3. Grounded ambient shadow + floating maglev telemetry bar
        self._draw_maglev_aura(painter, body_cx, body_cy, pet, finish)

        # 3.5 Ambient weather background layer (sunbeams, clouds, lightning, fog, rear drops/snow)
        hat_clear = hat_top_clearance(pet.hat_key)
        draw_weather_back(painter, body_cx, body_cy, pet.weather_fx, scale, hat_clearance=hat_clear)

        # 4. Original Chamfered Squircle Orbit Pod + 2.5D Turning OLED Display + 3-Layer 3D Hat
        has_hat = bool(pet.hat_key and pet.hat_key != "none")
        painter.save()
        painter.translate(body_cx, body_cy)
        painter.rotate(pet.tilt)
        painter.scale(pet.sx, pet.sy)
        if has_hat:
            draw_hat_back(painter, pet.hat_key, pet, scale)
        self._draw_orbit_pod(painter, pet, finish, scale)
        if has_hat:
            draw_hat_front(painter, pet.hat_key, pet, finish, scale)
        painter.restore()

        # 4.5 Ambient weather foreground layer (raindrops, crown splashes, snowflakes, leaves)
        draw_weather_front(painter, body_cx, body_cy, pet.weather_fx, scale, hat_clearance=hat_clear)

        # 5. Top Speech Bubble (auto-wraps cleanly, automatically clears active hat & overhead weather sky)
        toast_below = pet.near_top_edge and dock_progress < 0.05
        wx_clear = weather_top_clearance(pet.weather_fx.condition)
        toast_anchor_y = (
            (body_cy + 58.0 * scale) if toast_below else (body_cy - (54.0 + hat_clear + wx_clear) * scale)
        )
        self._draw_toast(
            painter, cx, toast_anchor_y, width, pet, finish, below=toast_below, max_h=height, hovered=bubble_hovered
        )

        # 6. Floating Frosted-Glass Quick Bar
        if dock_progress > 0.02:
            dock_above = pet.near_bottom_edge and not pet.near_top_edge
            self._draw_quick_dock(
                painter,
                cx,
                body_cy,
                width,
                height,
                pet,
                finish,
                dock_progress,
                hovered_btn,
                above=dock_above,
            )
        else:
            self.last_dock_buttons = []
            self.last_dock_rect = QRectF()

    def _draw_particles(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        pet: PetPhysics,
        finish: ShellFinish,
    ) -> None:
        core_hex, glow_hex = self._effective_oled_colors(pet, finish)
        for p in pet.particles:
            lx = cx + (p.x - pet.x)
            ly = cy + (p.y - pet.y)
            ratio = max(0.0, min(1.0, p.life / p.max_life))
            alpha = int(200 * (ratio ** 1.3))
            if alpha <= 4:
                continue
            hex_col = core_hex if p.accent else glow_hex
            r = p.size * (0.5 + 0.5 * ratio)
            grad = QRadialGradient(QPointF(lx, ly), r * 2.1)
            grad.setColorAt(0.0, _c(hex_col, alpha))
            grad.setColorAt(0.5, _c(glow_hex, int(alpha * 0.45)))
            grad.setColorAt(1.0, _c(glow_hex, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(grad))
            painter.drawEllipse(QPointF(lx, ly), r * 2.1, r * 2.1)

    def _draw_waves(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        pet: PetPhysics,
        finish: ShellFinish,
    ) -> None:
        _, glow_hex = self._effective_oled_colors(pet, finish)
        for w in pet.waves:
            ratio = max(0.0, min(1.0, w.life / w.max_life))
            alpha = int(175 * (ratio ** 1.1))
            r = w.radius * pet.scale
            pen = QPen(_c(glow_hex, alpha), max(1.0, 2.5 * ratio))
            painter.setPen(pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawEllipse(QPointF(cx, cy), r, r)

    def _draw_maglev_aura(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        pet: PetPhysics,
        finish: ShellFinish,
    ) -> None:
        scale = pet.scale
        r = 44.0 * scale

        # Soft grounded shadow
        shadow_grad = QRadialGradient(QPointF(cx, cy + 6.0 * scale), r * 1.32)
        shadow_grad.setColorAt(0.0, QColor(0, 0, 0, 78))
        shadow_grad.setColorAt(0.70, QColor(0, 0, 0, 30))
        shadow_grad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(shadow_grad))
        painter.drawEllipse(QPointF(cx, cy + 6.0 * scale), r * 1.32, r * 1.18)

        # Ambient breathing halo
        core_hex, glow_hex = self._effective_oled_colors(pet, finish)
        glow_alpha = int(40 + 48 * pet.hover_glow + 14 * math.sin(pet.breath_phase))
        aura_r = r * (1.28 + 0.06 * pet.hover_glow)
        aura = QRadialGradient(QPointF(cx, cy), aura_r)
        aura.setColorAt(0.55, _c(glow_hex, glow_alpha))
        aura.setColorAt(0.84, _c(glow_hex, int(glow_alpha * 0.25)))
        aura.setColorAt(1.0, _c(glow_hex, 0))
        painter.setBrush(QBrush(aura))
        painter.drawEllipse(QPointF(cx, cy), aura_r, aura_r)

        # In -G Anti-Gravity mode: sleek curved magnetic levitation arc beneath the sphere
        if pet.gravity_mode == GravityMode.ANTI_G:
            pulse = 0.72 + 0.28 * math.sin(pet.breath_phase * 2.2)
            arc_y = cy + r + 8.5 * scale
            arc_rx = 22.0 * scale
            arc_ry = 5.5 * scale

            pool = QRadialGradient(QPointF(cx, arc_y), arc_rx * 1.3)
            pool.setColorAt(0.0, _c(glow_hex, int(115 * pulse)))
            pool.setColorAt(1.0, _c(glow_hex, 0))
            painter.setBrush(QBrush(pool))
            painter.drawEllipse(QPointF(cx, arc_y), arc_rx * 1.3, arc_ry * 1.9)

            arc_pen = QPen(_c(core_hex, int(210 * pulse)), 1.8 * scale)
            arc_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            painter.drawArc(
                QRectF(cx - arc_rx, arc_y - arc_ry, arc_rx * 2.0, arc_ry * 2.0),
                200 * 16,
                140 * 16,
            )

    def _draw_orbit_pod(
        self,
        painter: QPainter,
        pet: PetPhysics,
        finish: ShellFinish,
        scale: float,
    ) -> None:
        """Draws the classic circular metallic Orbit sphere with 2.5D turning circular OLED screen."""
        r = 44.0 * scale

        # 1. Precision 3D brushed metallic / ceramic circular sphere shell
        shell_grad = QRadialGradient(QPointF(-r * 0.32, -r * 0.36), r * 1.48)
        shell_grad.setColorAt(0.0, _c(finish.shell_highlight, 255))
        shell_grad.setColorAt(0.46, _c(finish.shell_mid, 255))
        shell_grad.setColorAt(0.86, _c(finish.shell_shadow, 255))
        shell_grad.setColorAt(1.0, _c(finish.shell_rim, 255))

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(shell_grad))
        painter.drawEllipse(QPointF(0, 0), r, r)

        # Studio metallic rim sheen
        rim_grad = QLinearGradient(-r, -r, r, r)
        rim_grad.setColorAt(0.0, _c(finish.shell_border, 175))
        rim_grad.setColorAt(0.45, _c(finish.shell_border, 40))
        rim_grad.setColorAt(1.0, QColor(0, 0, 0, 85))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(QBrush(rim_grad), 1.4 * scale))
        painter.drawEllipse(QPointF(0, 0), r - 0.7 * scale, r - 0.7 * scale)

        # 2. 2.5D Parallax Curved Circular OLED Screen clipped cleanly inside the sphere
        painter.save()
        sphere_clip = QPainterPath()
        sphere_clip.addEllipse(QPointF(0, 0), r - 3.6 * scale, r - 3.6 * scale)
        painter.setClipPath(sphere_clip)

        tx = pet.turn_x
        ty = pet.turn_y
        face_cx = tx * 9.5 * scale
        face_cy = ty * 7.5 * scale
        face_rx = 34.8 * scale * (1.0 - 0.13 * (tx * tx))
        face_ry = 34.8 * scale * (1.0 - 0.13 * (ty * ty))

        # Recessed dark machined bezel ring
        bezel_grad = QLinearGradient(face_cx - face_rx, face_cy - face_ry, face_cx + face_rx, face_cy + face_ry)
        bezel_grad.setColorAt(0.0, QColor(0, 0, 0, 155))
        bezel_grad.setColorAt(1.0, QColor(255, 255, 255, 85))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bezel_grad))
        painter.drawEllipse(QPointF(face_cx, face_cy), face_rx + 1.8 * scale, face_ry + 1.8 * scale)

        # Pitch-black curved OLED display surface
        oled_grad = QRadialGradient(
            QPointF(face_cx - face_rx * 0.22, face_cy - face_ry * 0.28),
            max(face_rx, face_ry) * 1.25,
        )
        oled_grad.setColorAt(0.0, _c(finish.oled_center, 255))
        oled_grad.setColorAt(0.68, _c(finish.oled_edge, 255))
        oled_grad.setColorAt(1.0, QColor(2, 4, 8, 255))
        painter.setBrush(QBrush(oled_grad))
        painter.drawEllipse(QPointF(face_cx, face_cy), face_rx, face_ry)

        # Intersect clip with OLED glass
        oled_clip = QPainterPath()
        oled_clip.addEllipse(QPointF(face_cx, face_cy), face_rx - 1.0 * scale, face_ry - 1.0 * scale)
        painter.setClipPath(oled_clip, Qt.ClipOperation.IntersectClip)

        # Inner OLED rim glow + rotating Antigravity live-work progress arc
        core_hex, glow_hex = self._effective_oled_colors(pet, finish)
        inner_rim_alpha = int(38 + 55 * pet.hover_glow)
        painter.setPen(QPen(_c(glow_hex, inner_rim_alpha), 1.4 * scale))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(face_cx, face_cy), face_rx - 1.2 * scale, face_ry - 1.2 * scale)

        if pet.is_agy_busy or pet.active_reminder is not None:
            arc_rect = QRectF(
                face_cx - (face_rx - 2.4 * scale),
                face_cy - (face_ry - 2.4 * scale),
                (face_rx - 2.4 * scale) * 2.0,
                (face_ry - 2.4 * scale) * 2.0,
            )
            if pet.active_reminder is not None and pet.reminder_phase == "countdown":
                # Smooth depleting circular 30-second countdown progress ring!
                frac = max(0.0, min(1.0, pet.reminder_countdown_left / max(1.0, pet.reminder_countdown_total)))
                # Subtle track ring
                painter.setPen(QPen(_c(glow_hex, 55), 2.4 * scale))
                painter.drawEllipse(arc_rect)
                # Glowing remaining-time arc starting from 12 o'clock (90 deg) clockwise
                span = int(round(-360.0 * frac * 16.0))
                bloom_p = QPen(_c(glow_hex, 130), 4.6 * scale)
                bloom_p.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(bloom_p)
                painter.drawArc(arc_rect, 90 * 16, span)
                core_p = QPen(_c(core_hex, 255), 2.2 * scale)
                core_p.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(core_p)
                painter.drawArc(arc_rect, 90 * 16, span)
            elif pet.active_reminder is not None or pet.agy_state == "waiting":
                pulse = 0.48 + 0.52 * (0.5 + 0.5 * math.sin(pet.agy_dot_phase))
                painter.setPen(QPen(_c(glow_hex, int(205 * pulse)), 2.2 * scale))
                painter.drawEllipse(arc_rect)
            else:
                start_deg = int((-math.degrees(pet.agy_spin_phase)) % 360)
                span_deg = 115
                bloom_arc = QPen(_c(glow_hex, 110), 4.2 * scale)
                bloom_arc.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(bloom_arc)
                painter.drawArc(arc_rect, start_deg * 16, span_deg * 16)
                core_arc = QPen(_c(core_hex, 245), 1.9 * scale)
                core_arc.setCapStyle(Qt.PenCapStyle.RoundCap)
                painter.setPen(core_arc)
                painter.drawArc(arc_rect, start_deg * 16, span_deg * 16)

        # 3. Expressive Minimalist OLED Face
        expr_cx = face_cx + tx * 3.2 * scale
        expr_cy = face_cy + ty * 2.4 * scale
        self._draw_oled_expression(painter, expr_cx, expr_cy, pet, finish, scale)

        # Delicate curved top crystal glass sheen
        glass_grad = QLinearGradient(face_cx, face_cy - face_ry, face_cx, face_cy - face_ry * 0.1)
        glass_grad.setColorAt(0.0, QColor(255, 255, 255, 36))
        glass_grad.setColorAt(0.55, QColor(255, 255, 255, 10))
        glass_grad.setColorAt(1.0, QColor(255, 255, 255, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(glass_grad))
        painter.drawEllipse(
            QPointF(face_cx - face_rx * 0.08, face_cy - face_ry * 0.56),
            face_rx * 0.74,
            face_ry * 0.34,
        )

        painter.restore()

        # 4. Curved ambient-occlusion shadow cast by the active hat strictly onto Orbi's 3D sphere
        if pet.hat_key and pet.hat_key != "none":
            painter.save()
            outer_clip = QPainterPath()
            outer_clip.addEllipse(QPointF(0, 0), r, r)
            painter.setClipPath(outer_clip)
            draw_hat_shadow(painter, pet.hat_key, pet, scale)
            painter.restore()

    def _draw_oled_path(
        self,
        painter: QPainter,
        path: QPainterPath,
        width: float,
        finish: ShellFinish,
        glow_color: str | None = None,
        core_color: str | None = None,
    ) -> None:
        g_hex = glow_color or finish.oled_glow
        c_hex = core_color or finish.oled_core

        bloom_pen = QPen(_c(g_hex, 72), width * 2.35)
        bloom_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        bloom_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(bloom_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(path)

        mid_pen = QPen(_c(g_hex, 155), width * 1.45)
        mid_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        mid_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(mid_pen)
        painter.drawPath(path)

        core_pen = QPen(_c(c_hex, 255), width)
        core_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        core_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(core_pen)
        painter.drawPath(path)

    def _draw_oled_pill_eye(
        self,
        painter: QPainter,
        x: float,
        y: float,
        w: float,
        h: float,
        finish: ShellFinish,
    ) -> None:
        bloom = QRadialGradient(QPointF(x, y), max(w, h) * 1.35)
        bloom.setColorAt(0.0, _c(finish.oled_glow, 130))
        bloom.setColorAt(0.55, _c(finish.oled_glow, 48))
        bloom.setColorAt(1.0, _c(finish.oled_glow, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(bloom))
        painter.drawEllipse(QPointF(x, y), w * 1.45, h * 1.35)

        rect = QRectF(x - w * 0.5, y - h * 0.5, w, h)
        rad = min(w, h) * 0.5
        painter.setBrush(_c(finish.oled_glow, 220))
        painter.drawRoundedRect(rect.adjusted(-0.8, -0.8, 0.8, 0.8), rad + 0.8, rad + 0.8)
        painter.setBrush(_c(finish.oled_core, 255))
        painter.drawRoundedRect(rect, rad, rad)

    def _draw_oled_expression(
        self,
        painter: QPainter,
        cx: float,
        cy: float,
        pet: PetPhysics,
        finish: ShellFinish,
        scale: float,
    ) -> None:
        eye_sep = 12.6 * scale
        eye_y = cy - 1.2 * scale

        blink_close = 0.0
        if pet.blink_progress > 0:
            blink_close = 1.0 - abs(1.0 - pet.blink_progress)

        mood = pet.mood
        core_hex, glow_hex = self._effective_oled_colors(pet, finish)

        # Health reminder OLED animations (Stage 1: alert icon; Stage 2: crisp 30s countdown digits!)
        if pet.active_reminder is not None and pet.reminder_phase == "countdown" and mood not in ("grabbed", "dizzy"):
            sec_num = max(1, int(math.ceil(pet.reminder_countdown_left)))
            num_text = str(sec_num)

            # Soft radial bloom behind countdown digits
            glow_bg = QRadialGradient(QPointF(cx, cy), 22.0 * scale)
            glow_bg.setColorAt(0.0, _c(glow_hex, 85))
            glow_bg.setColorAt(1.0, _c(glow_hex, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(glow_bg))
            painter.drawEllipse(QPointF(cx, cy), 22.0 * scale, 22.0 * scale)

            # Bold luminous countdown number centered cleanly in OLED glass
            num_font = QFont("Segoe UI", max(10, int(round(17.5 * scale))))
            num_font.setWeight(QFont.Weight.Bold)
            painter.setFont(num_font)
            num_rect = QRectF(cx - 26.0 * scale, cy - 16.0 * scale, 52.0 * scale, 28.0 * scale)
            painter.setPen(_c(glow_hex, 170))
            painter.drawText(num_rect.translated(0, 0.8 * scale), Qt.AlignmentFlag.AlignCenter, num_text)
            painter.setPen(_c(core_hex, 255))
            painter.drawText(num_rect, Qt.AlignmentFlag.AlignCenter, num_text)

            # Tiny "SEC" micro-label below digits
            sub_font = QFont("Segoe UI", max(6, int(round(6.8 * scale))))
            sub_font.setWeight(QFont.Weight.DemiBold)
            painter.setFont(sub_font)
            sub_rect = QRectF(cx - 20.0 * scale, cy + 9.5 * scale, 40.0 * scale, 11.0 * scale)
            painter.setPen(_c(glow_hex, 215))
            painter.drawText(sub_rect, Qt.AlignmentFlag.AlignCenter, "SEC")
            return

        if pet.active_reminder == "water" and mood not in ("grabbed", "dizzy"):
            for side in (-1, 1):
                ex = cx + side * eye_sep
                arc = QPainterPath()
                arc.moveTo(ex - 4.8 * scale, eye_y - 1.2 * scale)
                arc.quadTo(ex, eye_y - 7.4 * scale, ex + 4.8 * scale, eye_y - 1.2 * scale)
                self._draw_oled_path(painter, arc, 2.4 * scale, finish, glow_color=glow_hex, core_color=core_hex)

            bob_d = math.sin(pet.agy_dot_phase * 1.2) * 1.6 * scale
            dx = cx
            dy = eye_y + 11.0 * scale + bob_d
            drop = QPainterPath()
            drop.moveTo(dx, dy - 6.0 * scale)
            drop.cubicTo(dx + 5.2 * scale, dy - 0.6 * scale, dx + 4.6 * scale, dy + 4.8 * scale, dx, dy + 4.8 * scale)
            drop.cubicTo(dx - 4.6 * scale, dy + 4.8 * scale, dx - 5.2 * scale, dy - 0.6 * scale, dx, dy - 6.0 * scale)
            bloom = QRadialGradient(QPointF(dx, dy), 9.0 * scale)
            bloom.setColorAt(0.0, _c(glow_hex, 150))
            bloom.setColorAt(1.0, _c(glow_hex, 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(bloom))
            painter.drawEllipse(QPointF(dx, dy), 9.0 * scale, 9.0 * scale)
            painter.setBrush(_c(core_hex, 250))
            painter.drawPath(drop)
            return

        if pet.active_reminder == "stand" and mood not in ("grabbed", "dizzy"):
            lift = math.sin(pet.agy_dot_phase * 1.4) * 2.0 * scale
            for side in (-1, 1):
                ex = cx + side * eye_sep
                arc = QPainterPath()
                arc.moveTo(ex - 5.0 * scale, eye_y - 1.0 * scale - lift * 0.4)
                arc.quadTo(ex, eye_y - 7.5 * scale - lift * 0.4, ex + 5.0 * scale, eye_y - 1.0 * scale - lift * 0.4)
                self._draw_oled_path(painter, arc, 2.5 * scale, finish, glow_color=glow_hex, core_color=core_hex)

            cy_c = eye_y + 11.8 * scale - lift
            chev = QPainterPath()
            chev.moveTo(cx - 5.2 * scale, cy_c + 1.0 * scale)
            chev.lineTo(cx, cy_c - 3.6 * scale)
            chev.lineTo(cx + 5.2 * scale, cy_c + 1.0 * scale)
            chev.moveTo(cx - 3.8 * scale, cy_c + 5.0 * scale)
            chev.lineTo(cx, cy_c + 1.2 * scale)
            chev.lineTo(cx + 3.8 * scale, cy_c + 5.0 * scale)
            self._draw_oled_path(painter, chev, 1.8 * scale, finish, glow_color=glow_hex, core_color=core_hex)
            return

        # Live Antigravity work-status OLED animations
        if pet.is_agy_busy and mood not in ("grabbed", "dizzy", "happy", "wink", "starry", "cool", "shy", "annoyed"):
            if pet.agy_state == "warning":
                for side in (-1, 1):
                    ex = cx + side * eye_sep
                    ring = QPainterPath()
                    ring.addEllipse(QPointF(ex, eye_y), 5.0 * scale, 5.6 * scale)
                    self._draw_oled_path(painter, ring, 2.3 * scale, finish, glow_color=glow_hex, core_color=core_hex)
                return

            if pet.agy_state == "thinking":
                gaze_x = math.sin(pet.agy_dot_phase * 0.45) * 2.2 * scale
                for side in (-1, 1):
                    ex = cx + side * eye_sep + gaze_x
                    self._draw_oled_pill_eye(painter, ex, eye_y - 2.0 * scale, 6.2 * scale, 9.2 * scale, finish)
                for idx in (-1, 0, 1):
                    dx = cx + idx * 6.8 * scale
                    wave = 0.5 + 0.5 * math.sin(pet.agy_dot_phase * 1.4 - idx * 0.85)
                    dy = eye_y + 11.8 * scale - wave * 2.2 * scale
                    dr = (1.5 + 0.85 * wave) * scale
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(_c(glow_hex, int(110 + 115 * wave)))
                    painter.drawEllipse(QPointF(dx, dy), dr * 1.7, dr * 1.7)
                    painter.setBrush(_c(core_hex, int(160 + 95 * wave)))
                    painter.drawEllipse(QPointF(dx, dy), dr, dr)
                return

            if pet.agy_state in ("coding", "reading", "running", "searching", "working"):
                scan_x = math.sin(pet.agy_dot_phase * 0.85) * 3.0 * scale
                for side in (-1, 1):
                    ex = cx + side * eye_sep + scan_x
                    rect = QRectF(ex - 3.6 * scale, eye_y - 4.2 * scale, 7.2 * scale, 8.6 * scale)
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(_c(glow_hex, 120))
                    painter.drawRoundedRect(rect.adjusted(-1.6, -1.6, 1.6, 1.6), 3.6 * scale, 3.6 * scale)
                    painter.setBrush(_c(core_hex, 255))
                    painter.drawRoundedRect(rect, 2.4 * scale, 2.4 * scale)

                bar_y = eye_y + 12.0 * scale
                for idx in (-1, 0, 1):
                    bx = cx + idx * 5.8 * scale
                    bh = (2.8 + 4.4 * (0.5 + 0.5 * math.sin(pet.agy_dot_phase * 1.9 + idx * 1.1))) * scale
                    brect = QRectF(bx - 1.2 * scale, bar_y - bh * 0.5, 2.4 * scale, bh)
                    painter.setBrush(_c(glow_hex, 175))
                    painter.drawRoundedRect(brect, 1.2 * scale, 1.2 * scale)
                return

        if mood == "happy":
            for side in (-1, 1):
                ex = cx + side * eye_sep
                arc = QPainterPath()
                arc.moveTo(ex - 5.4 * scale, eye_y + 1.6 * scale)
                arc.quadTo(ex, eye_y - 6.2 * scale, ex + 5.4 * scale, eye_y + 1.6 * scale)
                self._draw_oled_path(painter, arc, 2.7 * scale, finish)

                bx = cx + side * 18.8 * scale
                by = eye_y + 7.2 * scale
                blush = QRadialGradient(QPointF(bx, by), 4.6 * scale)
                blush.setColorAt(0.0, _c(finish.cheek_glow, 145))
                blush.setColorAt(1.0, _c(finish.cheek_glow, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(blush))
                painter.drawEllipse(QPointF(bx, by), 4.6 * scale, 3.0 * scale)

            smile = QPainterPath()
            smile.moveTo(cx - 4.2 * scale, eye_y + 9.2 * scale)
            smile.quadTo(cx, eye_y + 13.0 * scale, cx + 4.2 * scale, eye_y + 9.2 * scale)
            self._draw_oled_path(painter, smile, 1.8 * scale, finish)

        elif mood == "shy":
            # Bashful gently curved eyes + bright pulsing rosy cheeks
            for side in (-1, 1):
                ex = cx + side * eye_sep
                arc = QPainterPath()
                arc.moveTo(ex - 4.8 * scale, eye_y + 1.2 * scale)
                arc.quadTo(ex, eye_y - 4.6 * scale, ex + 4.8 * scale, eye_y + 1.2 * scale)
                self._draw_oled_path(painter, arc, 2.4 * scale, finish, glow_color=glow_hex, core_color=core_hex)

                # Prominent pulsing pink cheek glow
                pulse_c = 0.8 + 0.2 * math.sin(pet.agy_dot_phase * 1.6)
                bx = cx + side * 17.5 * scale
                by = eye_y + 7.2 * scale
                blush = QRadialGradient(QPointF(bx, by), 6.5 * scale)
                blush.setColorAt(0.0, _c("#FF6BA9", int(215 * pulse_c)))
                blush.setColorAt(1.0, _c("#FF6BA9", 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(blush))
                painter.drawEllipse(QPointF(bx, by), 6.5 * scale, 4.2 * scale)

            # Tiny shy wavy mouth
            wavy = QPainterPath()
            wavy.moveTo(cx - 3.6 * scale, eye_y + 9.2 * scale)
            wavy.quadTo(cx, eye_y + 11.4 * scale, cx + 3.6 * scale, eye_y + 9.2 * scale)
            self._draw_oled_path(painter, wavy, 1.6 * scale, finish, glow_color=glow_hex, core_color=core_hex)

        elif mood == "annoyed":
            # Cute pouty slanted brows (╲ ╱) over sharp glowing eyes
            for side in (-1, 1):
                ex = cx + side * eye_sep
                # Slanted brow
                brow = QPainterPath()
                if side == -1:
                    brow.moveTo(ex - 5.4 * scale, eye_y - 6.6 * scale)
                    brow.lineTo(ex + 4.6 * scale, eye_y - 2.6 * scale)
                else:
                    brow.moveTo(ex + 5.4 * scale, eye_y - 6.6 * scale)
                    brow.lineTo(ex - 4.6 * scale, eye_y - 2.6 * scale)
                self._draw_oled_path(painter, brow, 2.1 * scale, finish, glow_color=glow_hex, core_color=core_hex)

                # Focused glowing dot-pill eye below brow
                rect = QRectF(ex - 2.8 * scale, eye_y - 1.2 * scale, 5.6 * scale, 6.2 * scale)
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(_c(glow_hex, 130))
                painter.drawRoundedRect(rect.adjusted(-1.2, -1.2, 1.2, 1.2), 3.4 * scale, 3.4 * scale)
                painter.setBrush(_c(core_hex, 255))
                painter.drawRoundedRect(rect, 2.6 * scale, 2.6 * scale)

            # Cute grumpy inverted arc mouth
            pout = QPainterPath()
            pout.moveTo(cx - 3.8 * scale, eye_y + 11.6 * scale)
            pout.quadTo(cx, eye_y + 8.6 * scale, cx + 3.8 * scale, eye_y + 11.6 * scale)
            self._draw_oled_path(painter, pout, 1.7 * scale, finish, glow_color=glow_hex, core_color=core_hex)

        elif mood == "curious":
            # Asymmetric inquisitive eyes (one tall attentive pill, one playful smaller pill)
            self._draw_oled_pill_eye(painter, cx - eye_sep, eye_y - 1.0 * scale, 6.6 * scale, 13.0 * scale, finish)
            self._draw_oled_pill_eye(painter, cx + eye_sep, eye_y + 0.8 * scale, 6.0 * scale, 8.2 * scale, finish)

        elif mood == "wink":
            lx = cx - eye_sep
            arc = QPainterPath()
            arc.moveTo(lx - 5.2 * scale, eye_y + 1.5 * scale)
            arc.quadTo(lx, eye_y - 5.8 * scale, lx + 5.2 * scale, eye_y + 1.5 * scale)
            self._draw_oled_path(painter, arc, 2.7 * scale, finish)
            self._draw_oled_pill_eye(painter, cx + eye_sep, eye_y, 6.2 * scale, 11.2 * scale, finish)

            smile = QPainterPath()
            smile.moveTo(cx - 3.6 * scale, eye_y + 9.4 * scale)
            smile.quadTo(cx + 0.5 * scale, eye_y + 12.6 * scale, cx + 4.0 * scale, eye_y + 8.8 * scale)
            self._draw_oled_path(painter, smile, 1.8 * scale, finish)

        elif mood == "starry":
            for side in (-1, 1):
                ex = cx + side * eye_sep
                r_out = 6.8 * scale
                r_in = 2.0 * scale
                star = QPainterPath()
                star.moveTo(ex, eye_y - r_out)
                star.lineTo(ex + r_in, eye_y - r_in)
                star.lineTo(ex + r_out, eye_y)
                star.lineTo(ex + r_in, eye_y + r_in)
                star.lineTo(ex, eye_y + r_out)
                star.lineTo(ex - r_in, eye_y + r_in)
                star.lineTo(ex - r_out, eye_y)
                star.lineTo(ex - r_in, eye_y - r_in)
                star.closeSubpath()

                bloom = QRadialGradient(QPointF(ex, eye_y), r_out * 1.6)
                bloom.setColorAt(0.0, _c(finish.oled_glow, 145))
                bloom.setColorAt(1.0, _c(finish.oled_glow, 0))
                painter.setPen(Qt.PenStyle.NoPen)
                painter.setBrush(QBrush(bloom))
                painter.drawEllipse(QPointF(ex, eye_y), r_out * 1.6, r_out * 1.6)
                painter.setBrush(_c(finish.oled_core, 255))
                painter.drawPath(star)

        elif mood == "cool":
            bridge = QPainterPath()
            bridge.moveTo(cx - 3.6 * scale, eye_y - 1.2 * scale)
            bridge.lineTo(cx + 3.6 * scale, eye_y - 1.2 * scale)
            self._draw_oled_path(painter, bridge, 2.2 * scale, finish)

            for side in (-1, 1):
                ex = cx + side * (eye_sep - 0.5 * scale)
                lens = QRectF(ex - 8.2 * scale, eye_y - 4.8 * scale, 16.4 * scale, 9.8 * scale)
                painter.setPen(QPen(_c(finish.oled_glow, 185), 1.8 * scale))
                painter.setBrush(_c(finish.oled_accent, 75))
                painter.drawRoundedRect(lens, 3.2 * scale, 3.2 * scale)

                glint_off = ((pet.glint_phase % 1.4) - 0.7) * 14.0 * scale
                glint = QPainterPath()
                glint.moveTo(ex - 2.5 * scale + glint_off, eye_y - 3.4 * scale)
                glint.lineTo(ex - 6.0 * scale + glint_off, eye_y + 3.4 * scale)
                painter.save()
                lclip = QPainterPath()
                lclip.addRoundedRect(lens, 3.2 * scale, 3.2 * scale)
                painter.setClipPath(lclip, Qt.ClipOperation.IntersectClip)
                painter.setPen(QPen(_c(finish.oled_core, 220), 2.1 * scale))
                painter.drawPath(glint)
                painter.restore()

            smirk = QPainterPath()
            smirk.moveTo(cx - 3.2 * scale, eye_y + 10.0 * scale)
            smirk.quadTo(cx + 1.5 * scale, eye_y + 11.4 * scale, cx + 4.8 * scale, eye_y + 8.6 * scale)
            self._draw_oled_path(painter, smirk, 1.7 * scale, finish)

        elif mood == "grabbed":
            for side in (-1, 1):
                ex = cx + side * eye_sep
                ring = QPainterPath()
                ring.addEllipse(QPointF(ex, eye_y), 5.2 * scale, 6.0 * scale)
                self._draw_oled_path(painter, ring, 2.3 * scale, finish)

        elif mood == "dizzy":
            for side in (-1, 1):
                ex = cx + side * eye_sep
                spiral = QPainterPath()
                steps = 22
                for i in range(steps):
                    t = i / (steps - 1)
                    ang = t * math.tau * 1.55 + pet.dizzy_phase * side
                    sr = t * 5.6 * scale
                    px = ex + math.cos(ang) * sr
                    py = eye_y + math.sin(ang) * sr
                    if i == 0:
                        spiral.moveTo(px, py)
                    else:
                        spiral.lineTo(px, py)
                self._draw_oled_path(painter, spiral, 1.9 * scale, finish)

        elif mood == "sleepy":
            for side in (-1, 1):
                ex = cx + side * eye_sep
                arc = QPainterPath()
                arc.moveTo(ex - 5.0 * scale, eye_y)
                arc.quadTo(ex, eye_y + 3.8 * scale, ex + 5.0 * scale, eye_y)
                self._draw_oled_path(painter, arc, 2.2 * scale, finish)

            z_off = math.sin(pet.breath_phase) * 2.0 * scale
            zx = cx + 16.0 * scale
            zy = eye_y - 12.0 * scale + z_off
            zpath = QPainterPath()
            zpath.moveTo(zx - 2.6 * scale, zy - 2.6 * scale)
            zpath.lineTo(zx + 2.6 * scale, zy - 2.6 * scale)
            zpath.lineTo(zx - 2.6 * scale, zy + 2.6 * scale)
            zpath.lineTo(zx + 2.6 * scale, zy + 2.6 * scale)
            self._draw_oled_path(painter, zpath, 1.3 * scale, finish)

        else:
            for side in (-1, 1):
                ex = cx + side * eye_sep
                if blink_close > 0.78:
                    lid = QPainterPath()
                    lid.moveTo(ex - 4.6 * scale, eye_y + 0.5 * scale)
                    lid.lineTo(ex + 4.6 * scale, eye_y + 0.5 * scale)
                    self._draw_oled_path(painter, lid, 2.2 * scale, finish)
                else:
                    h = max(2.4, 12.2 * (1.0 - blink_close * 0.86)) * scale
                    w = 6.4 * scale
                    self._draw_oled_pill_eye(painter, ex, eye_y, w, h, finish)

    def _draw_toast(
        self,
        painter: QPainter,
        cx: float,
        anchor_y: float,
        canvas_w: int,
        pet: PetPhysics,
        finish: ShellFinish,
        below: bool = False,
        max_h: int = 312,
        hovered: bool = False,
    ) -> None:
        if pet.bubble_timer <= 0 or not pet.bubble_text:
            self.last_bubble_rect = QRectF()
            return

        elapsed = pet.bubble_max_timer - pet.bubble_timer
        fade_in = min(1.0, elapsed / 0.16)
        fade_out = min(1.0, pet.bubble_timer / 0.35)
        alpha_f = max(0.0, min(1.0, min(fade_in, fade_out)))
        if alpha_f <= 0.02:
            self.last_bubble_rect = QRectF()
            return

        shown_len = max(1, min(len(pet.bubble_text), int(math.ceil(pet.bubble_typed))))
        visible_text = pet.bubble_text[:shown_len]
        has_link = bool(pet.bubble_url)

        painter.save()
        painter.setOpacity(alpha_f)

        font = QFont("Microsoft YaHei UI", 9)
        font.setWeight(QFont.Weight.Medium)
        painter.setFont(font)
        fm = QFontMetrics(font)

        dot_space = 13
        link_space = 16 if has_link else 0
        pad_x = 12
        pad_y = 6
        max_text_w = max(120, canvas_w - 60 - link_space)
        bound = fm.boundingRect(
            QRectF(0, 0, max_text_w, 86).toRect(),
            int(Qt.AlignmentFlag.AlignLeft | Qt.TextFlag.TextWordWrap),
            pet.bubble_text,
        )
        tw = min(max_text_w, bound.width() + 4)
        th = max(fm.height(), bound.height())

        bw = tw + pad_x * 2 + dot_space + link_space
        bh = th + pad_y * 2
        bx = max(8.0, min(canvas_w - bw - 8.0, cx - bw * 0.5))
        if below:
            by = min(float(max_h - bh - 8), anchor_y + 4.0)
        else:
            by = max(6.0, anchor_y - bh - 6.0)

        rect = QRectF(bx, by, bw, bh)
        self.last_bubble_rect = rect
        corner_r = min(bh * 0.48, 16.0)
        dot_core, dot_glow_hex = self._effective_oled_colors(pet, finish)

        border_col = _c(dot_glow_hex, 185) if (has_link and hovered) else QColor(255, 255, 255, 44)
        bg_col = QColor(18, 25, 38, 242) if (has_link and hovered) else QColor(13, 17, 25, 236)
        painter.setBrush(bg_col)
        painter.setPen(QPen(border_col, 1.1 if (has_link and hovered) else 1.0))
        painter.drawRoundedRect(rect, corner_r, corner_r)

        tail = QPainterPath()
        if below:
            tail.moveTo(cx - 5.0, by)
            tail.lineTo(cx, by - 5.0)
            tail.lineTo(cx + 5.0, by)
        else:
            tail.moveTo(cx - 5.0, by + bh)
            tail.lineTo(cx, by + bh + 5.0)
            tail.lineTo(cx + 5.0, by + bh)
        tail.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(bg_col)
        painter.drawPath(tail)

        dot_x = bx + pad_x + 3.0
        dot_y = by + pad_y + fm.height() * 0.5
        dot_glow = QRadialGradient(QPointF(dot_x, dot_y), 5.5)
        dot_glow.setColorAt(0.0, _c(dot_glow_hex, 185))
        dot_glow.setColorAt(1.0, _c(dot_glow_hex, 0))
        painter.setBrush(QBrush(dot_glow))
        painter.drawEllipse(QPointF(dot_x, dot_y), 5.5, 5.5)
        painter.setBrush(_c(dot_core, 255))
        painter.drawEllipse(QPointF(dot_x, dot_y), 2.3, 2.3)

        text_rect = QRectF(bx + pad_x + dot_space, by + pad_y, tw + 2, th + 2)
        painter.setPen(QColor(240, 246, 255, 248))
        painter.drawText(
            text_rect,
            int(Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignTop | Qt.TextFlag.TextWordWrap),
            visible_text,
        )

        # Crisp external-link arrow (↗) on the right when the bubble opens a live article!
        if has_link:
            ax = bx + bw - pad_x - 4.0
            ay = by + pad_y + fm.height() * 0.5
            arrow_pen = QPen(_c(dot_core if hovered else dot_glow_hex, 235), 1.45)
            arrow_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
            arrow_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
            painter.setPen(arrow_pen)
            painter.setBrush(Qt.BrushStyle.NoBrush)
            ap = QPainterPath()
            ap.moveTo(ax - 3.5, ay + 3.5)
            ap.lineTo(ax + 3.2, ay - 3.2)
            ap.moveTo(ax - 1.2, ay - 3.2)
            ap.lineTo(ax + 3.2, ay - 3.2)
            ap.lineTo(ax + 3.2, ay + 1.2)
            painter.drawPath(ap)

        painter.restore()

    def _draw_quick_dock(
        self,
        painter: QPainter,
        cx: float,
        body_cy: float,
        width: int,
        height: int,
        pet: PetPhysics,
        finish: ShellFinish,
        progress: float,
        hovered_btn: str | None,
        above: bool = False,
    ) -> None:
        ease = 1.0 - (1.0 - progress) ** 3
        slide = (1.0 - ease) * (-8.0 if above else 8.0)

        lang = pet.lang
        items = [
            ("zero_g", "0G", tr(lang, "dock_zero_g"), pet.gravity_mode == GravityMode.ZERO_G, False),
            ("anti_g", "-G", tr(lang, "dock_anti_g"), pet.gravity_mode == GravityMode.ANTI_G, False),
            ("normal_g", "+G", tr(lang, "dock_normal_g"), pet.gravity_mode == GravityMode.NORMAL_G, False),
            ("settings", "S", tr(lang, "dock_settings"), False, False),
            ("launch", "L", tr(lang, "dock_launch"), False, False),
            ("quit", "X", tr(lang, "dock_quit"), False, True),
        ]

        btn_w = 30.0
        btn_h = 28.0
        gap = 3.0
        pad_x = 6.0
        pad_y = 5.0
        total_w = len(items) * btn_w + (len(items) - 1) * gap + pad_x * 2
        total_h = btn_h + pad_y * 2

        dock_x = max(6.0, min(width - total_w - 6.0, cx - total_w * 0.5))
        offset_y = 56.0 * pet.scale
        if above:
            dock_y = max(8.0, body_cy - offset_y - total_h + slide)
        else:
            dock_y = min(height - total_h - 8.0, body_cy + offset_y + slide)

        dock_rect = QRectF(dock_x, dock_y, total_w, total_h)
        self.last_dock_rect = dock_rect

        painter.save()
        painter.setOpacity(ease)

        painter.setBrush(QColor(13, 17, 25, 238))
        painter.setPen(QPen(QColor(255, 255, 255, 42), 1.0))
        painter.drawRoundedRect(dock_rect, total_h * 0.5, total_h * 0.5)

        font = QFont("Microsoft YaHei UI", 8)
        font.setWeight(QFont.Weight.DemiBold)
        painter.setFont(font)

        buttons: list[DockButton] = []
        cur_x = dock_x + pad_x
        cur_y = dock_y + pad_y

        for key, label, tooltip, active, danger in items:
            brect = QRectF(cur_x, cur_y, btn_w, btn_h)
            buttons.append(DockButton(key=key, label=label, tooltip=tooltip, rect=brect, active=active, danger=danger))
            is_hov = hovered_btn == key

            if active:
                painter.setPen(QPen(_c(finish.oled_glow, 180), 1.0))
                painter.setBrush(_c(finish.oled_glow, 52))
                painter.drawRoundedRect(brect, btn_h * 0.48, btn_h * 0.48)
                text_col = _c(finish.oled_core, 255)
            elif is_hov:
                if danger:
                    painter.setPen(QPen(QColor(248, 113, 113, 150), 1.0))
                    painter.setBrush(QColor(239, 68, 68, 65))
                    text_col = QColor(254, 202, 202, 255)
                else:
                    painter.setPen(Qt.PenStyle.NoPen)
                    painter.setBrush(QColor(255, 255, 255, 32))
                    text_col = QColor(255, 255, 255, 255)
                painter.drawRoundedRect(brect, btn_h * 0.48, btn_h * 0.48)
            else:
                text_col = QColor(195, 208, 228, 225) if not danger else QColor(215, 165, 170, 210)

            painter.setPen(text_col)
            if key in ("zero_g", "anti_g", "normal_g"):
                painter.drawText(brect, Qt.AlignmentFlag.AlignCenter, label)
            else:
                self._draw_dock_vector_icon(painter, brect.center(), key, text_col)
            cur_x += btn_w + gap

        self.last_dock_buttons = buttons
        painter.restore()

    def _draw_dock_vector_icon(
        self,
        painter: QPainter,
        center: QPointF,
        key: str,
        color: QColor,
    ) -> None:
        cx, cy = center.x(), center.y()
        pen = QPen(color, 1.5)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if key == "settings":
            # Crisp minimalist 6-tooth gear icon for Control Center
            painter.drawEllipse(QPointF(cx, cy), 4.0, 4.0)
            for i in range(6):
                ang = i * (math.tau / 6.0)
                painter.drawLine(
                    QPointF(cx + math.cos(ang) * 4.2, cy + math.sin(ang) * 4.2),
                    QPointF(cx + math.cos(ang) * 6.0, cy + math.sin(ang) * 6.0),
                )
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(color)
            painter.drawEllipse(QPointF(cx, cy), 1.5, 1.5)

        elif key == "launch":
            p = QPainterPath()
            p.moveTo(cx - 4.2, cy + 0.6)
            p.lineTo(cx, cy - 3.8)
            p.lineTo(cx + 4.2, cy + 0.6)
            p.moveTo(cx - 3.2, cy + 4.2)
            p.lineTo(cx, cy + 0.8)
            p.lineTo(cx + 3.2, cy + 4.2)
            painter.drawPath(p)

        elif key == "quit":
            d = 4.0
            painter.drawLine(QPointF(cx - d, cy - d), QPointF(cx + d, cy + d))
            painter.drawLine(QPointF(cx + d, cy - d), QPointF(cx - d, cy + d))
