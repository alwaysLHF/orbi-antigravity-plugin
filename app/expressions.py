"""Minimalist hollow-line OLED eye & 30-emotion expression engine for Orbit Companion (PySide6).

Designed around the iconic clean hollow-capsule outline (`0 0`) OLED aesthetic:
- Crisp uniform rounded vector strokes over pitch-black OLED glass (zero heavy neon smear)
- 30 distinct, animated emotions covering joy, playfulness, curiosity, surprise, and moody states
- Cached 2x retina mini-OLED QIcons for the Control Center Expression Gallery
"""

from __future__ import annotations

import math
from dataclasses import dataclass

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QColor,
    QIcon,
    QImage,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
)


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


@dataclass(frozen=True)
class EmotionSpec:
    key: str
    core_hex: str
    glow_hex: str


# 30 curated emotions grouped cleanly in 5 thematic rows of 6
EMOTIONS: dict[str, EmotionSpec] = {
    # Row 1: Everyday & Joy (1–6)
    "idle": EmotionSpec("idle", "#F3F5F9", "#CBD5E1"),
    "happy": EmotionSpec("happy", "#F5F7FA", "#E2E8F0"),
    "wink": EmotionSpec("wink", "#F5F7FA", "#E2E8F0"),
    "laugh": EmotionSpec("laugh", "#FEF3C7", "#FDE68A"),
    "starry": EmotionSpec("starry", "#FEF08A", "#FACC15"),
    "love": EmotionSpec("love", "#FBCFE8", "#F472B6"),
    # Row 2: Playful & Social (7–12)
    "shy": EmotionSpec("shy", "#FBCFE8", "#F472B6"),
    "kiss": EmotionSpec("kiss", "#FBCFE8", "#F472B6"),
    "smug": EmotionSpec("smug", "#F3F5F9", "#CBD5E1"),
    "mischief": EmotionSpec("mischief", "#DDD6FE", "#A78BFA"),
    "cool": EmotionSpec("cool", "#E0F2FE", "#7DD3FC"),
    "party": EmotionSpec("party", "#FEF08A", "#FBBF24"),
    # Row 3: Curious & Brainy (13–18)
    "curious": EmotionSpec("curious", "#F3F5F9", "#CBD5E1"),
    "thinking": EmotionSpec("thinking", "#E0F2FE", "#7DD3FC"),
    "idea": EmotionSpec("idea", "#FEF08A", "#FACC15"),
    "focus": EmotionSpec("focus", "#BAE6FD", "#38BDF8"),
    "skeptical": EmotionSpec("skeptical", "#F3F5F9", "#CBD5E1"),
    "music": EmotionSpec("music", "#D1FAE5", "#6EE7B7"),
    # Row 4: Surprised & Flustered (19–24)
    "surprised": EmotionSpec("surprised", "#F3F5F9", "#CBD5E1"),
    "grabbed": EmotionSpec("grabbed", "#FDE68A", "#F59E0B"),
    "dizzy": EmotionSpec("dizzy", "#E0E7FF", "#A5B4FC"),
    "sweat": EmotionSpec("sweat", "#F3F5F9", "#93C5FD"),
    "confused": EmotionSpec("confused", "#F3F5F9", "#CBD5E1"),
    "speechless": EmotionSpec("speechless", "#E2E8F0", "#94A3B8"),
    # Row 5: Moody, Tired & Intense (25–30)
    "annoyed": EmotionSpec("annoyed", "#FECDD3", "#FB7185"),
    "angry": EmotionSpec("angry", "#FDA4AF", "#F43F5E"),
    "sad": EmotionSpec("sad", "#DBEAFE", "#93C5FD"),
    "cry": EmotionSpec("cry", "#BAE6FD", "#38BDF8"),
    "sleepy": EmotionSpec("sleepy", "#E2E8F0", "#94A3B8"),
    "fire": EmotionSpec("fire", "#FED7AA", "#FB923C"),
}

EMOTION_ORDER: list[str] = list(EMOTIONS.keys())


def emotion_colors(mood: str) -> tuple[str, str]:
    spec = EMOTIONS.get(mood)
    if spec is None:
        return "#F3F5F9", "#CBD5E1"
    return spec.core_hex, spec.glow_hex


def draw_oled_stroke(
    painter: QPainter,
    path: QPainterPath,
    width: float,
    core_hex: str,
    glow_hex: str,
) -> None:
    """Draws a razor-sharp minimalist NOMI-style OLED vector stroke with ultra-subtle clean halo."""
    painter.setBrush(Qt.BrushStyle.NoBrush)

    halo = QPen(_c(glow_hex, 44), width * 1.95)
    halo.setCapStyle(Qt.PenCapStyle.RoundCap)
    halo.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(halo)
    painter.drawPath(path)

    core = QPen(_c(core_hex, 252), width)
    core.setCapStyle(Qt.PenCapStyle.RoundCap)
    core.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(core)
    painter.drawPath(path)


def draw_hollow_capsule_eye(
    painter: QPainter,
    x: float,
    y: float,
    w: float,
    h: float,
    stroke: float,
    core_hex: str,
    glow_hex: str,
    radius: float | None = None,
) -> None:
    """Draws the signature NOMI hollow vertical rounded-capsule outline eye (`0`)."""
    p = QPainterPath()
    r = (min(w, h) * 0.48) if radius is None else min(radius, min(w, h) * 0.5)
    p.addRoundedRect(QRectF(x - w * 0.5, y - h * 0.5, w, h), r, r)
    draw_oled_stroke(painter, p, stroke, core_hex, glow_hex)


def _heart_path(cx: float, cy: float, r: float) -> QPainterPath:
    """Clean symmetrical minimalist hollow heart outline."""
    p = QPainterPath()
    p.moveTo(cx, cy + r * 0.85)
    p.cubicTo(cx - r * 1.15, cy + r * 0.10, cx - r * 1.05, cy - r * 0.92, cx, cy - r * 0.32)
    p.cubicTo(cx + r * 1.05, cy - r * 0.92, cx + r * 1.15, cy + r * 0.10, cx, cy + r * 0.85)
    p.closeSubpath()
    return p


def _star4_path(cx: float, cy: float, r_out: float, r_in: float) -> QPainterPath:
    """Crisp hollow 4-point sparkle star outline."""
    p = QPainterPath()
    p.moveTo(cx, cy - r_out)
    p.quadTo(cx + r_in * 0.65, cy - r_in * 0.65, cx + r_out, cy)
    p.quadTo(cx + r_in * 0.65, cy + r_in * 0.65, cx, cy + r_out)
    p.quadTo(cx - r_in * 0.65, cy + r_in * 0.65, cx - r_out, cy)
    p.quadTo(cx - r_in * 0.65, cy - r_in * 0.65, cx, cy - r_out)
    p.closeSubpath()
    return p


def _draw_blush_lines(
    painter: QPainter,
    cx: float,
    eye_y: float,
    s: float,
    alpha: int = 215,
    color_hex: str = "#F9A8BC",
) -> None:
    """Minimalist diagonal OLED blush ticks (`///`) matching hollow-line style."""
    pen = QPen(_c(color_hex, alpha), 1.35 * s)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for side in (-1, 1):
        bx = cx + side * 17.5 * s
        by = eye_y + 7.2 * s
        for k in (-1, 0, 1):
            ox = bx + k * 2.5 * s
            painter.drawLine(QPointF(ox - 1.0 * s, by + 1.8 * s), QPointF(ox + 1.0 * s, by - 1.8 * s))


def draw_expression(
    painter: QPainter,
    cx: float,
    cy: float,
    mood: str,
    scale: float,
    blink_close: float = 0.0,
    phase: float = 0.0,
    dot_phase: float = 0.0,
    dizzy_phase: float = 0.0,
    glint_phase: float = 0.0,
    core_override: str | None = None,
    glow_override: str | None = None,
) -> None:
    """Renders any of the 30 minimalist hollow-line OLED expressions centered at (cx, cy)."""
    s = scale
    eye_sep = 12.2 * s
    eye_y = cy - 1.5 * s
    lw = 2.35 * s  # Signature uniform hollow-capsule stroke width!

    default_core, default_glow = emotion_colors(mood)
    c_hex = core_override or default_core
    g_hex = glow_override or default_glow

    # Helper for standard hollow capsule with natural smooth blinking
    def capsule(x: float, y: float, w: float = 9.0, h: float = 15.6, allow_blink: bool = True) -> None:
        if allow_blink and blink_close > 0.78:
            lid = QPainterPath()
            lid.moveTo(x - w * 0.52 * s, y + 0.4 * s)
            lid.lineTo(x + w * 0.52 * s, y + 0.4 * s)
            draw_oled_stroke(painter, lid, lw, c_hex, g_hex)
            return
        eh = (max(2.6, h * (1.0 - blink_close * 0.85)) if allow_blink else h) * s
        draw_hollow_capsule_eye(painter, x, y, w * s, eh, lw, c_hex, g_hex)

    # -------------------------------------------------------------------------
    # GROUP 1: EVERYDAY & JOY (1–6)
    # -------------------------------------------------------------------------
    if mood == "idle":
        for side in (-1, 1):
            capsule(cx + side * eye_sep, eye_y, 9.0, 15.6, allow_blink=True)

    elif mood == "happy":
        for side in (-1, 1):
            ex = cx + side * eye_sep
            arc = QPainterPath()
            arc.moveTo(ex - 5.4 * s, eye_y + 1.8 * s)
            arc.quadTo(ex, eye_y - 6.2 * s, ex + 5.4 * s, eye_y + 1.8 * s)
            draw_oled_stroke(painter, arc, lw * 1.05, c_hex, g_hex)
        _draw_blush_lines(painter, cx, eye_y, s, alpha=160)
        smile = QPainterPath()
        smile.moveTo(cx - 4.2 * s, eye_y + 9.4 * s)
        smile.quadTo(cx, eye_y + 13.0 * s, cx + 4.2 * s, eye_y + 9.4 * s)
        draw_oled_stroke(painter, smile, 1.8 * s, c_hex, g_hex)

    elif mood == "wink":
        lx = cx - eye_sep
        arc = QPainterPath()
        arc.moveTo(lx - 5.2 * s, eye_y + 1.4 * s)
        arc.quadTo(lx, eye_y - 5.6 * s, lx + 5.2 * s, eye_y + 1.4 * s)
        draw_oled_stroke(painter, arc, lw * 1.05, c_hex, g_hex)
        capsule(cx + eye_sep, eye_y, 9.0, 15.2, allow_blink=False)
        smile = QPainterPath()
        smile.moveTo(cx - 3.6 * s, eye_y + 9.8 * s)
        smile.quadTo(cx + 0.8 * s, eye_y + 13.2 * s, cx + 4.4 * s, eye_y + 9.0 * s)
        draw_oled_stroke(painter, smile, 1.8 * s, c_hex, g_hex)

    elif mood == "laugh":
        bob = abs(math.sin(dot_phase * 2.4)) * 1.4 * s
        # Joyful squeezed `> <` chevron eyes (pointing inward toward nose bridge)
        for side in (-1, 1):
            ex = cx + side * eye_sep
            chev = QPainterPath()
            chev.moveTo(ex + side * 4.4 * s, eye_y - 4.6 * s - bob)
            chev.lineTo(ex - side * 4.0 * s, eye_y - 0.4 * s - bob)
            chev.lineTo(ex + side * 4.4 * s, eye_y + 3.8 * s - bob)
            draw_oled_stroke(painter, chev, lw, c_hex, g_hex)
        # Wide hollow laughing D-mouth
        mouth = QPainterPath()
        mouth.moveTo(cx - 6.8 * s, eye_y + 7.2 * s - bob * 0.4)
        mouth.lineTo(cx + 6.8 * s, eye_y + 7.2 * s - bob * 0.4)
        mouth.quadTo(cx + 6.2 * s, eye_y + 15.8 * s - bob * 0.4, cx, eye_y + 15.8 * s - bob * 0.4)
        mouth.quadTo(cx - 6.2 * s, eye_y + 15.8 * s - bob * 0.4, cx - 6.8 * s, eye_y + 7.2 * s - bob * 0.4)
        mouth.closeSubpath()
        draw_oled_stroke(painter, mouth, 1.9 * s, c_hex, g_hex)

    elif mood == "starry":
        pulse = 1.0 + 0.10 * math.sin(dot_phase * 2.2)
        for side in (-1, 1):
            ex = cx + side * eye_sep
            star = _star4_path(ex, eye_y, 7.2 * s * pulse, 2.3 * s * pulse)
            draw_oled_stroke(painter, star, 2.0 * s, c_hex, g_hex)
        # Tiny twinkling cross sparkle above right
        tw = 0.65 + 0.35 * math.cos(dot_phase * 2.8)
        sx, sy = cx + 20.5 * s, eye_y - 10.5 * s
        sp = QPainterPath()
        sp.moveTo(sx - 2.6 * s * tw, sy)
        sp.lineTo(sx + 2.6 * s * tw, sy)
        sp.moveTo(sx, sy - 2.6 * s * tw)
        sp.lineTo(sx, sy + 2.6 * s * tw)
        draw_oled_stroke(painter, sp, 1.3 * s, c_hex, g_hex)

    elif mood == "love":
        beat = 1.0 + 0.12 * abs(math.sin(dot_phase * 2.0))
        for side in (-1, 1):
            ex = cx + side * eye_sep
            draw_oled_stroke(painter, _heart_path(ex, eye_y + 0.5 * s, 7.2 * s * beat), 2.1 * s, c_hex, g_hex)
        smile = QPainterPath()
        smile.moveTo(cx - 3.6 * s, eye_y + 10.2 * s)
        smile.quadTo(cx, eye_y + 13.0 * s, cx + 3.6 * s, eye_y + 10.2 * s)
        draw_oled_stroke(painter, smile, 1.7 * s, c_hex, g_hex)

    # -------------------------------------------------------------------------
    # GROUP 2: PLAYFUL & SOCIAL (7–12)
    # -------------------------------------------------------------------------
    elif mood == "shy":
        for side in (-1, 1):
            ex = cx + side * eye_sep
            arc = QPainterPath()
            arc.moveTo(ex - 4.8 * s, eye_y + 1.4 * s)
            arc.quadTo(ex, eye_y - 4.4 * s, ex + 4.8 * s, eye_y + 1.4 * s)
            draw_oled_stroke(painter, arc, lw, c_hex, g_hex)
        pulse_a = int(175 + 65 * (0.5 + 0.5 * math.sin(dot_phase * 1.8)))
        _draw_blush_lines(painter, cx, eye_y, s, alpha=pulse_a, color_hex="#F472B6")
        # Cute shy `ω` cat mouth
        w = QPainterPath()
        w.moveTo(cx - 5.2 * s, eye_y + 9.2 * s)
        w.quadTo(cx - 2.6 * s, eye_y + 12.6 * s, cx, eye_y + 9.6 * s)
        w.quadTo(cx + 2.6 * s, eye_y + 12.6 * s, cx + 5.2 * s, eye_y + 9.2 * s)
        draw_oled_stroke(painter, w, 1.65 * s, c_hex, g_hex)

    elif mood == "kiss":
        # Left gentle wink arc, right soft closed arc
        lx = cx - eye_sep
        larc = QPainterPath()
        larc.moveTo(lx - 4.8 * s, eye_y - 3.6 * s)
        larc.lineTo(lx + 4.0 * s, eye_y - 0.2 * s)
        larc.lineTo(lx - 4.8 * s, eye_y + 3.2 * s)
        draw_oled_stroke(painter, larc, lw * 0.95, c_hex, g_hex)

        rx = cx + eye_sep
        rarc = QPainterPath()
        rarc.moveTo(rx - 4.8 * s, eye_y + 1.2 * s)
        rarc.quadTo(rx, eye_y - 4.5 * s, rx + 4.8 * s, eye_y + 1.2 * s)
        draw_oled_stroke(painter, rarc, lw * 0.95, c_hex, g_hex)

        # Cute minimalist `3` kiss-pucker mouth
        m = QPainterPath()
        m.moveTo(cx - 1.5 * s, eye_y + 6.4 * s)
        m.quadTo(cx + 3.8 * s, eye_y + 7.2 * s, cx + 0.6 * s, eye_y + 9.4 * s)
        m.quadTo(cx + 4.2 * s, eye_y + 11.4 * s, cx - 1.5 * s, eye_y + 12.6 * s)
        draw_oled_stroke(painter, m, 1.7 * s, c_hex, g_hex)

        # Floating mini hollow heart drifting up-right
        drift = (dot_phase * 0.55) % 1.0
        hx = cx + (13.5 + drift * 7.5) * s
        hy = eye_y + (9.5 - drift * 14.0) * s
        draw_oled_stroke(painter, _heart_path(hx, hy, (3.4 + 0.8 * math.sin(drift * math.pi)) * s), 1.45 * s, "#FBCFE8", "#F472B6")

    elif mood == "smug":
        # Half-lidded flat-top hollow eyes looking coolly to the side
        for side in (-1, 1):
            ex = cx + side * eye_sep
            lid = QPainterPath()
            lid.moveTo(ex - 5.6 * s, eye_y - 2.6 * s)
            lid.lineTo(ex + 5.6 * s, eye_y - 2.6 * s)
            draw_oled_stroke(painter, lid, lw, c_hex, g_hex)

            lower = QPainterPath()
            lower.moveTo(ex - 4.4 * s, eye_y - 2.6 * s)
            lower.lineTo(ex - 4.4 * s, eye_y + 3.0 * s)
            lower.quadTo(ex - 4.4 * s, eye_y + 7.0 * s, ex, eye_y + 7.0 * s)
            lower.quadTo(ex + 4.4 * s, eye_y + 7.0 * s, ex + 4.4 * s, eye_y + 3.0 * s)
            lower.lineTo(ex + 4.4 * s, eye_y - 2.6 * s)
            draw_oled_stroke(painter, lower, lw * 0.92, c_hex, g_hex)
        smirk = QPainterPath()
        smirk.moveTo(cx - 3.0 * s, eye_y + 11.2 * s)
        smirk.quadTo(cx + 2.2 * s, eye_y + 12.0 * s, cx + 6.2 * s, eye_y + 8.6 * s)
        draw_oled_stroke(painter, smirk, 1.8 * s, c_hex, g_hex)

    elif mood == "mischief":
        # Angled sly crescent eyes + cheeky grin
        for side in (-1, 1):
            ex = cx + side * eye_sep
            eye = QPainterPath()
            eye.moveTo(ex - 5.0 * s, eye_y - (1.8 if side == -1 else -1.6) * s)
            eye.lineTo(ex + 5.0 * s, eye_y + (1.6 if side == -1 else -1.8) * s)
            eye.quadTo(ex + 3.5 * s, eye_y + 6.5 * s, ex, eye_y + 6.0 * s)
            eye.quadTo(ex - 3.5 * s, eye_y + 6.5 * s, ex - 5.0 * s, eye_y - (1.8 if side == -1 else -1.6) * s)
            eye.closeSubpath()
            draw_oled_stroke(painter, eye, 2.0 * s, c_hex, g_hex)
        grin = QPainterPath()
        grin.moveTo(cx - 5.8 * s, eye_y + 9.2 * s)
        grin.quadTo(cx - 2.8 * s, eye_y + 13.0 * s, cx, eye_y + 9.8 * s)
        grin.quadTo(cx + 2.8 * s, eye_y + 13.0 * s, cx + 5.8 * s, eye_y + 9.2 * s)
        draw_oled_stroke(painter, grin, 1.75 * s, c_hex, g_hex)

    elif mood == "cool":
        # Sleek minimalist hollow geometric sunglasses with animated glint sweep
        bridge = QPainterPath()
        bridge.moveTo(cx - 3.4 * s, eye_y - 1.5 * s)
        bridge.lineTo(cx + 3.4 * s, eye_y - 1.5 * s)
        draw_oled_stroke(painter, bridge, 2.1 * s, c_hex, g_hex)

        glint_off = ((glint_phase % 1.6) - 0.8) * 14.0 * s
        for side in (-1, 1):
            ex = cx + side * (eye_sep - 0.6 * s)
            lens = QRectF(ex - 8.2 * s, eye_y - 5.2 * s, 16.4 * s, 10.6 * s)
            lp = QPainterPath()
            lp.addRoundedRect(lens, 3.2 * s, 3.2 * s)
            draw_oled_stroke(painter, lp, 2.0 * s, c_hex, g_hex)

            painter.save()
            painter.setClipPath(lp, Qt.ClipOperation.IntersectClip)
            gp = QPainterPath()
            gp.moveTo(ex - 2.0 * s + glint_off, eye_y - 4.2 * s)
            gp.lineTo(ex - 5.8 * s + glint_off, eye_y + 4.2 * s)
            draw_oled_stroke(painter, gp, 1.6 * s, "#FFFFFF", g_hex)
            painter.restore()

        smirk = QPainterPath()
        smirk.moveTo(cx - 3.2 * s, eye_y + 10.2 * s)
        smirk.quadTo(cx + 1.5 * s, eye_y + 11.8 * s, cx + 5.0 * s, eye_y + 8.8 * s)
        draw_oled_stroke(painter, smirk, 1.75 * s, c_hex, g_hex)

    elif mood == "party":
        hop = abs(math.sin(dot_phase * 2.6)) * 1.5 * s
        for side in (-1, 1):
            ex = cx + side * eye_sep
            arc = QPainterPath()
            arc.moveTo(ex - 5.2 * s, eye_y + 1.8 * s - hop)
            arc.quadTo(ex, eye_y - 6.2 * s - hop, ex + 5.2 * s, eye_y + 1.8 * s - hop)
            draw_oled_stroke(painter, arc, lw, c_hex, g_hex)
        # Open happy smile
        smile = QPainterPath()
        smile.moveTo(cx - 5.0 * s, eye_y + 8.4 * s - hop * 0.4)
        smile.quadTo(cx, eye_y + 14.4 * s - hop * 0.4, cx + 5.0 * s, eye_y + 8.4 * s - hop * 0.4)
        draw_oled_stroke(painter, smile, 1.85 * s, c_hex, g_hex)
        # Dancing minimalist confetti bursts around upper corners
        confetti_specs = [
            (-18.0, -12.0, "#F472B6", 0.0),
            (0.0, -15.0, "#38BDF8", 1.2),
            (18.0, -12.0, "#34D399", 2.4),
        ]
        for ox, oy, chx, ph in confetti_specs:
            tw = 0.65 + 0.35 * math.sin(dot_phase * 3.0 + ph)
            px = cx + ox * s
            py = eye_y + (oy - tw * 2.0) * s
            cp = QPainterPath()
            cp.moveTo(px - 2.3 * s * tw, py)
            cp.lineTo(px + 2.3 * s * tw, py)
            cp.moveTo(px, py - 2.3 * s * tw)
            cp.lineTo(px, py + 2.3 * s * tw)
            draw_oled_stroke(painter, cp, 1.3 * s, chx, chx)

    # -------------------------------------------------------------------------
    # GROUP 3: CURIOUS & BRAINY (13–18)
    # -------------------------------------------------------------------------
    elif mood == "curious":
        capsule(cx - eye_sep, eye_y - 0.8 * s, 9.4, 16.4, allow_blink=True)
        capsule(cx + eye_sep, eye_y + 1.4 * s, 7.6, 10.6, allow_blink=True)
        # Tiny floating `?` minimalist line glyph at upper right
        bob = math.sin(phase * 1.8) * 1.4 * s
        qx, qy = cx + 21.0 * s, eye_y - 11.5 * s + bob
        qp = QPainterPath()
        qp.moveTo(qx - 2.0 * s, qy - 2.8 * s)
        qp.cubicTo(qx - 2.0 * s, qy - 5.4 * s, qx + 2.6 * s, qy - 5.2 * s, qx + 2.2 * s, qy - 2.2 * s)
        qp.quadTo(qx + 1.8 * s, qy - 0.4 * s, qx, qy + 0.6 * s)
        draw_oled_stroke(painter, qp, 1.35 * s, c_hex, g_hex)
        dot = QPainterPath()
        dot.addEllipse(QPointF(qx, qy + 3.2 * s), 0.7 * s, 0.7 * s)
        draw_oled_stroke(painter, dot, 1.3 * s, c_hex, g_hex)

    elif mood == "thinking":
        gaze_x = (1.6 + math.sin(dot_phase * 0.8) * 1.8) * s
        for side in (-1, 1):
            capsule(cx + side * eye_sep + gaze_x, eye_y - 2.8 * s, 8.6, 13.6, allow_blink=True)
        # Sleek minimalist pulsing ellipsis positioned lower on the OLED chin
        painter.setPen(Qt.PenStyle.NoPen)
        for idx in (-1, 0, 1):
            dx = cx + idx * 6.0 * s
            w = 0.5 + 0.5 * math.sin(dot_phase * 1.6 - idx * 0.9)
            dy = eye_y + (16.4 - w * 1.5) * s
            r = (1.25 + 0.55 * w) * s
            painter.setBrush(_c(g_hex, int(35 + 55 * w)))
            painter.drawEllipse(QPointF(dx, dy), r * 1.9, r * 1.9)
            painter.setBrush(_c(c_hex, int(115 + 140 * w)))
            painter.drawEllipse(QPointF(dx, dy), r, r)

    elif mood == "idea":
        for side in (-1, 1):
            capsule(cx + side * eye_sep, eye_y + 1.0 * s, 9.4, 15.6, allow_blink=True)
        # Pulsing minimalist lightbulb line icon above center
        pulse = 0.85 + 0.15 * math.sin(dot_phase * 2.6)
        bx, by = cx, eye_y - 14.5 * s
        bulb = QPainterPath()
        bulb.addEllipse(QPointF(bx, by), 4.0 * s * pulse, 4.2 * s * pulse)
        bulb.moveTo(bx - 2.0 * s, by + 5.6 * s)
        bulb.lineTo(bx + 2.0 * s, by + 5.6 * s)
        draw_oled_stroke(painter, bulb, 1.45 * s, c_hex, g_hex)
        # Tiny rays around bulb
        rays = QPainterPath()
        for ang_deg in (-150, -90, -30):
            rad = math.radians(ang_deg)
            rays.moveTo(bx + math.cos(rad) * 5.6 * s, by + math.sin(rad) * 5.6 * s)
            rays.lineTo(bx + math.cos(rad) * 8.0 * s * pulse, by + math.sin(rad) * 8.0 * s * pulse)
        draw_oled_stroke(painter, rays, 1.2 * s, c_hex, g_hex)

    elif mood == "focus":
        scan = math.sin(dot_phase * 1.1) * 2.4 * s
        for side in (-1, 1):
            ex = cx + side * eye_sep + scan
            draw_hollow_capsule_eye(painter, ex, eye_y, 10.6 * s, 9.2 * s, lw, c_hex, g_hex, radius=2.6 * s)
        # Tiny minimal focus equalizer line underneath
        eq = QPainterPath()
        for idx in (-1, 0, 1):
            bx = cx + idx * 5.6 * s
            bh = (2.0 + 2.8 * (0.5 + 0.5 * math.sin(dot_phase * 2.2 + idx * 1.2))) * s
            eq.moveTo(bx, eye_y + 11.8 * s - bh * 0.5)
            eq.lineTo(bx, eye_y + 11.8 * s + bh * 0.5)
        draw_oled_stroke(painter, eq, 1.7 * s, c_hex, g_hex)

    elif mood == "skeptical":
        # Left eye narrow flat line, right eye big wide ring with raised brow (`🤨`)
        lx = cx - eye_sep
        flat = QPainterPath()
        flat.moveTo(lx - 5.4 * s, eye_y + 0.5 * s)
        flat.lineTo(lx + 5.4 * s, eye_y + 0.5 * s)
        draw_oled_stroke(painter, flat, lw, c_hex, g_hex)

        rx = cx + eye_sep
        capsule(rx, eye_y + 0.5 * s, 10.4, 13.8, allow_blink=False)
        brow = QPainterPath()
        brow.moveTo(rx - 5.2 * s, eye_y - 9.8 * s)
        brow.quadTo(rx, eye_y - 12.8 * s, rx + 5.4 * s, eye_y - 9.6 * s)
        draw_oled_stroke(painter, brow, 1.75 * s, c_hex, g_hex)

        mouth = QPainterPath()
        mouth.moveTo(cx - 4.2 * s, eye_y + 10.8 * s)
        mouth.lineTo(cx + 4.0 * s, eye_y + 9.2 * s)
        draw_oled_stroke(painter, mouth, 1.65 * s, c_hex, g_hex)

    elif mood == "music":
        sway_y = math.sin(dot_phase * 2.2) * 1.4 * s
        for side in (-1, 1):
            ex = cx + side * eye_sep
            arc = QPainterPath()
            arc.moveTo(ex - 5.0 * s, eye_y + 1.6 * s + sway_y * side * 0.5)
            arc.quadTo(ex, eye_y - 5.4 * s + sway_y * side * 0.5, ex + 5.0 * s, eye_y + 1.6 * s + sway_y * side * 0.5)
            draw_oled_stroke(painter, arc, lw, c_hex, g_hex)
        # Floating minimalist eighth-note (`♪`)
        nx = cx + (17.5 + math.sin(dot_phase * 1.4) * 2.0) * s
        ny = eye_y - (9.0 + math.cos(dot_phase * 1.8) * 2.2) * s
        note = QPainterPath()
        note.addEllipse(QPointF(nx - 2.0 * s, ny + 3.0 * s), 2.2 * s, 1.7 * s)
        note.moveTo(nx + 0.2 * s, ny + 2.6 * s)
        note.lineTo(nx + 0.2 * s, ny - 5.4 * s)
        note.quadTo(nx + 4.4 * s, ny - 4.2 * s, nx + 3.8 * s, ny - 1.0 * s)
        draw_oled_stroke(painter, note, 1.45 * s, c_hex, g_hex)
        # Small humming `o`
        hum = QPainterPath()
        hum.addEllipse(QPointF(cx, eye_y + 10.2 * s), 2.3 * s, 2.6 * s)
        draw_oled_stroke(painter, hum, 1.6 * s, c_hex, g_hex)

    # -------------------------------------------------------------------------
    # GROUP 4: SURPRISED & FLUSTERED (19–24)
    # -------------------------------------------------------------------------
    elif mood == "surprised":
        for side in (-1, 1):
            draw_hollow_capsule_eye(painter, cx + side * eye_sep, eye_y - 1.2 * s, 11.4 * s, 16.4 * s, lw, c_hex, g_hex)
        mouth = QPainterPath()
        mouth.addEllipse(QPointF(cx, eye_y + 11.4 * s), 3.4 * s, 4.0 * s)
        draw_oled_stroke(painter, mouth, 1.85 * s, c_hex, g_hex)

    elif mood == "grabbed":
        jitter = math.sin(dot_phase * 8.0) * 0.8 * s
        for side in (-1, 1):
            draw_hollow_capsule_eye(
                painter,
                cx + side * eye_sep + jitter,
                eye_y - 1.0 * s,
                10.8 * s,
                17.0 * s,
                lw,
                c_hex,
                g_hex,
            )
        wavy = QPainterPath()
        wavy.moveTo(cx - 5.6 * s, eye_y + 11.2 * s)
        wavy.quadTo(cx - 2.8 * s, eye_y + 8.6 * s, cx, eye_y + 11.2 * s)
        wavy.quadTo(cx + 2.8 * s, eye_y + 13.8 * s, cx + 5.6 * s, eye_y + 11.2 * s)
        draw_oled_stroke(painter, wavy, 1.75 * s, c_hex, g_hex)

    elif mood == "dizzy":
        for side in (-1, 1):
            ex = cx + side * eye_sep
            spiral = QPainterPath()
            steps = 24
            for i in range(steps):
                t = i / (steps - 1)
                ang = t * math.tau * 1.65 + dizzy_phase * side
                sr = t * 6.2 * s
                px = ex + math.cos(ang) * sr
                py = eye_y + math.sin(ang) * sr
                if i == 0:
                    spiral.moveTo(px, py)
                else:
                    spiral.lineTo(px, py)
            draw_oled_stroke(painter, spiral, 1.85 * s, c_hex, g_hex)

    elif mood == "sweat":
        # Awkward small hollow ovals + sliding cyan hollow sweat drop
        for side in (-1, 1):
            capsule(cx + side * eye_sep, eye_y + 0.5 * s, 8.0, 11.8, allow_blink=True)
        # Flat nervous mouth
        m = QPainterPath()
        m.moveTo(cx - 4.0 * s, eye_y + 10.6 * s)
        m.quadTo(cx, eye_y + 9.4 * s, cx + 4.0 * s, eye_y + 10.6 * s)
        draw_oled_stroke(painter, m, 1.65 * s, c_hex, g_hex)
        # Sliding hollow sweat drop at upper-right temple
        slide = ((dot_phase * 0.45) % 1.0) * 5.0 * s
        dx = cx + 21.5 * s
        dy = eye_y - 10.5 * s + slide
        drop = QPainterPath()
        drop.moveTo(dx, dy - 4.5 * s)
        drop.cubicTo(dx + 3.8 * s, dy, dx + 3.4 * s, dy + 4.0 * s, dx, dy + 4.0 * s)
        drop.cubicTo(dx - 3.4 * s, dy + 4.0 * s, dx - 3.8 * s, dy, dx, dy - 4.5 * s)
        drop.closeSubpath()
        draw_oled_stroke(painter, drop, 1.45 * s, "#7DD3FC", "#38BDF8")

    elif mood == "confused":
        # One big hollow O, one small tilted o + squiggly ~ mouth
        draw_hollow_capsule_eye(painter, cx - eye_sep, eye_y - 0.8 * s, 11.2 * s, 14.2 * s, lw, c_hex, g_hex)
        draw_hollow_capsule_eye(painter, cx + eye_sep, eye_y + 1.8 * s, 6.2 * s, 6.8 * s, lw, c_hex, g_hex)
        squig = QPainterPath()
        squig.moveTo(cx - 6.0 * s, eye_y + 10.8 * s)
        squig.cubicTo(cx - 2.0 * s, eye_y + 7.2 * s, cx + 2.0 * s, eye_y + 14.2 * s, cx + 6.0 * s, eye_y + 10.2 * s)
        draw_oled_stroke(painter, squig, 1.75 * s, c_hex, g_hex)

    elif mood == "speechless":
        # Pure iconic deadpan horizontal bars (`— —` + `—`)
        for side in (-1, 1):
            ex = cx + side * eye_sep
            bar = QPainterPath()
            bar.moveTo(ex - 5.4 * s, eye_y)
            bar.lineTo(ex + 5.4 * s, eye_y)
            draw_oled_stroke(painter, bar, lw * 1.05, c_hex, g_hex)
        mouth = QPainterPath()
        mouth.moveTo(cx - 4.2 * s, eye_y + 10.4 * s)
        mouth.lineTo(cx + 4.2 * s, eye_y + 10.4 * s)
        draw_oled_stroke(painter, mouth, 1.8 * s, c_hex, g_hex)

    # -------------------------------------------------------------------------
    # GROUP 5: MOODY, TIRED & INTENSE (25–30)
    # -------------------------------------------------------------------------
    elif mood == "annoyed":
        for side in (-1, 1):
            ex = cx + side * eye_sep
            # Slanted brow cutting cleanly over hollow eye
            brow = QPainterPath()
            if side == -1:
                brow.moveTo(ex - 5.8 * s, eye_y - 8.2 * s)
                brow.lineTo(ex + 5.0 * s, eye_y - 4.0 * s)
            else:
                brow.moveTo(ex + 5.8 * s, eye_y - 8.2 * s)
                brow.lineTo(ex - 5.0 * s, eye_y - 4.0 * s)
            draw_oled_stroke(painter, brow, 2.0 * s, c_hex, g_hex)
            capsule(ex, eye_y + 1.8 * s, 8.2, 10.6, allow_blink=True)
        pout = QPainterPath()
        pout.moveTo(cx - 4.0 * s, eye_y + 12.2 * s)
        pout.quadTo(cx, eye_y + 9.0 * s, cx + 4.0 * s, eye_y + 12.2 * s)
        draw_oled_stroke(painter, pout, 1.75 * s, c_hex, g_hex)

    elif mood == "angry":
        # Fierce angled hollow wedge eyes + pulsing anime cross-vein mark
        for side in (-1, 1):
            ex = cx + side * eye_sep
            wedge = QPainterPath()
            if side == -1:
                wedge.moveTo(ex - 5.4 * s, eye_y - 5.2 * s)
                wedge.lineTo(ex + 5.2 * s, eye_y - 0.8 * s)
                wedge.quadTo(ex + 4.6 * s, eye_y + 6.4 * s, ex - 0.6 * s, eye_y + 6.2 * s)
                wedge.quadTo(ex - 5.4 * s, eye_y + 5.6 * s, ex - 5.4 * s, eye_y - 5.2 * s)
            else:
                wedge.moveTo(ex + 5.4 * s, eye_y - 5.2 * s)
                wedge.lineTo(ex - 5.2 * s, eye_y - 0.8 * s)
                wedge.quadTo(ex - 4.6 * s, eye_y + 6.4 * s, ex + 0.6 * s, eye_y + 6.2 * s)
                wedge.quadTo(ex + 5.4 * s, eye_y + 5.6 * s, ex + 5.4 * s, eye_y - 5.2 * s)
            wedge.closeSubpath()
            draw_oled_stroke(painter, wedge, 2.05 * s, c_hex, g_hex)
        # Pulsing minimalist anger vein glyph (`💢`) at upper right
        vp = 0.88 + 0.16 * abs(math.sin(dot_phase * 2.8))
        vx, vy = cx + 19.5 * s, eye_y - 12.0 * s
        r = 3.2 * s * vp
        vein = QPainterPath()
        for sx, sy in ((-1, -1), (1, -1), (-1, 1), (1, 1)):
            vein.moveTo(vx + sx * r * 1.15, vy + sy * r * 0.25)
            vein.quadTo(vx + sx * r * 0.28, vy + sy * r * 0.28, vx + sx * r * 0.25, vy + sy * r * 1.15)
        draw_oled_stroke(painter, vein, 1.35 * s, "#FB7185", "#F43F5E")
        frown = QPainterPath()
        frown.moveTo(cx - 4.8 * s, eye_y + 12.6 * s)
        frown.quadTo(cx, eye_y + 8.6 * s, cx + 4.8 * s, eye_y + 12.6 * s)
        draw_oled_stroke(painter, frown, 1.85 * s, c_hex, g_hex)

    elif mood == "sad":
        # Drooping outer-slanted worried brows + glistening lower waterline inside hollow eyes
        for side in (-1, 1):
            ex = cx + side * eye_sep
            brow = QPainterPath()
            if side == -1:
                brow.moveTo(ex - 5.4 * s, eye_y - 5.0 * s)
                brow.lineTo(ex + 4.6 * s, eye_y - 9.0 * s)
            else:
                brow.moveTo(ex + 5.4 * s, eye_y - 5.0 * s)
                brow.lineTo(ex - 4.6 * s, eye_y - 9.0 * s)
            draw_oled_stroke(painter, brow, 1.85 * s, c_hex, g_hex)
            capsule(ex, eye_y + 1.2 * s, 8.6, 12.6, allow_blink=True)
        frown = QPainterPath()
        frown.moveTo(cx - 4.2 * s, eye_y + 12.4 * s)
        frown.quadTo(cx, eye_y + 9.4 * s, cx + 4.2 * s, eye_y + 12.4 * s)
        draw_oled_stroke(painter, frown, 1.75 * s, c_hex, g_hex)

    elif mood == "cry":
        # Iconic minimalist `T T` streaming tear eyes + animated falling droplets!
        drop_t = (dot_phase * 0.75) % 1.0
        for side in (-1, 1):
            ex = cx + side * eye_sep
            # Horizontal closed eyelid bar
            top_bar = QPainterPath()
            top_bar.moveTo(ex - 5.6 * s, eye_y - 2.6 * s)
            top_bar.lineTo(ex + 5.6 * s, eye_y - 2.6 * s)
            draw_oled_stroke(painter, top_bar, lw, c_hex, g_hex)

            # Twin vertical streaming tear lines
            stream = QPainterPath()
            for dx_off in (-2.2, 2.2):
                stream.moveTo(ex + dx_off * s, eye_y - 1.2 * s)
                stream.lineTo(ex + dx_off * s, eye_y + 10.8 * s)
            draw_oled_stroke(painter, stream, 1.55 * s, "#7DD3FC", "#38BDF8")

            # Animated falling teardrop pill
            ty = eye_y + (2.0 + drop_t * 10.5) * s
            td = QPainterPath()
            td.addEllipse(QPointF(ex, ty), 1.4 * s, 2.0 * s)
            draw_oled_stroke(painter, td, 1.3 * s, "#E0F2FE", "#38BDF8")

        wail = QPainterPath()
        wail.moveTo(cx - 4.2 * s, eye_y + 12.6 * s)
        wail.quadTo(cx, eye_y + 8.6 * s, cx + 4.2 * s, eye_y + 12.6 * s)
        draw_oled_stroke(painter, wail, 1.75 * s, c_hex, g_hex)

    elif mood == "sleepy":
        for side in (-1, 1):
            ex = cx + side * eye_sep
            arc = QPainterPath()
            arc.moveTo(ex - 5.2 * s, eye_y)
            arc.quadTo(ex, eye_y + 4.2 * s, ex + 5.2 * s, eye_y)
            draw_oled_stroke(painter, arc, lw, c_hex, g_hex)
        # Gently floating `Z` line glyph
        z_off = math.sin(phase) * 2.0 * s
        zx = cx + 16.5 * s
        zy = eye_y - 11.8 * s + z_off
        zp = QPainterPath()
        zp.moveTo(zx - 2.8 * s, zy - 2.8 * s)
        zp.lineTo(zx + 2.8 * s, zy - 2.8 * s)
        zp.lineTo(zx - 2.8 * s, zy + 2.8 * s)
        zp.lineTo(zx + 2.8 * s, zy + 2.8 * s)
        draw_oled_stroke(painter, zp, 1.4 * s, c_hex, g_hex)

    elif mood == "fire":
        # Fierce flickering twin hollow flame-shaped eyes!
        flk = math.sin(dot_phase * 4.5) * 1.3 * s
        for side in (-1, 1):
            ex = cx + side * eye_sep
            flame = QPainterPath()
            flame.moveTo(ex, eye_y + 7.2 * s)
            flame.cubicTo(ex - 7.0 * s, eye_y + 5.6 * s, ex - 6.8 * s, eye_y - 2.6 * s, ex + flk * 0.6, eye_y - 8.6 * s - abs(flk) * 0.4)
            flame.cubicTo(ex + 6.8 * s, eye_y - 2.6 * s, ex + 7.0 * s, eye_y + 5.6 * s, ex, eye_y + 7.2 * s)
            flame.closeSubpath()
            draw_oled_stroke(painter, flame, 2.05 * s, c_hex, g_hex)
            # Inner bright core tongue
            inner = QPainterPath()
            inner.moveTo(ex, eye_y + 4.0 * s)
            inner.quadTo(ex - 2.4 * s, eye_y + 0.5 * s, ex + flk * 0.3, eye_y - 2.8 * s)
            inner.quadTo(ex + 2.4 * s, eye_y + 0.5 * s, ex, eye_y + 4.0 * s)
            inner.closeSubpath()
            draw_oled_stroke(painter, inner, 1.3 * s, "#FEF08A", "#FACC15")

    else:
        # Fallback: classic NOMI hollow capsule eyes
        for side in (-1, 1):
            capsule(cx + side * eye_sep, eye_y, 9.0, 15.6, allow_blink=True)


_EXPR_ICON_CACHE: dict[tuple[str, int], QIcon] = {}


def build_expression_icon(mood: str, size: int = 20) -> QIcon:
    """Renders a crisp cached 2x retina mini round-OLED icon preview for any of the 30 emotions."""
    cache_key = (mood, size)
    cached = _EXPR_ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    dpr = 2
    px = size * dpr
    img = QImage(px, px, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    p = QPainter(img)
    p.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    c = px * 0.5
    r = px * 0.46
    # Sleek pitch-black mini OLED circle with thin metallic bezel
    p.setPen(QPen(_c("#475569", 180), 1.4))
    p.setBrush(_c("#090C12"))
    p.drawEllipse(QPointF(c, c), r, r)

    # Clip expression inside mini OLED circle
    clip = QPainterPath()
    clip.addEllipse(QPointF(c, c), r - 1.2, r - 1.2)
    p.setClipPath(clip)

    draw_expression(
        p,
        c,
        c + 0.4,
        mood,
        scale=px / 76.0,
        blink_close=0.0,
        phase=0.6,
        dot_phase=0.8,
        dizzy_phase=0.5,
        glint_phase=0.6,
    )
    p.end()

    pix = QPixmap.fromImage(img)
    pix.setDevicePixelRatio(float(dpr))
    icon = QIcon(pix)
    _EXPR_ICON_CACHE[cache_key] = icon
    return icon
