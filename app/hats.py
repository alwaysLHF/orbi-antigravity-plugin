"""True 3D spherical-wrapped hats & headwear renderer for Orbit Companion (PySide6).

Renders each hat in three depth layers:
  1. `draw_hat_back`   — behind Orbi's metallic sphere (back brim, rear hood wrap, far appendages)
  2. `draw_hat_shadow` — clipped strictly inside Orbi's sphere surface (curved ambient occlusion shadow)
  3. `draw_hat_front`  — wrapped over Orbi's front upper hemisphere (front rim/cuff, 3D dome, foreground details)

All 3D coordinates rotate in lockstep with Orbi's 2.5D OLED gaze (`pet.turn_x`, `pet.turn_y`) via
a real yaw + pitch spherical projection matrix so hats genuinely sit on and turn with the head.
"""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import TYPE_CHECKING, Callable

from PySide6.QtCore import QPointF, QRectF, Qt
from PySide6.QtGui import (
    QBrush,
    QColor,
    QIcon,
    QImage,
    QLinearGradient,
    QPainter,
    QPainterPath,
    QPen,
    QPolygonF,
    QPixmap,
    QRadialGradient,
)

if TYPE_CHECKING:
    from physics import PetPhysics
    from themes import ShellFinish


SPHERE_R = 44.0


def _c(hex_str: str, alpha: int = 255) -> QColor:
    col = QColor(hex_str)
    col.setAlpha(max(0, min(255, alpha)))
    return col


@dataclass(frozen=True)
class HatSpec:
    key: str
    top_clearance: float  # Extra vertical px (at scale=1.0) above bare sphere for speech bubble


HATS: dict[str, HatSpec] = {
    "none": HatSpec("none", 0.0),
    "sprout_chick": HatSpec("sprout_chick", 42.0),
    "cockroach": HatSpec("cockroach", 38.0),
    "cowboy": HatSpec("cowboy", 28.0),
    "beanie": HatSpec("beanie", 38.0),
    "doom": HatSpec("doom", 32.0),
    "christmas": HatSpec("christmas", 38.0),
    "ushanka": HatSpec("ushanka", 34.0),
    "liberty": HatSpec("liberty", 48.0),
    "wukong": HatSpec("wukong", 28.0),
    "sheep": HatSpec("sheep", 42.0),
    "judy": HatSpec("judy", 42.0),
    "popo": HatSpec("popo", 36.0),
}

HAT_ORDER: list[str] = list(HATS.keys())


def hat_top_clearance(hat_key: str) -> float:
    spec = HATS.get(hat_key)
    return spec.top_clearance if spec else 0.0


class HeadPose3D:
    """3D spherical head pose synchronized with Orbi's 2.5D OLED turn_x / turn_y."""

    __slots__ = (
        "tx",
        "ty",
        "s",
        "sway",
        "phase",
        "cy",
        "sy",
        "cp",
        "sp",
    )

    def __init__(self, tx: float, ty: float, scale: float, sway: float = 0.0, phase: float = 0.0) -> None:
        self.tx = max(-1.0, min(1.0, tx))
        self.ty = max(-1.0, min(1.0, ty))
        self.s = scale
        self.sway = sway
        self.phase = phase
        # Calibrated so front-of-hat points (z ≈ 36) move ~14.5*tx horizontally and ~11*ty vertically,
        # matching Orbi's OLED face/expression turn in exact 3D spherical lockstep.
        yaw = self.tx * 0.43
        pitch = self.ty * 0.30
        self.cy = math.cos(yaw)
        self.sy = math.sin(yaw)
        self.cp = math.cos(pitch)
        self.sp = math.sin(pitch)

    def proj(self, x: float, y: float, z: float) -> tuple[float, float, float]:
        """Projects 3D head-local (x=right, y=down, z=front) to scaled screen (sx, sy, depth_z)."""
        # Yaw around Y axis (looking right -> +z rotates toward +x)
        x1 = x * self.cy + z * self.sy
        z1 = -x * self.sy + z * self.cy
        # Pitch around X axis (looking down -> +z rotates toward +y, top -y tips toward +z)
        y2 = y * self.cp + z1 * self.sp
        z2 = -y * self.sp + z1 * self.cp
        # Subtle perspective foreshortening so closer features feel larger & rear features recede
        persp = 1.0 + z2 * 0.0020
        return x1 * persp * self.s, y2 * persp * self.s, z2

    def pt(self, x: float, y: float, z: float) -> QPointF:
        px, py, _ = self.proj(x, y, z)
        return QPointF(px, py)

    def rim_point(
        self,
        az: float,
        radius: float = 46.2,
        lat_side: float = 1.24,
        arch_front: float = 0.25,
        drop_back: float = 0.12,
    ) -> tuple[float, float, float]:
        """Returns 3D point on a fitted hat rim hugging the sphere (az=pi/2 is front +z)."""
        sa = math.sin(az)
        ca = math.cos(az)
        lat = lat_side
        if sa > 0.0:
            lat -= arch_front * (sa ** 1.5)
        else:
            lat += drop_back * ((-sa) ** 1.2)
        y = -radius * math.cos(lat)
        rho = radius * math.sin(lat)
        return rho * ca, y, rho * sa


def _build_poly(pts: list[tuple[float, float]]) -> QPolygonF:
    return QPolygonF([QPointF(x, y) for x, y in pts])


def _sample_rim(
    pose: HeadPose3D,
    radius: float = 46.2,
    lat_side: float = 1.24,
    arch_front: float = 0.25,
    drop_back: float = 0.12,
    steps: int = 48,
) -> list[tuple[float, float, float, float]]:
    """Samples full 360-deg rim returning list of (px, py, pz, az)."""
    out: list[tuple[float, float, float, float]] = []
    for i in range(steps):
        az = (i / steps) * math.tau
        x, y, z = pose.rim_point(az, radius, lat_side, arch_front, drop_back)
        px, py, pz = pose.proj(x, y, z)
        out.append((px, py, pz, az))
    return out


def _extract_front_rim_arc(
    rim: list[tuple[float, float, float, float]],
) -> tuple[list[tuple[float, float]], list[tuple[float, float]]]:
    """Splits a projected closed rim loop into ordered front arc (left->right) and back arc (left->right)."""
    n = len(rim)
    left_i = min(range(n), key=lambda i: rim[i][0])
    right_i = max(range(n), key=lambda i: rim[i][0])

    # Walk both paths from left_i to right_i around the ring
    path_a: list[tuple[float, float, float]] = []
    i = left_i
    while True:
        path_a.append((rim[i][0], rim[i][1], rim[i][2]))
        if i == right_i:
            break
        i = (i + 1) % n

    path_b: list[tuple[float, float, float]] = []
    i = left_i
    while True:
        path_b.append((rim[i][0], rim[i][1], rim[i][2]))
        if i == right_i:
            break
        i = (i - 1) % n

    avg_za = sum(p[2] for p in path_a) / max(1, len(path_a))
    avg_zb = sum(p[2] for p in path_b) / max(1, len(path_b))
    if avg_za >= avg_zb:
        front = [(p[0], p[1]) for p in path_a]
        back = [(p[0], p[1]) for p in path_b]
    else:
        front = [(p[0], p[1]) for p in path_b]
        back = [(p[0], p[1]) for p in path_a]
    return front, back


def _dome_silhouette_path(
    pose: HeadPose3D,
    rim_front: list[tuple[float, float]],
    slices: list[tuple[float, float]],
    apex_3d: tuple[float, float, float],
    ring_steps: int = 32,
) -> QPainterPath:
    """Constructs an exact 3D projected silhouette path for any dome/crown over its front rim."""
    left_side: list[tuple[float, float]] = []
    right_side: list[tuple[float, float]] = []

    for y_val, r_val in slices:
        best_l = (1e9, 0.0)
        best_r = (-1e9, 0.0)
        for i in range(ring_steps):
            az = (i / ring_steps) * math.tau
            px, py, _ = pose.proj(r_val * math.cos(az), y_val, r_val * math.sin(az))
            if px < best_l[0]:
                best_l = (px, py)
            if px > best_r[0]:
                best_r = (px, py)
        left_side.append(best_l)
        right_side.append(best_r)

    ax, ay, _ = pose.proj(*apex_3d)

    pts: list[tuple[float, float]] = []
    pts.extend(rim_front)
    pts.extend(right_side)
    pts.append((ax, ay))
    pts.extend(reversed(left_side))

    path = QPainterPath()
    if not pts:
        return path
    path.moveTo(pts[0][0], pts[0][1])
    for px, py in pts[1:]:
        path.lineTo(px, py)
    path.closeSubpath()
    return path


def _band_strip_path(
    pose: HeadPose3D,
    radius: float,
    lat_top: float,
    lat_bot: float,
    arch_front: float = 0.25,
    drop_back: float = 0.12,
    steps: int = 44,
) -> QPainterPath:
    """Builds a curved 3D wrapped forehead band (sweatband, cuff, gold trim) on the front half."""
    rim_bot = _sample_rim(pose, radius, lat_bot, arch_front, drop_back, steps)
    rim_top = _sample_rim(pose, radius, lat_top, arch_front, drop_back, steps)
    front_bot, _ = _extract_front_rim_arc(rim_bot)
    front_top, _ = _extract_front_rim_arc(rim_top)

    path = QPainterPath()
    if not front_bot or not front_top:
        return path
    path.moveTo(front_bot[0][0], front_bot[0][1])
    for px, py in front_bot[1:]:
        path.lineTo(px, py)
    for px, py in reversed(front_top):
        path.lineTo(px, py)
    path.closeSubpath()
    return path


def _draw_back_cap_shell(
    painter: QPainter,
    pose: HeadPose3D,
    rim: list[tuple[float, float, float, float]],
    inner_color: str,
    outer_color: str,
    apex_y: float = -50.0,
) -> None:
    """Draws the rear half & dark hollow interior lining of a fitted cap behind Orbi's sphere."""
    front_arc, back_arc = _extract_front_rim_arc(rim)
    ax, ay, _ = pose.proj(0.0, apex_y, -8.0)

    # Full rear outer shell peaking behind the sphere silhouette
    back_poly = list(back_arc) + [(ax, ay)]
    path = QPainterPath()
    path.moveTo(back_poly[0][0], back_poly[0][1])
    for px, py in back_poly[1:]:
        path.lineTo(px, py)
    path.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c(outer_color, 245))
    painter.drawPath(path)

    # Dark hollow interior opening (visible underneath the front rim when looking up)
    opening = list(front_arc) + list(reversed(back_arc))
    op = QPainterPath()
    op.moveTo(opening[0][0], opening[0][1])
    for px, py in opening[1:]:
        op.lineTo(px, py)
    op.closeSubpath()
    painter.setBrush(_c(inner_color, 235))
    painter.drawPath(op)


def _draw_rim_cast_shadow(
    painter: QPainter,
    pose: HeadPose3D,
    radius: float = 45.8,
    lat_side: float = 1.24,
    arch_front: float = 0.25,
    drop_back: float = 0.12,
    strength: float = 1.0,
) -> None:
    """Draws realistic sphere-clipped ambient occlusion shadow directly beneath the hat's front rim."""
    rim = _sample_rim(pose, radius, lat_side, arch_front, drop_back, steps=40)
    front_arc, _ = _extract_front_rim_arc(rim)
    if len(front_arc) < 2:
        return

    s = pose.s
    # Soft outer penumbra + crisp tight ambient-occlusion contact crease directly under the hat edge
    for dy, width, alpha in (
        (4.8 * s, 9.5 * s, int(44 * strength)),
        (2.4 * s, 5.2 * s, int(72 * strength)),
        (0.8 * s, 2.4 * s, int(96 * strength)),
    ):
        p = QPainterPath()
        p.moveTo(front_arc[0][0], front_arc[0][1] + dy)
        for px, py in front_arc[1:]:
            p.lineTo(px, py + dy)
        pen = QPen(QColor(0, 0, 0, min(220, alpha)), width)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(p)

    # Darken the covered upper scalp beneath the hat so there is zero bright shell bleed-through
    top_cover = QPainterPath()
    top_cover.moveTo(front_arc[0][0] - 8.0 * s, front_arc[0][1])
    for px, py in front_arc:
        top_cover.lineTo(px, py + 1.2 * s)
    top_cover.lineTo(front_arc[-1][0] + 8.0 * s, front_arc[-1][1])
    top_cover.lineTo(60.0 * s, -65.0 * s)
    top_cover.lineTo(-60.0 * s, -65.0 * s)
    top_cover.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(0, 0, 0, int(68 * strength)))
    painter.drawPath(top_cover)


def _draw_pom_pom(
    painter: QPainter,
    x: float,
    y: float,
    r: float,
    light_hex: str,
    mid_hex: str,
    dark_hex: str,
) -> None:
    grad = QRadialGradient(QPointF(x - r * 0.28, y - r * 0.30), r * 1.45)
    grad.setColorAt(0.0, _c(light_hex))
    grad.setColorAt(0.55, _c(mid_hex))
    grad.setColorAt(1.0, _c(dark_hex))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawEllipse(QPointF(x, y), r, r)
    for i in range(6):
        ang = i * (math.tau / 6.0)
        painter.drawEllipse(
            QPointF(x + math.cos(ang) * r * 0.54, y + math.sin(ang) * r * 0.54),
            r * 0.50,
            r * 0.50,
        )


def _draw_3d_brim(
    painter: QPainter,
    pose: HeadPose3D,
    y_brim: float,
    r_inner: float,
    r_outer: float,
    is_back: bool,
    top_grad_colors: tuple[str, str, str],
    under_color: str,
    edge_color: str,
    wavy_amp: float = 0.0,
    outer_droop: float = 4.2,
    steps: int = 48,
) -> None:
    """Draws a true 3D conical/annular hat brim split cleanly at the sphere equator into back & front halves."""
    s = pose.s
    outer_ring: list[tuple[float, float, float, float]] = []
    inner_ring: list[tuple[float, float, float, float]] = []
    for i in range(steps):
        az = (i / steps) * math.tau
        wave = math.sin(az * 4.0) * wavy_amp
        ox, oy, oz = pose.proj(r_outer * math.cos(az), y_brim + outer_droop + wave, r_outer * math.sin(az))
        ix, iy, iz = pose.proj(r_inner * math.cos(az), y_brim - 1.5, r_inner * math.sin(az))
        outer_ring.append((ox, oy, oz, az))
        inner_ring.append((ix, iy, iz, az))

    outer_front, outer_back = _extract_front_rim_arc(outer_ring)
    inner_front, inner_back = _extract_front_rim_arc(inner_ring)

    # With a natural downward brim slope, the underside only appears when tilting noticeably upward
    seeing_underside = pose.ty < -0.35

    if is_back:
        # Full rear brim disk behind sphere
        poly = list(outer_back) + list(reversed(inner_back))
        p = QPainterPath()
        p.moveTo(poly[0][0], poly[0][1])
        for px, py in poly[1:]:
            p.lineTo(px, py)
        p.closeSubpath()
        # Back brim top surface (when looking down) or dark underside (when looking up)
        col = _c(under_color) if seeing_underside else _c(top_grad_colors[2])
        painter.setPen(QPen(_c(edge_color, 175), 1.1 * s))
        painter.setBrush(col)
        painter.drawPath(p)

        # Also fill the dark hole underside right behind the sphere rim so looking up feels hollow
        hole = QPainterPath()
        full_inner = list(inner_front) + list(reversed(inner_back))
        hole.moveTo(full_inner[0][0], full_inner[0][1])
        for px, py in full_inner[1:]:
            hole.lineTo(px, py)
        hole.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c(under_color, 230))
        painter.drawPath(hole)
        return

    # Front brim band (curves right OVER Orbi's forehead!)
    poly = list(outer_front) + list(reversed(inner_front))
    p = QPainterPath()
    p.moveTo(poly[0][0], poly[0][1])
    for px, py in poly[1:]:
        p.lineTo(px, py)
    p.closeSubpath()

    if seeing_underside:
        # Dark shaded underside lip when Orbi tilts head up
        painter.setPen(QPen(_c(edge_color, 180), 1.1 * s))
        painter.setBrush(_c(under_color))
        painter.drawPath(p)
        # Subtle lit outer rim thickness
        rim_edge = QPainterPath()
        rim_edge.moveTo(outer_front[0][0], outer_front[0][1])
        for px, py in outer_front[1:]:
            rim_edge.lineTo(px, py)
        epen = QPen(_c(top_grad_colors[1], 220), 2.0 * s)
        epen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(epen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(rim_edge)
    else:
        grad = QLinearGradient(-r_outer * s, (y_brim - 12.0) * s, r_outer * s, (y_brim + 12.0) * s)
        grad.setColorAt(0.0, _c(top_grad_colors[0]))
        grad.setColorAt(0.45, _c(top_grad_colors[1]))
        grad.setColorAt(1.0, _c(top_grad_colors[2]))
        painter.setPen(QPen(_c(edge_color, 190), 1.1 * s))
        painter.setBrush(QBrush(grad))
        painter.drawPath(p)

        # Crisp 3D rim thickness lip along outer front edge
        lip = QPainterPath()
        lip.moveTo(outer_front[0][0], outer_front[0][1] + 1.0 * s)
        for px, py in outer_front[1:]:
            lip.lineTo(px, py + 1.0 * s)
        lpen = QPen(_c(under_color, 210), 1.7 * s)
        lpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(lpen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(lip)


# =============================================================================
# 8. SPROUT CHICK / "蒜鸟" PLUSH HOOD (蒜鸟帽)
# =============================================================================

def _sprout_chick_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.8, lat_side=1.28, arch_front=0.26, drop_back=0.16)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#574B3E", outer_color="#BFA88B", apex_y=-62.0)


def _sprout_chick_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.0, lat_side=1.28, arch_front=0.26, strength=0.95)


def _sprout_chick_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Bouncy green twin-leaf sprout growing from top of the 3D chick dome
    wiggle = pose.sway * 6.5 + math.sin(pose.phase * 1.8) * 2.5
    p_base = pose.pt(0.0, -64.5, 2.0)
    p_mid = pose.pt(wiggle * 0.5, -73.0, 2.5)
    top_x, top_y, _ = pose.proj(wiggle, -79.5, 3.0)

    stem = QPainterPath()
    stem.moveTo(p_base)
    stem.quadTo(p_mid, QPointF(top_x, top_y))
    spen = QPen(_c("#16A34A"), 2.3 * s)
    spen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(spen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(stem)

    for side in (-1, 1):
        painter.save()
        painter.translate(top_x, top_y + 1.0 * s)
        painter.rotate(side * 28.0 + wiggle * 0.8 + pose.tx * 8.0)
        leaf = QPainterPath()
        leaf.moveTo(0.0, 0.0)
        leaf.cubicTo(side * 5.2 * s, -7.0 * s, side * 13.5 * s, -6.2 * s, side * 14.0 * s, -0.4 * s)
        leaf.cubicTo(side * 11.2 * s, 4.4 * s, side * 3.8 * s, 4.0 * s, 0.0, 0.0)
        leaf.closeSubpath()
        lgrad = QLinearGradient(0.0, -5.5 * s, side * 13.5 * s, 2.5 * s)
        lgrad.setColorAt(0.0, _c("#86EFAC"))
        lgrad.setColorAt(1.0, _c("#16A34A"))
        painter.setPen(QPen(_c("#15803D", 180), 0.8 * s))
        painter.setBrush(QBrush(lgrad))
        painter.drawPath(leaf)
        painter.restore()

    # Plump oatmeal-beige plush bird hood enveloping Orbi's upper sphere
    rim = _sample_rim(pose, radius=46.8, lat_side=1.28, arch_front=0.26, drop_back=0.16)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-25.0, 44.8),
        (-36.0, 41.2),
        (-47.0, 35.0),
        (-56.5, 25.5),
        (-63.5, 13.5),
    ]
    head = _dome_silhouette_path(pose, front_rim, slices, (0.0, -66.8, 0.0))
    hl_pt = pose.pt(-12.0, -55.0, 22.0)
    plush_grad = QRadialGradient(hl_pt, 54.0 * s)
    plush_grad.setColorAt(0.0, _c("#FDF8F0"))
    plush_grad.setColorAt(0.52, _c("#E3D4BE"))
    plush_grad.setColorAt(1.0, _c("#BFA88B"))
    painter.setPen(QPen(_c("#A68F72", 185), 1.0 * s))
    painter.setBrush(QBrush(plush_grad))
    painter.drawPath(head)

    # Peachy rosy cheeks on the 3D curved chick face
    for side in (-1, 1):
        cx, cy, cz = pose.proj(side * 16.5, -43.5, 34.5)
        if cz > 4.0:
            ch_grad = QRadialGradient(QPointF(cx, cy), 5.6 * s)
            ch_grad.setColorAt(0.0, _c("#FDA4AF", 155))
            ch_grad.setColorAt(1.0, _c("#FDA4AF", 0))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QBrush(ch_grad))
            painter.drawEllipse(QPointF(cx, cy), 5.6 * s, 3.6 * s)

    # Tiny glossy bead eyes orbiting in 3D lockstep with Orbi's face!
    for side in (-1, 1):
        ex, ey, ez = pose.proj(side * 11.8, -48.0, 34.5)
        if ez > 4.0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#1E1B18"))
            painter.drawEllipse(QPointF(ex, ey), 2.8 * s, 3.0 * s)
            painter.setBrush(_c("#FFFFFF"))
            painter.drawEllipse(QPointF(ex - 0.8 * s, ey - 0.9 * s), 0.95 * s, 0.95 * s)

    # 3D protruding tangerine-orange little chick beak!
    bt = pose.pt(0.0, -50.2, 36.8)
    bl = pose.pt(-5.0, -45.5, 36.5)
    br = pose.pt(5.0, -45.5, 36.5)
    bb = pose.pt(0.0, -40.5, 39.2)  # Slightly sticking outward in +z!
    beak = QPainterPath()
    beak.moveTo(bl)
    beak.quadTo(bt, br)
    beak.quadTo(bb, bl)
    beak.closeSubpath()
    bgrad = QLinearGradient(bt, bb)
    bgrad.setColorAt(0.0, _c("#FDBA74"))
    bgrad.setColorAt(0.5, _c("#FB923C"))
    bgrad.setColorAt(1.0, _c("#EA580C"))
    painter.setPen(QPen(_c("#C2410C", 165), 0.8 * s))
    painter.setBrush(QBrush(bgrad))
    painter.drawPath(beak)


# =============================================================================
# 11. COCKROACH / PLUSH BUG SUIT (小强套 — 1:1 replica of fuzzy chenille suit)
# =============================================================================

def _draw_cockroach_arm(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    """Cute black pipe-cleaner little stick arm with 3-pronged waving claw hand."""
    s = pose.s
    wave = math.sin(pose.phase * 2.0 + side) * 3.0 + pose.sway * 3.5
    if side == -1:
        # Left arm tucked forward on the front-left plush cheek
        p0 = pose.pt(-46.5, 10.0, 14.0)
        p1 = pose.pt(-49.0, 4.0, 24.0)
        wrist = pose.pt(-44.0, -1.0 + wave * 0.4, 31.0)
        f1 = pose.pt(-49.0, -11.5 + wave * 0.5, 32.0)
        f2 = pose.pt(-35.5, -2.5 + wave * 0.4, 34.0)
        f3 = pose.pt(-48.5, 4.0 + wave * 0.3, 30.0)
    else:
        # Right arm reaching out playfully to the right & waving up
        p0 = pose.pt(44.5, 13.0, 6.0)
        p1 = pose.pt(58.0, 15.0 + wave * 0.4, 10.0)
        wrist = pose.pt(63.5, 1.5 + wave, 14.0)
        f1 = pose.pt(62.0, -9.5 + wave * 1.1, 16.0)
        f2 = pose.pt(71.5, -6.0 + wave * 1.1, 15.0)
        f3 = pose.pt(66.0, -1.0 + wave, 15.0)

    # Soft warm highlight underlay so dark pipe-cleaner arms remain crisp even on dark wallpapers
    outline_pen = QPen(_c("#6B5B50", 160), 4.6 * s)
    outline_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    outline_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    arm_pen = QPen(_c("#1C1917"), 3.2 * s)
    arm_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    arm_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)

    arm = QPainterPath()
    arm.moveTo(p0)
    arm.quadTo(p1, wrist)

    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.setPen(outline_pen)
    painter.drawPath(arm)
    for ft in (f1, f2, f3):
        painter.drawLine(wrist, ft)

    painter.setPen(arm_pen)
    painter.drawPath(arm)
    finger_pen = QPen(_c("#292524"), 2.8 * s)
    finger_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(finger_pen)
    painter.drawLine(wrist, f1)
    painter.drawLine(wrist, f2)
    painter.drawLine(wrist, f3)


def _cockroach_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Plush folded dark-brown wing/shell tucked behind the left flank
    w0 = pose.pt(-38.0, -12.0, -14.0)
    w1 = pose.pt(-56.0, -4.0, -16.0)
    w2 = pose.pt(-60.5, 22.0, -14.0)
    w3 = pose.pt(-51.0, 34.0, -10.0)
    w4 = pose.pt(-41.0, 22.0, -10.0)
    wing = QPainterPath()
    wing.moveTo(w0)
    wing.cubicTo(w1, w2, w3)
    wing.quadTo(w4, w0)
    wing.closeSubpath()
    wgrad = QLinearGradient(w1, w3)
    wgrad.setColorAt(0.0, _c("#8C5432"))
    wgrad.setColorAt(0.55, _c("#6B3B1E"))
    wgrad.setColorAt(1.0, _c("#472410"))
    painter.setPen(QPen(_c("#3B1D0C", 180), 1.0 * s))
    painter.setBrush(QBrush(wgrad))
    painter.drawPath(wing)

    # Full rear fluffy caramel chenille backing so no metallic edge peeks behind the sphere
    back_pts: list[QPointF] = []
    for i in range(40):
        ang = (i / 40.0) * math.tau
        bump = 1.6 * math.sin(i * 5.0)
        r = 50.2 + bump
        back_pts.append(QPointF(r * math.cos(ang) * s, r * math.sin(ang) * s))
    bgrad = QRadialGradient(QPointF(-12.0 * s, -16.0 * s), 64.0 * s)
    bgrad.setColorAt(0.0, _c("#E39655"))
    bgrad.setColorAt(0.6, _c("#B86734"))
    bgrad.setColorAt(1.0, _c("#7D3E19"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(bgrad))
    painter.drawPolygon(QPolygonF(back_pts))

    # Draw right arm behind sphere if turned left so z < 0
    _, _, rz = pose.proj(58.0, 10.0, 10.0)
    if rz < 0.0:
        _draw_cockroach_arm(painter, pose, 1)


def _cockroach_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    # Recessed 360-deg plush shadow ring hugging around Orbi's circular OLED face
    s = pose.s
    ring = QPainterPath()
    for i in range(44):
        ang = (i / 44.0) * math.tau
        px, py, _ = pose.proj(35.0 * math.cos(ang), 35.0 * math.sin(ang), 26.8)
        if i == 0:
            ring.moveTo(px, py)
        else:
            ring.lineTo(px, py)
    ring.closeSubpath()
    painter.setPen(QPen(QColor(0, 0, 0, 82), 5.5 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(ring)


def _cockroach_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Expressive bent dark-brown antennae sprouting from upper head (sway softly!)
    wiggle = math.sin(pose.phase * 1.7) * 2.4 + pose.sway * 5.0
    # Left long sweeping antenna
    la0 = pose.pt(-18.0, -44.0, 8.0)
    la1 = pose.pt(-38.0, -63.0 + wiggle * 0.5, 11.0)
    la2 = pose.pt(-63.0, -72.0 + wiggle, 14.0)
    # Right arched bent-down antenna (exact silhouette from photo!)
    ra0 = pose.pt(18.0, -44.0, 8.0)
    ra1 = pose.pt(36.0, -68.0 - wiggle * 0.4, 11.0)
    ra2 = pose.pt(55.0, -54.0 - wiggle * 0.8, 12.0)

    ant_pen = QPen(_c("#5B331C"), 3.0 * s)
    ant_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(ant_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for a0, a1, a2 in ((la0, la1, la2), (ra0, ra1, ra2)):
        ap = QPainterPath()
        ap.moveTo(a0)
        ap.quadTo(a1, a2)
        painter.drawPath(ap)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#4A2714"))
        painter.drawEllipse(a2, 2.7 * s, 2.3 * s)
        painter.setPen(ant_pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

    # Full 360-deg fuzzy caramel chenille plush ring framing the circular OLED opening!
    # Built with OddEvenFill so Orbi's glossy OLED screen sits cleanly inside the plush hole.
    suit = QPainterPath()
    suit.setFillRule(Qt.FillRule.OddEvenFill)

    # Outer fluffy scalloped silhouette wrapping past Orbi's 44px sphere
    outer_n = 56
    for i in range(outer_n):
        ang = (i / outer_n) * math.tau
        fluff = 1.65 * math.sin(i * 3.0) + 0.85 * math.cos(i * 7.0)
        r_out = 50.0 + fluff
        ox = r_out * math.cos(ang) * s
        oy = r_out * math.sin(ang) * s
        if i == 0:
            suit.moveTo(ox, oy)
        else:
            suit.lineTo(ox, oy)
    suit.closeSubpath()

    # Inner circular face opening turning in 1:1 3D lockstep with Orbi's OLED screen!
    inner_hole = QPainterPath()
    inner_n = 48
    for i in range(inner_n):
        ang = (i / inner_n) * math.tau
        fluff_in = 0.85 * math.sin(i * 5.0)
        r_in = 34.4 + fluff_in
        ix, iy, _ = pose.proj(r_in * math.cos(ang), r_in * math.sin(ang), 27.6)
        if i == 0:
            inner_hole.moveTo(ix, iy)
        else:
            inner_hole.lineTo(ix, iy)
    inner_hole.closeSubpath()
    suit.addPath(inner_hole)

    hl = pose.pt(-16.0, -24.0, 26.0)
    fgrad = QRadialGradient(hl, 74.0 * s)
    fgrad.setColorAt(0.0, _c("#F5B67A"))
    fgrad.setColorAt(0.42, _c("#D68449"))
    fgrad.setColorAt(0.82, _c("#A65627"))
    fgrad.setColorAt(1.0, _c("#7C3C18"))
    painter.setPen(QPen(_c("#7C3C18", 160), 0.9 * s))
    painter.setBrush(QBrush(fgrad))
    painter.drawPath(suit)

    # Subtle chenille fleece texture flecks around the plush ring
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(32):
        ang = (i / 32.0) * math.tau
        r_mid = 41.5 + (i % 3 - 1) * 2.2
        fx, fy, fz = pose.proj(r_mid * math.cos(ang), r_mid * math.sin(ang), 18.0)
        if fz > -4.0:
            col = _c("#FDE3C3", 95) if i % 2 == 0 else _c("#7C3C18", 75)
            painter.setBrush(col)
            painter.drawEllipse(QPointF(fx, fy), 2.1 * s, 1.5 * s)

    # Inner dark shadow lip around the plush face opening
    painter.setPen(QPen(QColor(35, 16, 6, 135), 1.6 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(inner_hole)

    # Cute waving black stick arms
    _, _, rz = pose.proj(58.0, 10.0, 10.0)
    if rz >= 0.0:
        _draw_cockroach_arm(painter, pose, 1)
    _draw_cockroach_arm(painter, pose, -1)


# =============================================================================
# 12. WESTERN COWBOY / ACE HAT (牛仔帽 — 1:1 saddle-brim & Ace beads/medallions)
# =============================================================================

def _draw_cowboy_brim(painter: QPainter, pose: HeadPose3D, is_back: bool) -> None:
    """True 3D saddle-shaped Western cowboy brim: curls UP at left/right sides, dips in front!"""
    s = pose.s
    steps = 52
    y_base = -24.5
    r_in = 36.2
    r_out = 58.0
    outer_ring: list[tuple[float, float, float, float]] = []
    inner_ring: list[tuple[float, float, float, float]] = []
    for i in range(steps):
        az = (i / steps) * math.tau
        ca = math.cos(az)
        sa = math.sin(az)
        # Saddle curl: sides (|cos|≈1) curl sharply upward (-11), front/back dip smoothly (+5)
        saddle = -11.5 * (ca * ca) + 5.2 * sa + 2.5
        ox, oy, oz = pose.proj(r_out * ca, y_base + saddle, r_out * sa)
        ix, iy, iz = pose.proj(r_in * ca, y_base - 1.5, r_in * sa)
        outer_ring.append((ox, oy, oz, az))
        inner_ring.append((ix, iy, iz, az))

    outer_front, outer_back = _extract_front_rim_arc(outer_ring)
    inner_front, inner_back = _extract_front_rim_arc(inner_ring)

    if is_back:
        poly = list(outer_back) + list(reversed(inner_back))
        p = QPainterPath()
        p.moveTo(poly[0][0], poly[0][1])
        for px, py in poly[1:]:
            p.lineTo(px, py)
        p.closeSubpath()
        painter.setPen(QPen(_c("#6B2F0C", 185), 1.1 * s))
        painter.setBrush(_c("#964917"))
        painter.drawPath(p)

        hole = QPainterPath()
        full_in = list(inner_front) + list(reversed(inner_back))
        hole.moveTo(full_in[0][0], full_in[0][1])
        for px, py in full_in[1:]:
            hole.lineTo(px, py)
        hole.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#4A2008", 230))
        painter.drawPath(hole)
        return

    poly = list(outer_front) + list(reversed(inner_front))
    p = QPainterPath()
    p.moveTo(poly[0][0], poly[0][1])
    for px, py in poly[1:]:
        p.lineTo(px, py)
    p.closeSubpath()
    grad = QLinearGradient(-55.0 * s, -34.0 * s, 55.0 * s, -14.0 * s)
    grad.setColorAt(0.0, _c("#D9822B"))
    grad.setColorAt(0.45, _c("#B85B1C"))
    grad.setColorAt(1.0, _c("#7C360C"))
    painter.setPen(QPen(_c("#5C2608", 195), 1.1 * s))
    painter.setBrush(QBrush(grad))
    painter.drawPath(p)

    # Thick warm suede brim edge lip
    lip = QPainterPath()
    lip.moveTo(outer_front[0][0], outer_front[0][1] + 1.1 * s)
    for px, py in outer_front[1:]:
        lip.lineTo(px, py + 1.1 * s)
    lpen = QPen(_c("#612909", 215), 1.8 * s)
    lpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(lpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(lip)


def _cowboy_back(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_cowboy_brim(painter, pose, is_back=True)


def _cowboy_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.4, lat_side=1.10, arch_front=0.06, strength=1.12)


def _cowboy_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    y_base = -24.5
    r_base = 36.2

    _draw_cowboy_brim(painter, pose, is_back=False)

    # Pinched-top Western suede crown (twin subtle peaks with center valley crease!)
    base_ring = [
        (pose.proj(r_base * math.cos(i * math.tau / 44), y_base - 2.0, r_base * math.sin(i * math.tau / 44)) + (0.0,))
        for i in range(44)
    ]
    front_base, _ = _extract_front_rim_arc(base_ring)
    slices = [
        (-34.0, 34.0),
        (-44.0, 29.8),
        (-53.0, 23.5),
        (-59.5, 14.5),
    ]
    crown = _dome_silhouette_path(pose, front_base, slices, (0.0, -61.5, -2.0))
    hl = pose.pt(-12.0, -52.0, 18.0)
    cgrad = QRadialGradient(hl, 52.0 * s)
    cgrad.setColorAt(0.0, _c("#E89B48"))
    cgrad.setColorAt(0.48, _c("#C26622"))
    cgrad.setColorAt(1.0, _c("#7C360C"))
    painter.setPen(QPen(_c("#5C2608", 180), 1.0 * s))
    painter.setBrush(QBrush(cgrad))
    painter.drawPath(crown)

    # Classic Western central pinch-crease shading on upper crown
    crease = QPainterPath()
    crease.moveTo(pose.pt(-6.0, -58.5, 8.0))
    crease.quadTo(pose.pt(0.0, -54.5, 16.0), pose.pt(6.0, -58.5, 8.0))
    cpen = QPen(_c("#6B2D08", 130), 2.2 * s)
    cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(cpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(crease)

    # 3D-wrapped black leather hatband around crown base
    band_bot = [
        (pose.proj((r_base + 0.5) * math.cos(i * math.tau / 44), y_base - 2.2, (r_base + 0.5) * math.sin(i * math.tau / 44)) + (0.0,))
        for i in range(44)
    ]
    band_top = [
        (pose.proj(34.5 * math.cos(i * math.tau / 44), y_base - 11.2, 34.5 * math.sin(i * math.tau / 44)) + (0.0,))
        for i in range(44)
    ]
    fb, _ = _extract_front_rim_arc(band_bot)
    ft, _ = _extract_front_rim_arc(band_top)
    band = QPainterPath()
    band.moveTo(fb[0][0], fb[0][1])
    for px, py in fb[1:]:
        band.lineTo(px, py)
    for px, py in reversed(ft):
        band.lineTo(px, py)
    band.closeSubpath()
    painter.setPen(QPen(_c("#0F172A", 190), 0.9 * s))
    painter.setBrush(_c("#1E1B18"))
    painter.drawPath(band)

    # Iconic Ace-style red wooden beads & dual blue/white smiling-frowning medallions (depth-sorted!)
    ornaments: list[tuple[float, str, float, float, float]] = []
    # Red beads
    for deg in (32, 90, 148):
        az = math.radians(deg)
        px, py, pz = pose.proj(37.5 * math.cos(az), y_base - 6.8, 37.5 * math.sin(az))
        if pz > 2.0:
            ornaments.append((pz, "bead", px, py, deg))
    # Dual blue/white metallic face medallions (left = sad/frown, right = happy/smile like photo!)
    for deg, kind in ((62, "smile"), (118, "sad")):
        az = math.radians(deg)
        px, py, pz = pose.proj(38.2 * math.cos(az), y_base - 7.2, 38.2 * math.sin(az))
        if pz > 4.0:
            ornaments.append((pz, kind, px, py, deg))

    ornaments.sort(key=lambda t: t[0])
    for pz, kind, px, py, deg in ornaments:
        fs = max(0.55, min(1.0, pz / 36.0))
        if kind == "bead":
            br = 5.4 * s
            bg = QRadialGradient(QPointF(px - 1.6 * s, py - 1.8 * s), br * 1.55)
            bg.setColorAt(0.0, _c("#FCA5A5"))
            bg.setColorAt(0.4, _c("#EF4444"))
            bg.setColorAt(1.0, _c("#991B1B"))
            painter.setPen(QPen(_c("#7F1D1D", 170), 0.8 * s))
            painter.setBrush(QBrush(bg))
            painter.drawEllipse(QPointF(px, py), br * fs, br)
        else:
            # Blue-and-white metallic Ace face medallion with chrome rim
            mr_x = 9.4 * fs * s
            mr_y = 8.6 * s
            painter.setPen(QPen(_c("#E2E8F0"), 1.6 * s))
            painter.setBrush(_c("#2563EB"))
            painter.drawEllipse(QPointF(px, py), mr_x, mr_y)
            # Lower white mouth grin/frown
            mouth = QPainterPath()
            if kind == "smile":
                mouth.moveTo(px - mr_x * 0.65, py + 0.5 * s)
                mouth.quadTo(px, py + mr_y * 0.92, px + mr_x * 0.65, py + 0.5 * s)
                mouth.closeSubpath()
            else:
                mouth.moveTo(px - mr_x * 0.62, py + mr_y * 0.52)
                mouth.quadTo(px, py - mr_y * 0.25, px + mr_x * 0.62, py + mr_y * 0.52)
                mouth.closeSubpath()
            painter.setPen(QPen(_c("#0F172A", 180), 0.7 * s))
            painter.setBrush(_c("#F8FAFC"))
            painter.drawPath(mouth)
            # Little white/dark eyes on medallion
            for es in (-1, 1):
                painter.setPen(QPen(_c("#F8FAFC"), 1.2 * s))
                painter.drawLine(
                    QPointF(px + es * mr_x * 0.22, py - 2.6 * s),
                    QPointF(px + es * mr_x * 0.46, py - (1.4 if kind == "sad" else 3.4) * s),
                )


# =============================================================================
# 13. CHUNKY KNIT POM BEANIE (毛线帽 — 1:1 ribbed wool + pom + "Good life" patch)
# =============================================================================

def _beanie_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.6, lat_side=1.28, arch_front=0.22, drop_back=0.16)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#172554", outer_color="#1D4ED8", apex_y=-58.0)


def _beanie_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.8, lat_side=1.28, arch_front=0.22, strength=1.0)


def _beanie_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Big super-fluffy matching pale-blue fur pom-pom perched slightly back-right!
    bob = math.sin(pose.phase * 1.4) * 1.2
    px_p, py_p, _ = pose.proj(10.0 + pose.sway * 3.0, -70.5 + bob, -6.0)
    _draw_pom_pom(painter, px_p, py_p, 11.8 * s, "#F0F9FF", "#93C5FD", "#3B82F6")

    # Cozy sky-denim blue cable-knit dome hugging the sphere
    rim = _sample_rim(pose, radius=46.6, lat_side=1.28, arch_front=0.22, drop_back=0.16)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-25.0, 44.8),
        (-36.0, 41.2),
        (-47.0, 34.5),
        (-56.5, 24.5),
        (-63.0, 12.5),
    ]
    dome = _dome_silhouette_path(pose, front_rim, slices, (6.0, -65.0, -4.0))
    hl = pose.pt(-12.0, -54.0, 22.0)
    bgrad = QRadialGradient(hl, 56.0 * s)
    bgrad.setColorAt(0.0, _c("#93C5FD"))
    bgrad.setColorAt(0.45, _c("#3B82F6"))
    bgrad.setColorAt(1.0, _c("#1E40AF"))
    painter.setPen(QPen(_c("#1E3A8A", 175), 1.0 * s))
    painter.setBrush(QBrush(bgrad))
    painter.drawPath(dome)

    # Chunky vertical 3D cable-knit ribs curving up from cuff to crown!
    painter.save()
    painter.setClipPath(dome)
    for deg in range(10, 175, 14):
        az = math.radians(deg)
        rib = QPainterPath()
        started = False
        for k in range(8):
            t = k / 7.0
            lat = 1.24 * (1.0 - t) + 0.10 * t
            r_k = 46.5 * math.sin(lat)
            y_k = -22.0 - 43.0 * math.cos(lat)
            px, py, pz = pose.proj(r_k * math.cos(az) + t * 6.0, y_k, r_k * math.sin(az) - t * 4.0)
            if pz > -6.0:
                if not started:
                    rib.moveTo(px, py)
                    started = True
                else:
                    rib.lineTo(px, py)
        # Paired highlight + shadow knit ridge
        painter.setPen(QPen(_c("#1E3A8A", 110), 1.7 * s))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPath(rib)
        painter.setPen(QPen(_c("#BFDBFE", 85), 0.9 * s))
        painter.drawPath(rib.translated(1.1 * s, 0.0))
    painter.restore()

    # Thick folded-up chunky ribbed cuff wrapping snugly over temples
    cuff = _band_strip_path(pose, radius=47.8, lat_top=0.96, lat_bot=1.28, arch_front=0.22, drop_back=0.16)
    cgrad = QLinearGradient(-46.0 * s, -32.0 * s, 46.0 * s, -16.0 * s)
    cgrad.setColorAt(0.0, _c("#2563EB"))
    cgrad.setColorAt(0.38, _c("#60A5FA"))
    cgrad.setColorAt(0.75, _c("#3B82F6"))
    cgrad.setColorAt(1.0, _c("#1E3A8A"))
    painter.setPen(QPen(_c("#1E3A8A", 180), 1.0 * s))
    painter.setBrush(QBrush(cgrad))
    painter.drawPath(cuff)

    # Vertical rib lines on folded cuff
    for deg in range(10, 174, 11):
        az = math.radians(deg)
        p1x, p1y, p1z = pose.proj(*pose.rim_point(az, 48.0, 0.96, 0.22, 0.16))
        p2x, p2y, p2z = pose.proj(*pose.rim_point(az, 48.0, 1.28, 0.22, 0.16))
        if p1z > 0.0 and p2z > 0.0:
            painter.setPen(QPen(_c("#1E3A8A", 105), 1.2 * s))
            painter.drawLine(QPointF(p1x, p1y), QPointF(p2x, p2y))
            painter.setPen(QPen(_c("#DBEAFE", 70), 0.8 * s))
            painter.drawLine(QPointF(p1x + 1.0 * s, p1y), QPointF(p2x + 1.0 * s, p2y))

    # Iconic woven cream-white cloth patch ("Good life" label) stitched on front-left of cuff!
    tl = pose.pt(*pose.rim_point(math.radians(136), 48.6, 0.99, 0.22, 0.16))
    tr_p = pose.pt(*pose.rim_point(math.radians(92), 48.6, 0.99, 0.22, 0.16))
    br_p = pose.pt(*pose.rim_point(math.radians(92), 48.6, 1.24, 0.22, 0.16))
    bl = pose.pt(*pose.rim_point(math.radians(136), 48.6, 1.24, 0.22, 0.16))
    _, _, pz_lbl = pose.proj(*pose.rim_point(math.radians(114), 48.6, 1.12, 0.22, 0.16))
    if pz_lbl > 6.0:
        patch = QPainterPath()
        patch.moveTo(tl)
        patch.lineTo(tr_p)
        patch.lineTo(br_p)
        patch.lineTo(bl)
        patch.closeSubpath()
        painter.setPen(QPen(_c("#D6C7B2", 220), 0.9 * s))
        painter.setBrush(_c("#FAF6EE"))
        painter.drawPath(patch)

        # Tiny sun starburst + dark micro-script + mini red heart on the woven label
        cx_l = (tl.x() + tr_p.x() + bl.x() + br_p.x()) * 0.25
        cy_l = (tl.y() + tr_p.y() + bl.y() + br_p.y()) * 0.25
        ang_l = math.degrees(math.atan2(tr_p.y() - tl.y(), tr_p.x() - tl.x()))
        painter.save()
        painter.translate(cx_l, cy_l)
        painter.rotate(ang_l)
        # Mini sun icon on left of patch
        painter.setPen(QPen(_c("#475569", 215), 0.9 * s))
        sx_sun, sy_sun = -8.5 * s, -2.2 * s
        for k in range(6):
            a = k * (math.tau / 6.0)
            painter.drawLine(
                QPointF(sx_sun + math.cos(a) * 1.3 * s, sy_sun + math.sin(a) * 1.3 * s),
                QPointF(sx_sun + math.cos(a) * 2.9 * s, sy_sun + math.sin(a) * 2.9 * s),
            )
        # Crisp stitched script baseline representing "Good life"
        painter.setPen(QPen(_c("#334155", 225), 1.15 * s))
        painter.drawLine(QPointF(-9.5 * s, 2.8 * s), QPointF(4.8 * s, 2.8 * s))
        painter.setPen(QPen(_c("#64748B", 180), 0.95 * s))
        painter.drawLine(QPointF(-3.8 * s, -1.6 * s), QPointF(4.5 * s, -1.6 * s))
        # Tiny warm heart accent on right of patch
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#E11D48", 215))
        painter.drawEllipse(QPointF(8.2 * s, 1.8 * s), 1.8 * s, 1.8 * s)
        painter.restore()


# =============================================================================
# 14. DOCTOR DOOM HOOD + IRON MASK (毁灭博士 — 1:1 green cloak + steel mask!)
# =============================================================================

def _doom_hood_outer_pts(pose: HeadPose3D) -> list[QPointF]:
    """Pointed draped forest-green medieval cloak silhouette wrapping 360 deg around Orbi."""
    s = pose.s
    # Shift peak subtly with head turn so hood feels worn and weighty
    hx = pose.tx * 4.5 * s
    hy = pose.ty * 3.5 * s
    pts_raw = [
        (0.0 + hx * 0.5, -67.0 * s + hy * 0.4),   # Iconic pointed cloak peak
        (18.0 * s + hx * 0.3, -58.5 * s + hy * 0.3),
        (38.0 * s + hx * 0.2, -40.0 * s),
        (51.5 * s, -14.0 * s),
        (54.5 * s, 12.0 * s),
        (48.5 * s, 35.0 * s),
        (33.0 * s, 47.0 * s),
        (0.0, 50.5 * s),                           # Heavy draped bottom chin fold
        (-33.0 * s, 47.0 * s),
        (-48.5 * s, 35.0 * s),
        (-54.5 * s, 12.0 * s),
        (-51.5 * s, -14.0 * s),
        (-38.0 * s + hx * 0.2, -40.0 * s),
        (-18.0 * s + hx * 0.3, -58.5 * s + hy * 0.3),
    ]
    return [QPointF(x, y) for x, y in pts_raw]


def _smooth_closed_path(pts: list[QPointF]) -> QPainterPath:
    n = len(pts)
    p = QPainterPath()
    if n < 3:
        return p
    mid0 = QPointF((pts[-1].x() + pts[0].x()) * 0.5, (pts[-1].y() + pts[0].y()) * 0.5)
    p.moveTo(mid0)
    for i in range(n):
        cur = pts[i]
        nxt = pts[(i + 1) % n]
        mid = QPointF((cur.x() + nxt.x()) * 0.5, (cur.y() + nxt.y()) * 0.5)
        p.quadTo(cur, mid)
    p.closeSubpath()
    return p


def _doom_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    outer = _smooth_closed_path(_doom_hood_outer_pts(pose))
    bgrad = QLinearGradient(-50.0 * s, -64.0 * s, 50.0 * s, 50.0 * s)
    bgrad.setColorAt(0.0, _c("#3F5D54"))
    bgrad.setColorAt(0.5, _c("#263B35"))
    bgrad.setColorAt(1.0, _c("#13201C"))
    painter.setPen(QPen(_c("#101B18", 210), 1.1 * s))
    painter.setBrush(QBrush(bgrad))
    painter.drawPath(outer)


def _doom_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    # Deep dramatic cowl shadow around the perimeter of Orbi's face inside the green hood
    s = pose.s
    grad = QRadialGradient(pose.pt(0.0, 2.0, 32.0), 46.0 * s)
    grad.setColorAt(0.0, QColor(0, 0, 0, 0))
    grad.setColorAt(0.62, QColor(0, 0, 0, 35))
    grad.setColorAt(1.0, QColor(0, 0, 0, 170))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(grad))
    painter.drawEllipse(QPointF(0.0, 0.0), 45.0 * s, 45.0 * s)


def _doom_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. SCULPTED 3D BRUSHED-STEEL IRON MASK WITH REAL EYE SLIT CUTOUTS!
    # Orbi's glowing OLED eyes shine straight through the punched-out armored eye slits!
    mask_contour_3d = [
        (0.0, -33.5, 30.0),
        (17.5, -30.0, 28.0),
        (29.5, -18.5, 25.0),
        (34.5, -2.5, 24.0),
        (32.0, 14.0, 25.0),
        (23.5, 28.5, 27.0),
        (11.5, 36.0, 29.0),
        (0.0, 37.5, 30.0),
        (-11.5, 36.0, 29.0),
        (-23.5, 28.5, 27.0),
        (-32.0, 14.0, 25.0),
        (-34.5, -2.5, 24.0),
        (-29.5, -18.5, 25.0),
        (-17.5, -30.0, 28.0),
    ]
    mask_outer = _smooth_closed_path([pose.pt(*p) for p in mask_contour_3d])

    # Fierce angled trapezoidal eye cutouts aligned right over Orbi's real OLED eyes!
    left_eye_hole = QPainterPath()
    le_pts = [
        pose.pt(-23.5, -6.5, 33.5),
        pose.pt(-5.2, -3.5, 36.0),
        pose.pt(-6.2, 6.2, 36.0),
        pose.pt(-22.5, 5.2, 33.5),
    ]
    left_eye_hole.moveTo(le_pts[0])
    for pt in le_pts[1:]:
        left_eye_hole.lineTo(pt)
    left_eye_hole.closeSubpath()

    right_eye_hole = QPainterPath()
    re_pts = [
        pose.pt(5.2, -3.5, 36.0),
        pose.pt(23.5, -6.5, 33.5),
        pose.pt(22.5, 5.2, 33.5),
        pose.pt(6.2, 6.2, 36.0),
    ]
    right_eye_hole.moveTo(re_pts[0])
    for pt in re_pts[1:]:
        right_eye_hole.lineTo(pt)
    right_eye_hole.closeSubpath()

    mask_path = QPainterPath()
    mask_path.setFillRule(Qt.FillRule.OddEvenFill)
    mask_path.addPath(mask_outer)
    mask_path.addPath(left_eye_hole)
    mask_path.addPath(right_eye_hole)

    # Brushed chrome/steel multi-stop metallic gradient moving with 3D head pose
    m_tl = pose.pt(-26.0, -28.0, 32.0)
    m_br = pose.pt(28.0, 34.0, 28.0)
    steel_grad = QLinearGradient(m_tl, m_br)
    steel_grad.setColorAt(0.0, _c("#E2E8F0"))
    steel_grad.setColorAt(0.24, _c("#94A3B8"))
    steel_grad.setColorAt(0.46, _c("#F8FAFC"))
    steel_grad.setColorAt(0.68, _c("#64748B"))
    steel_grad.setColorAt(0.86, _c("#CBD5E1"))
    steel_grad.setColorAt(1.0, _c("#334155"))
    painter.setPen(QPen(_c("#1E293B", 230), 1.3 * s))
    painter.setBrush(QBrush(steel_grad))
    painter.drawPath(mask_path)

    # Dark armored eye-socket bevel rims around both cutouts
    painter.setPen(QPen(_c("#0F172A", 235), 1.7 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(left_eye_hole)
    painter.drawPath(right_eye_hole)

    # Fierce furrowed metallic brow ridge & cheekbone armor seams
    seam_pen = QPen(_c("#334155", 205), 1.2 * s)
    seam_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(seam_pen)
    for side in (-1, 1):
        # Upper brow plate bevel
        painter.drawLine(pose.pt(side * 4.5, -11.0, 36.5), pose.pt(side * 25.0, -13.5, 31.0))
        # Cheekbone armor line sweeping down toward jaw
        cheek = QPainterPath()
        cheek.moveTo(pose.pt(side * 29.0, 2.0, 28.5))
        cheek.lineTo(pose.pt(side * 22.0, 12.5, 32.0))
        cheek.lineTo(pose.pt(side * 14.5, 29.5, 32.0))
        painter.drawPath(cheek)

    # Sculpted 3D protruding metallic nose guard (moves prominently in 3D!)
    nose = QPainterPath()
    n_top = pose.pt(0.0, -10.5, 38.5)
    n_r = pose.pt(5.8, 12.5, 40.5)
    n_tip = pose.pt(0.0, 15.2, 42.5)
    n_l = pose.pt(-5.8, 12.5, 40.5)
    nose.moveTo(n_top)
    nose.lineTo(n_r)
    nose.lineTo(n_tip)
    nose.lineTo(n_l)
    nose.closeSubpath()
    ngrad = QLinearGradient(n_l, n_r)
    ngrad.setColorAt(0.0, _c("#F8FAFC"))
    ngrad.setColorAt(0.5, _c("#CBD5E1"))
    ngrad.setColorAt(1.0, _c("#475569"))
    painter.setPen(QPen(_c("#1E293B", 220), 1.1 * s))
    painter.setBrush(QBrush(ngrad))
    painter.drawPath(nose)

    # Stern armored mouth grille & jawline plate
    mouth_p = QPainterPath()
    mouth_p.moveTo(pose.pt(-12.5, 21.5, 35.5))
    mouth_p.lineTo(pose.pt(12.5, 21.5, 35.5))
    mouth_p.lineTo(pose.pt(10.0, 26.2, 35.0))
    mouth_p.lineTo(pose.pt(-10.0, 26.2, 35.0))
    mouth_p.closeSubpath()
    painter.setPen(QPen(_c("#1E293B", 230), 1.1 * s))
    painter.setBrush(_c("#334155"))
    painter.drawPath(mouth_p)
    # Metallic chin & mouth ridge highlight
    painter.setPen(QPen(_c("#E2E8F0", 190), 1.0 * s))
    painter.drawLine(pose.pt(-10.5, 20.0, 36.2), pose.pt(10.5, 20.0, 36.2))
    painter.drawLine(pose.pt(-7.0, 31.2, 33.5), pose.pt(7.0, 31.2, 33.5))

    # Gleaming symmetrical metallic rivets across forehead, brow, cheeks & jaw (1:1 from photo!)
    rivets_3d = [
        (-8.5, -24.5, 32.5), (8.5, -24.5, 32.5),
        (-4.5, -18.0, 35.0), (4.5, -18.0, 35.0),
        (-13.5, -11.2, 34.5), (13.5, -11.2, 34.5),
        (-21.5, -11.5, 31.5), (21.5, -11.5, 31.5),
        (-18.5, 9.5, 33.5), (18.5, 9.5, 33.5),
        (-25.5, 7.5, 30.0), (25.5, 7.5, 30.0),
        (-19.5, 20.0, 31.0), (19.5, 20.0, 31.0),
    ]
    for rx, ry, rz in rivets_3d:
        px, py, pz = pose.proj(rx, ry, rz)
        if pz > 8.0:
            painter.setPen(QPen(_c("#1E293B", 200), 0.65 * s))
            painter.setBrush(_c("#F8FAFC"))
            painter.drawEllipse(QPointF(px, py), 1.55 * s, 1.55 * s)

    # 2. HEAVY DRAPED FOREST-GREEN CLOTH HOOD WRAPPING ALL AROUND THE MASK!
    outer_hood = _smooth_closed_path(_doom_hood_outer_pts(pose))

    # Inner dark cowl opening framed closely around the steel mask (rotates slightly with head!)
    inner_cowl_3d = [
        (0.0, -35.5, 24.0),
        (22.0, -30.5, 22.0),
        (35.5, -13.0, 20.0),
        (37.5, 11.0, 20.0),
        (27.5, 31.5, 22.0),
        (0.0, 39.5, 24.0),
        (-27.5, 31.5, 22.0),
        (-37.5, 11.0, 20.0),
        (-35.5, -13.0, 20.0),
        (-22.0, -30.5, 22.0),
    ]
    inner_cowl = _smooth_closed_path([pose.pt(*p) for p in inner_cowl_3d])

    hood_ring = QPainterPath()
    hood_ring.setFillRule(Qt.FillRule.OddEvenFill)
    hood_ring.addPath(outer_hood)
    hood_ring.addPath(inner_cowl)

    hgrad = QRadialGradient(QPointF(-14.0 * s, -48.0 * s), 92.0 * s)
    hgrad.setColorAt(0.0, _c("#5C8276"))
    hgrad.setColorAt(0.45, _c("#38574E"))
    hgrad.setColorAt(0.85, _c("#223832"))
    hgrad.setColorAt(1.0, _c("#14221E"))
    painter.setPen(QPen(_c("#101C18", 210), 1.15 * s))
    painter.setBrush(QBrush(hgrad))
    painter.drawPath(hood_ring)

    # Dramatic dark inner hood lining rim & subtle green fabric fold highlight
    painter.setPen(QPen(QColor(8, 14, 12, 215), 3.0 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(inner_cowl)

    fold_pen = QPen(_c("#7CA699", 85), 2.4 * s)
    fold_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(fold_pen)
    f_arc = QPainterPath()
    f_arc.moveTo(-42.0 * s, -22.0 * s)
    f_arc.quadTo(-4.0 * s, -62.0 * s, 38.0 * s, -26.0 * s)
    painter.drawPath(f_arc)


# =============================================================================
# 15. CHRISTMAS ANTLER HAT + RUDOLPH RED NOSE (圣诞帽 — 1:1 with red nose!)
# =============================================================================

def _draw_antler(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    s = pose.s
    b0 = pose.pt(side * 25.0, -34.0, 10.0)
    b1 = pose.pt(side * 36.0, -45.0, 10.0)
    b2 = pose.pt(side * 42.0, -61.0, 8.0)
    tine1 = pose.pt(side * 29.0, -56.0, 11.0)
    tine2 = pose.pt(side * 47.0, -51.0, 9.0)

    main_pen = QPen(_c("#5C331C"), 5.6 * s)
    main_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    main_pen.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(main_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)

    ap = QPainterPath()
    ap.moveTo(b0)
    ap.quadTo(b1, b2)
    painter.drawPath(ap)

    tine_pen = QPen(_c("#6B3D22"), 4.4 * s)
    tine_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(tine_pen)
    painter.drawLine(b1, tine1)
    painter.drawLine(QPointF((b1.x() + b2.x()) * 0.52, (b1.y() + b2.y()) * 0.52), tine2)

    # Warm highlight edge along antler
    hi_pen = QPen(_c("#9C6342", 140), 1.4 * s)
    hi_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(hi_pen)
    painter.drawPath(ap.translated(-0.7 * s, -0.7 * s))


def _christmas_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    rim = _sample_rim(pose, radius=47.4, lat_side=1.22, arch_front=0.22, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#7F1D1D", outer_color="#991B1B", apex_y=-58.0)

    # Floppy left-drooping Santa hat tail + big fluffy white pom-pom swinging behind left flank!
    bob = math.sin(pose.phase * 1.5) * 1.6 + pose.sway * 4.0
    t0 = pose.pt(-24.0, -54.0, -4.0)
    t1 = pose.pt(-46.0, -58.0 + bob * 0.4, -5.0)
    t2 = pose.pt(-56.0, -35.0 + bob, -4.0)
    t3 = pose.pt(-34.0, -34.0, -4.0)
    tail = QPainterPath()
    tail.moveTo(t0)
    tail.quadTo(t1, t2)
    tail.lineTo(t3)
    tail.closeSubpath()
    painter.setPen(QPen(_c("#7F1D1D", 170), 1.0 * s))
    painter.setBrush(_c("#B91C1C"))
    painter.drawPath(tail)

    px_p, py_p, _ = pose.proj(-56.5, -34.5 + bob, -3.0)
    _draw_pom_pom(painter, px_p, py_p, 11.0 * s, "#FFFFFF", "#F1F5F9", "#CBD5E1")


def _christmas_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.4, lat_side=1.22, arch_front=0.22, strength=1.0)


def _christmas_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Crimson plush Santa hat dome (leaning slightly toward the floppy left tail)
    rim = _sample_rim(pose, radius=47.0, lat_side=1.18, arch_front=0.22, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-28.0, 43.0),
        (-39.0, 37.5),
        (-50.0, 30.0),
        (-59.0, 19.5),
        (-65.5, 10.5),
    ]
    dome = _dome_silhouette_path(pose, front_rim, slices, (-14.0, -68.5, -2.0))
    hl = pose.pt(-14.0, -56.0, 20.0)
    rgrad = QRadialGradient(hl, 58.0 * s)
    rgrad.setColorAt(0.0, _c("#FB7185"))
    rgrad.setColorAt(0.42, _c("#DC2626"))
    rgrad.setColorAt(1.0, _c("#991B1B"))
    painter.setPen(QPen(_c("#7F1D1D", 175), 1.0 * s))
    painter.setBrush(QBrush(rgrad))
    painter.drawPath(dome)

    # Mini white 6-spoke snowflake badge on left slope (rotates in 3D!)
    sfx, sfy, sfz = pose.proj(-15.5, -52.5, 25.0)
    if sfz > 4.0:
        sf_pen = QPen(_c("#FFFFFF", 240), 1.7 * s)
        sf_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(sf_pen)
        for k in range(3):
            a = k * (math.pi / 3.0)
            dx, dy = math.cos(a) * 6.0 * s, math.sin(a) * 6.0 * s
            painter.drawLine(QPointF(sfx - dx, sfy - dy), QPointF(sfx + dx, sfy + dy))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#E0F2FE"))
        painter.drawEllipse(QPointF(sfx, sfy), 2.1 * s, 2.1 * s)

    # Cute miniature Santa face ornament on upper-right slope (1:1 detail from photo!)
    msx, msy, msz = pose.proj(14.5, -53.0, 25.0)
    if msz > 4.0:
        # Fluffy tiny white beard
        painter.setPen(QPen(_c("#CBD5E1", 160), 0.7 * s))
        painter.setBrush(_c("#FFFFFF"))
        painter.drawEllipse(QPointF(msx, msy + 2.8 * s), 6.2 * s, 4.4 * s)
        # Rosy mini Santa face
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FED7AA"))
        painter.drawEllipse(QPointF(msx, msy - 0.8 * s), 4.6 * s, 3.6 * s)
        # Tiny red Santa cap & white pom
        painter.setBrush(_c("#EF4444"))
        painter.drawPie(QRectF(msx - 4.8 * s, msy - 6.8 * s, 9.6 * s, 8.2 * s), 0, 180 * 16)
        painter.setBrush(_c("#FFFFFF"))
        painter.drawEllipse(QPointF(msx - 4.8 * s, msy - 4.5 * s), 2.0 * s, 2.0 * s)
        painter.setBrush(_c("#1E293B"))
        painter.drawEllipse(QPointF(msx - 1.5 * s, msy - 0.8 * s), 0.8 * s, 0.8 * s)
        painter.drawEllipse(QPointF(msx + 1.5 * s, msy - 0.8 * s), 0.8 * s, 0.8 * s)

    # 2. Twin dark-brown reindeer antlers rising symmetrically on both sides
    antlers = sorted((-1, 1), key=lambda side: pose.proj(side * 34.0, -45.0, 10.0)[2])
    for side in antlers:
        _draw_antler(painter, pose, side)

    # 3. Thick super-fluffy snow-white sherpa fleece cuff wrapping over temples!
    cuff = _band_strip_path(pose, radius=48.4, lat_top=0.92, lat_bot=1.23, arch_front=0.22, drop_back=0.14)
    wgrad = QLinearGradient(-46.0 * s, -34.0 * s, 46.0 * s, -16.0 * s)
    wgrad.setColorAt(0.0, _c("#FFFFFF"))
    wgrad.setColorAt(0.5, _c("#F8FAFC"))
    wgrad.setColorAt(1.0, _c("#CBD5E1"))
    painter.setPen(QPen(_c("#94A3B8", 160), 0.9 * s))
    painter.setBrush(QBrush(wgrad))
    painter.drawPath(cuff)

    # Cloudy sherpa fleece scallop puffs along front cuff edge
    painter.setPen(Qt.PenStyle.NoPen)
    for deg in range(12, 172, 13):
        az = math.radians(deg)
        for lat_p in (0.94, 1.21):
            px, py, pz = pose.proj(*pose.rim_point(az, 48.8, lat_p, 0.22, 0.14))
            if pz > -2.0:
                painter.setBrush(_c("#FFFFFF" if lat_p < 1.0 else "#F1F5F9", 235))
                painter.drawEllipse(QPointF(px, py), 4.4 * s, 3.6 * s)

    # 4. Bright festive crimson ribbon bow pinned on the right side of the white fleece cuff!
    bx, by, bz = pose.proj(24.5, -31.5, 39.5)
    if bz > 4.0:
        painter.save()
        painter.translate(bx, by)
        painter.rotate(14.0)
        # Twin bow loops
        for side in (-1, 1):
            loop = QPainterPath()
            loop.moveTo(0.0, 0.0)
            loop.cubicTo(side * 6.0 * s, -8.5 * s, side * 13.5 * s, -5.5 * s, side * 11.5 * s, 1.5 * s)
            loop.cubicTo(side * 10.0 * s, 6.2 * s, side * 4.0 * s, 4.5 * s, 0.0, 1.0 * s)
            loop.closeSubpath()
            painter.setPen(QPen(_c("#991B1B", 190), 0.9 * s))
            painter.setBrush(_c("#EF4444"))
            painter.drawPath(loop)
        # Hanging ribbon tails
        for side in (-1, 1):
            tail = QPainterPath()
            tail.moveTo(side * 1.5 * s, 1.5 * s)
            tail.lineTo(side * 6.8 * s, 10.2 * s)
            tail.lineTo(side * 2.5 * s, 11.0 * s)
            tail.lineTo(0.0, 2.5 * s)
            tail.closeSubpath()
            painter.setBrush(_c("#DC2626"))
            painter.drawPath(tail)
        # Center knot
        painter.setBrush(_c("#F87171"))
        painter.drawEllipse(QPointF(0.0, 0.5 * s), 3.3 * s, 3.0 * s)
        painter.restore()

    # 5. ICONIC PLUSH RUDOLPH RED NOSE RIGHT AT THE NOSE BRIDGE (between lower eyes, above smile!)
    nx, ny, nz = pose.proj(0.0, 3.0, 38.5)
    if nz > 10.0:
        nr = 5.1 * s
        # Soft cast shadow directly onto OLED glass beneath the plush red nose
        nshad = QRadialGradient(QPointF(nx + 0.5 * s, ny + 2.0 * s), nr * 1.25)
        nshad.setColorAt(0.0, QColor(0, 0, 0, 145))
        nshad.setColorAt(1.0, QColor(0, 0, 0, 0))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(nshad))
        painter.drawEllipse(QPointF(nx + 0.5 * s, ny + 2.0 * s), nr * 1.15, nr * 0.95)

        # Tactile velvet-plush Rudolph red nose sphere
        ng = QRadialGradient(QPointF(nx - 1.6 * s, ny - 1.7 * s), nr * 1.45)
        ng.setColorAt(0.0, _c("#FF7A85"))
        ng.setColorAt(0.38, _c("#EF4444"))
        ng.setColorAt(0.80, _c("#C81E1E"))
        ng.setColorAt(1.0, _c("#881313"))
        painter.setPen(QPen(_c("#7F1D1D", 160), 0.7 * s))
        painter.setBrush(QBrush(ng))
        painter.drawEllipse(QPointF(nx, ny), nr, nr * 0.94)

        # Soft velvety sheen dot
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FFE4E6", 130))
        painter.drawEllipse(QPointF(nx - 1.6 * s, ny - 1.7 * s), 1.6 * s, 1.1 * s)


# =============================================================================
# 7. USHANKA / LEI FENG HAT (雷锋帽 — olive twill + brown sherpa + red star)
# =============================================================================

def _draw_ushanka_earflap(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    """Draped side earflap with olive-green outer twill, brown sherpa lining, and dangling tie cord."""
    s = pose.s
    sway = pose.sway * 3.0 + math.sin(pose.phase * 1.4 + side) * 1.1

    # Olive-green outer backing flap curving down and flaring gently outward
    p0 = pose.pt(side * 42.0, -21.0, 12.0)
    p1 = pose.pt(side * 50.5, -2.0, 10.0)
    p2 = pose.pt(side * 65.0 + sway * 0.4, 21.5, 6.0)
    p3 = pose.pt(side * 61.5 + sway * 0.5, 30.0, 9.0)
    p4 = pose.pt(side * 45.0 + sway * 0.3, 25.5, 16.0)
    p5 = pose.pt(side * 39.5, 6.0, 18.0)

    flap = QPainterPath()
    flap.moveTo(p0)
    flap.cubicTo(p1, p2, p3)
    flap.quadTo(p4, p5)
    flap.closeSubpath()

    og = QLinearGradient(p0, p3)
    og.setColorAt(0.0, _c("#68845A"))
    og.setColorAt(0.55, _c("#4E6842"))
    og.setColorAt(1.0, _c("#374C2E"))
    painter.setPen(QPen(_c("#2C3D24", 190), 1.0 * s))
    painter.setBrush(QBrush(og))
    painter.drawPath(flap)

    # Thick brown sherpa fleece inner lining along the forward/lower side of the flap
    f0 = pose.pt(side * 40.5, -17.0, 16.0)
    f1 = pose.pt(side * 45.5, 1.0, 16.5)
    f2 = pose.pt(side * 58.0 + sway * 0.4, 22.0, 13.0)
    f3 = pose.pt(side * 55.0 + sway * 0.45, 29.0, 15.0)
    f4 = pose.pt(side * 42.5 + sway * 0.25, 22.5, 21.0)
    f5 = pose.pt(side * 37.5, 4.0, 21.5)

    fur = QPainterPath()
    fur.moveTo(f0)
    fur.cubicTo(f1, f2, f3)
    fur.quadTo(f4, f5)
    fur.closeSubpath()

    fg = QLinearGradient(f0, f3)
    fg.setColorAt(0.0, _c("#965E40"))
    fg.setColorAt(0.5, _c("#74442B"))
    fg.setColorAt(1.0, _c("#4F2C19"))
    painter.setPen(QPen(_c("#422312", 160), 0.8 * s))
    painter.setBrush(QBrush(fg))
    painter.drawPath(fur)

    # Scalloped sherpa fleece puffs along flap edge
    painter.setPen(Qt.PenStyle.NoPen)
    for frac in (0.18, 0.42, 0.66, 0.88):
        fx = side * (41.0 + frac * 17.0) + sway * 0.35 * frac
        fy = -12.0 + frac * 39.0
        fz = 18.0 - frac * 3.0
        px, py, _ = pose.proj(fx, fy, fz)
        painter.setBrush(_c("#8A5438", 230))
        painter.drawEllipse(QPointF(px, py), 3.4 * s, 3.0 * s)

    # Playful olive fabric tie-cord trailing out from earflap tip
    c0 = pose.pt(side * 60.5 + sway * 0.45, 27.5, 8.0)
    c1 = pose.pt(side * 71.0 + sway * 0.8, 32.5, 6.0)
    c2 = pose.pt(side * 78.5 + sway * 1.1, 29.0, 5.0)
    cord = QPainterPath()
    cord.moveTo(c0)
    cord.quadTo(c1, c2)
    cpen = QPen(_c("#567049"), 2.4 * s)
    cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(cpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(cord)
    painter.setPen(QPen(_c("#84A173", 140), 0.8 * s))
    painter.drawPath(cord)


def _ushanka_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.6, lat_side=1.18, arch_front=0.22, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#2D3D26", outer_color="#49613D", apex_y=-58.0)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 54.0, 12.0, 8.0)
        if ez < -2.0:
            _draw_ushanka_earflap(painter, pose, side)


def _ushanka_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.0, lat_side=1.18, arch_front=0.22, strength=1.15)


def _ushanka_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Olive-green twill rounded cap dome hugging upper hemisphere
    rim = _sample_rim(pose, radius=46.8, lat_side=1.16, arch_front=0.22, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-28.0, 44.2),
        (-38.0, 41.5),
        (-47.5, 35.0),
        (-55.0, 24.5),
        (-59.5, 11.5),
    ]
    dome = _dome_silhouette_path(pose, front_rim, slices, (0.0, -61.0, -1.0))
    dg = QRadialGradient(pose.pt(-14.0, -52.0, 22.0), 66.0 * s)
    dg.setColorAt(0.0, _c("#7B986A"))
    dg.setColorAt(0.45, _c("#5A754C"))
    dg.setColorAt(1.0, _c("#394E30"))
    painter.setPen(QPen(_c("#2C3E24", 185), 1.0 * s))
    painter.setBrush(QBrush(dg))
    painter.drawPath(dome)

    # Quilted radial twill crown seam lines
    seam_pen = QPen(_c("#33472A", 145), 1.2 * s)
    painter.setPen(seam_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    apex = pose.pt(0.0, -60.5, -1.0)
    for deg in (32, 72, 108, 148):
        az = math.radians(deg)
        mid = pose.pt(32.0 * math.cos(az), -46.0, 32.0 * math.sin(az))
        bot = pose.pt(*pose.rim_point(az, 46.8, 1.10, 0.22, 0.14))
        sp = QPainterPath()
        sp.moveTo(apex)
        sp.quadTo(mid, bot)
        painter.drawPath(sp)

    # 2. Draped side ear flaps (drawn in front if z >= -2)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 54.0, 12.0, 8.0)
        if ez >= -2.0:
            _draw_ushanka_earflap(painter, pose, side)

    # 3. Thick curved rectangular brown sherpa fleece front visor panel!
    top_arc: list[tuple[float, float]] = []
    bot_arc: list[tuple[float, float]] = []
    for i in range(25):
        frac = i / 24.0
        az = math.radians(34.0 + frac * 112.0)
        # Boxy rounded corners at left/right edges of the front fleece flap (exact Image 1 look)
        corner = math.sin(frac * math.pi) ** 0.28
        lat_t = 0.62 + (1.0 - corner) * 0.10
        lat_b = 1.15 - (1.0 - corner) * 0.04
        tx, ty, _ = pose.proj(*pose.rim_point(az, 51.2, lat_t, 0.16, 0.10))
        bx, by, _ = pose.proj(*pose.rim_point(az, 50.8, lat_b, 0.21, 0.10))
        top_arc.append((tx, ty))
        bot_arc.append((bx, by))

    visor = QPainterPath()
    visor.moveTo(bot_arc[0][0], bot_arc[0][1])
    for px, py in bot_arc[1:]:
        visor.lineTo(px, py)
    for px, py in reversed(top_arc):
        visor.lineTo(px, py)
    visor.closeSubpath()

    vg = QRadialGradient(pose.pt(-10.0, -40.0, 44.0), 56.0 * s)
    vg.setColorAt(0.0, _c("#A66B4B"))
    vg.setColorAt(0.45, _c("#7D4A30"))
    vg.setColorAt(0.85, _c("#5D341F"))
    vg.setColorAt(1.0, _c("#442312"))
    painter.setPen(QPen(_c("#3B1E0F", 180), 1.0 * s))
    painter.setBrush(QBrush(vg))
    painter.drawPath(visor)

    # Fluffy sherpa scallops along visor top, bottom & side edges
    painter.setPen(Qt.PenStyle.NoPen)
    for idx in range(0, len(top_arc), 2):
        painter.setBrush(_c("#965E40", 230))
        painter.drawEllipse(QPointF(top_arc[idx][0], top_arc[idx][1]), 3.5 * s, 2.8 * s)
        painter.setBrush(_c("#6C3E26", 225))
        painter.drawEllipse(QPointF(bot_arc[idx][0], bot_arc[idx][1]), 3.4 * s, 2.7 * s)
    for frac in (0.25, 0.50, 0.75):
        for end_i in (0, -1):
            ex = top_arc[end_i][0] * (1.0 - frac) + bot_arc[end_i][0] * frac
            ey = top_arc[end_i][1] * (1.0 - frac) + bot_arc[end_i][1] * frac
            painter.setBrush(_c("#7B492F", 225))
            painter.drawEllipse(QPointF(ex, ey), 3.3 * s, 3.0 * s)

    # Subtle woolly fleece curl speckles inside the brown sherpa panel
    for deg_f, lat_f, light in (
        (52, 0.90, True),
        (68, 0.82, False),
        (78, 1.03, True),
        (102, 0.84, False),
        (114, 1.02, True),
        (128, 0.91, False),
        (60, 1.04, False),
        (122, 0.82, True),
    ):
        px, py, pz = pose.proj(*pose.rim_point(math.radians(deg_f), 51.2, lat_f, 0.19, 0.10))
        if pz > 6.0:
            painter.setBrush(_c("#B87B5A" if light else "#4A2715", 105))
            painter.drawEllipse(QPointF(px, py), 2.1 * s, 1.6 * s)

    # 4. Glossy faceted 3D Crimson Red 5-Pointed Star centered on front fleece!
    sx, sy, sz = pose.proj(0.0, -37.2, 46.8)
    if sz > 8.0:
        r_out = 8.4 * s
        r_in = 3.5 * s
        # Subtle cast shadow onto brown fleece
        shad_poly = QPolygonF()
        for k in range(10):
            ang = -math.pi * 0.5 + k * (math.pi / 5.0)
            rr = r_out if k % 2 == 0 else r_in
            shad_poly.append(QPointF(sx + 0.9 * s + math.cos(ang) * rr, sy + 1.5 * s + math.sin(ang) * rr))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(25, 8, 5, 130))
        painter.drawPolygon(shad_poly)

        # Faceted 3D star triangles (alternating sunlit crimson & deep ruby facets)
        pts_star: list[QPointF] = []
        for k in range(10):
            ang = -math.pi * 0.5 + k * (math.pi / 5.0)
            rr = r_out if k % 2 == 0 else r_in
            pts_star.append(QPointF(sx + math.cos(ang) * rr, sy + math.sin(ang) * rr))

        center_pt = QPointF(sx, sy)
        for k in range(10):
            tri = QPolygonF([center_pt, pts_star[k], pts_star[(k + 1) % 10]])
            is_lit = k in (0, 1, 8, 9, 2)
            col = "#FF4254" if k in (9, 0) else ("#E11D2E" if is_lit else "#9F111E")
            painter.setBrush(_c(col))
            painter.drawPolygon(tri)

        # Crisp metallic red bevel outline & center specular star glint
        painter.setPen(QPen(_c("#7F0A15", 200), 0.75 * s))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF(pts_star))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FFE4E6", 200))
        painter.drawEllipse(QPointF(sx - 1.2 * s, sy - 1.6 * s), 1.5 * s, 1.1 * s)


# =============================================================================
# 8. LADY LIBERTY CROWN + TORCH (自由女神 — verdigris bronze, bow & glowing torch)
# =============================================================================

def _draw_liberty_torch(painter: QPainter, pose: HeadPose3D) -> None:
    """Sculpted oxidized-bronze left arm holding up the Statue of Liberty glowing torch."""
    s = pose.s
    sway = pose.sway * 2.5
    flicker = math.sin(pose.phase * 5.2) * 1.4

    # Draped verdigris sleeve & forearm extending from left flank
    arm = QPainterPath()
    arm.moveTo(pose.pt(-42.0, 22.0, 8.0))
    arm.cubicTo(pose.pt(-52.0, 26.0, 12.0), pose.pt(-59.0, 24.0, 15.0), pose.pt(-60.5 + sway * 0.3, 12.0, 17.0))
    arm.lineTo(pose.pt(-52.5 + sway * 0.25, 11.0, 16.0))
    arm.quadTo(pose.pt(-48.5, 17.0, 12.0), pose.pt(-42.0, 14.0, 8.0))
    arm.closeSubpath()
    ag = QLinearGradient(pose.pt(-60.0, 10.0, 16.0), pose.pt(-42.0, 24.0, 10.0))
    ag.setColorAt(0.0, _c("#4E8875"))
    ag.setColorAt(0.55, _c("#2F5E50"))
    ag.setColorAt(1.0, _c("#1A382E"))
    painter.setPen(QPen(_c("#12261F", 185), 0.9 * s))
    painter.setBrush(QBrush(ag))
    painter.drawPath(arm)

    # Fluted bronze torch handle rising straight up through the hand
    tx_base = -58.5 + sway * 0.35
    h0 = pose.pt(tx_base - 3.6, 16.0, 18.0)
    h1 = pose.pt(tx_base + 3.6, 16.0, 18.0)
    h2 = pose.pt(tx_base + 5.2, -16.0, 18.5)
    h3 = pose.pt(tx_base - 5.2, -16.0, 18.5)
    handle = QPolygonF([h0, h1, h2, h3])
    hg = QLinearGradient(h3, h2)
    hg.setColorAt(0.0, _c("#589480"))
    hg.setColorAt(0.45, _c("#316152"))
    hg.setColorAt(1.0, _c("#1A382F"))
    painter.setPen(QPen(_c("#11261F", 190), 0.9 * s))
    painter.setBrush(QBrush(hg))
    painter.drawPolygon(handle)

    # Sculpted bronze fingers gripping the torch shaft
    for fy in (2.5, 6.2, 9.8):
        fp = pose.pt(tx_base - 1.0, fy, 20.5)
        painter.setPen(QPen(_c("#132821", 180), 0.7 * s))
        painter.setBrush(_c("#427766"))
        painter.drawRoundedRect(QRectF(fp.x() - 4.4 * s, fp.y() - 1.5 * s, 8.8 * s, 3.0 * s), 1.4 * s, 1.4 * s)

    # Flared ornate torch gallery cup
    c_l1 = pose.pt(tx_base - 9.2, -23.5, 19.0)
    c_r1 = pose.pt(tx_base + 9.2, -23.5, 19.0)
    c_r2 = pose.pt(tx_base + 6.4, -14.5, 18.5)
    c_l2 = pose.pt(tx_base - 6.4, -14.5, 18.5)
    cup = QPolygonF([c_l1, c_r1, c_r2, c_l2])
    cg = QLinearGradient(c_l1, c_r1)
    cg.setColorAt(0.0, _c("#5A9783"))
    cg.setColorAt(0.5, _c("#326455"))
    cg.setColorAt(1.0, _c("#1B3B31"))
    painter.setPen(QPen(_c("#122720", 190), 0.95 * s))
    painter.setBrush(QBrush(cg))
    painter.drawPolygon(cup)

    # Top torch rim collar
    rim_c = pose.pt(tx_base, -23.8, 19.5)
    painter.setBrush(_c("#4D8774"))
    painter.drawRoundedRect(QRectF(rim_c.x() - 9.8 * s, rim_c.y() - 2.2 * s, 19.6 * s, 4.2 * s), 2.0 * s, 2.0 * s)

    # Warm ambient glow halo behind the sculpted golden flame
    fc = pose.pt(tx_base, -34.5, 19.0)
    halo = QRadialGradient(fc, 19.0 * s)
    halo.setColorAt(0.0, QColor(253, 224, 71, 130))
    halo.setColorAt(0.55, QColor(245, 158, 11, 55))
    halo.setColorAt(1.0, QColor(245, 158, 11, 0))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(halo))
    painter.drawEllipse(fc, 18.5 * s, 21.0 * s)

    # Sculpted golden torch flame (matches Image 2's golden flame silhouette!)
    f_bot_l = pose.pt(tx_base - 7.4, -24.5, 19.2)
    f_bot_r = pose.pt(tx_base + 7.4, -24.5, 19.2)
    f_mid_l = pose.pt(tx_base - 9.5, -34.5, 19.2)
    f_mid_r = pose.pt(tx_base + 9.2, -33.5, 19.2)
    f_tip = pose.pt(tx_base - 1.2 + flicker * 0.7, -48.5 - abs(flicker) * 0.4, 19.2)

    flame = QPainterPath()
    flame.moveTo(f_bot_l)
    flame.cubicTo(f_mid_l, pose.pt(tx_base - 6.0, -42.5, 19.2), f_tip)
    flame.cubicTo(pose.pt(tx_base + 5.5, -42.5, 19.2), f_mid_r, f_bot_r)
    flame.closeSubpath()

    fl_g = QRadialGradient(pose.pt(tx_base - 1.0, -32.0, 19.5), 18.0 * s)
    fl_g.setColorAt(0.0, _c("#FFFBEB"))
    fl_g.setColorAt(0.35, _c("#FDE047"))
    fl_g.setColorAt(0.75, _c("#F59E0B"))
    fl_g.setColorAt(1.0, _c("#B45309"))
    painter.setPen(QPen(_c("#92400E", 165), 0.85 * s))
    painter.setBrush(QBrush(fl_g))
    painter.drawPath(flame)

    # Inner bright flame tongue
    inner = QPainterPath()
    inner.moveTo(pose.pt(tx_base - 3.6, -26.0, 19.5))
    inner.quadTo(pose.pt(tx_base - 4.2, -35.0, 19.5), pose.pt(tx_base - 0.6 + flicker * 0.4, -41.5, 19.5))
    inner.quadTo(pose.pt(tx_base + 4.0, -34.0, 19.5), pose.pt(tx_base + 3.6, -26.0, 19.5))
    inner.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#FEF9C3", 190))
    painter.drawPath(inner)


def _liberty_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.6, lat_side=1.18, arch_front=0.22, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#11241D", outer_color="#23483C", apex_y=-54.0)
    _, _, tz = pose.proj(-58.0, -5.0, 16.0)
    if tz < -2.0:
        _draw_liberty_torch(painter, pose)


def _liberty_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.0, lat_side=1.18, arch_front=0.22, strength=1.15)


def _liberty_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Seven iconic Statue of Liberty radial bronze spikes fanning around the upper crown!
    spike_specs = [
        (-74.0, 26.0),
        (-50.0, 32.0),
        (-25.0, 36.0),
        (0.0, 40.0),
        (25.0, 36.0),
        (50.0, 32.0),
        (74.0, 26.0),
    ]
    for deg, length in spike_specs:
        rad = math.radians(deg)
        sa, ca = math.sin(rad), math.cos(rad)
        # Base anchored on the upper crown arch
        r_base = 44.5
        bx = sa * r_base
        by = -18.0 - ca * 30.0
        bz = 14.0 + ca * 10.0
        tx = bx + sa * length
        ty = by - ca * length
        tz = bz + 1.5
        # Perpendicular half-width at base
        hw = 6.2
        px_off = ca * hw
        py_off = sa * hw

        p_tip = pose.pt(tx, ty, tz)
        p_mid = pose.pt(bx, by, bz + 2.5)
        p_l = pose.pt(bx - px_off, by - py_off, bz - 1.0)
        p_r = pose.pt(bx + px_off, by + py_off, bz - 1.0)

        # Left sunlit faceted bronze half + right shadowed bevel half
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#4F8B78"))
        painter.drawPolygon(QPolygonF([p_l, p_mid, p_tip]))
        painter.setBrush(_c("#264F42"))
        painter.drawPolygon(QPolygonF([p_mid, p_r, p_tip]))
        painter.setPen(QPen(_c("#142C24", 190), 0.9 * s))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawPolygon(QPolygonF([p_l, p_tip, p_r]))

    # 2. Sculpted verdigris copper-green hair cap & parted wavy bangs hugging Orbi's brow
    rim = _sample_rim(pose, radius=47.0, lat_side=1.18, arch_front=0.22, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-28.0, 44.8),
        (-37.0, 42.5),
        (-45.5, 36.0),
        (-52.0, 24.5),
        (-55.5, 11.0),
    ]
    hair = _dome_silhouette_path(pose, front_rim, slices, (0.0, -56.5, 0.0))
    hg = QRadialGradient(pose.pt(-12.0, -48.0, 26.0), 64.0 * s)
    hg.setColorAt(0.0, _c("#589480"))
    hg.setColorAt(0.45, _c("#336455"))
    hg.setColorAt(1.0, _c("#1B3B31"))
    painter.setPen(QPen(_c("#122821", 190), 1.0 * s))
    painter.setBrush(QBrush(hg))
    painter.drawPath(hair)

    # Engraved wavy classical hair strand grooves along lower bangs
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for deg in range(20, 164, 14):
        az = math.radians(deg)
        w0 = pose.pt(*pose.rim_point(az, 47.4, 0.96, 0.22, 0.14))
        w1 = pose.pt(*pose.rim_point(az + 0.06, 47.6, 1.08, 0.22, 0.14))
        w2 = pose.pt(*pose.rim_point(az - 0.04, 47.5, 1.19, 0.22, 0.14))
        wp = QPainterPath()
        wp.moveTo(w0)
        wp.quadTo(w1, w2)
        painter.setPen(QPen(_c("#18352C", 160), 1.15 * s))
        painter.drawPath(wp)

    # 3. Arched pleated/ribbed Liberty Diadem crown band wrapping across the brow!
    diadem = _band_strip_path(pose, radius=49.5, lat_top=0.77, lat_bot=1.01, arch_front=0.22, drop_back=0.14)
    dg = QLinearGradient(pose.pt(-46.0, -34.0, 18.0), pose.pt(46.0, -28.0, 18.0))
    dg.setColorAt(0.0, _c("#55927E"))
    dg.setColorAt(0.45, _c("#356858"))
    dg.setColorAt(1.0, _c("#1D3E34"))
    painter.setPen(QPen(_c("#132A22", 200), 1.0 * s))
    painter.setBrush(QBrush(dg))
    painter.drawPath(diadem)

    # Crisp vertical fluted crown windows/pleats along the diadem arch
    for deg in range(18, 165, 10):
        az = math.radians(deg)
        pt_t = pose.proj(*pose.rim_point(az, 50.0, 0.80, 0.22, 0.14))
        pt_b = pose.proj(*pose.rim_point(az, 50.0, 0.99, 0.22, 0.14))
        if pt_t[2] > 4.0 and pt_b[2] > 4.0:
            painter.setPen(QPen(_c("#163128", 180), 1.25 * s))
            painter.drawLine(QPointF(pt_t[0], pt_t[1]), QPointF(pt_b[0], pt_b[1]))
            painter.setPen(QPen(_c("#73AE9B", 95), 0.7 * s))
            painter.drawLine(QPointF(pt_t[0] + 1.1 * s, pt_t[1]), QPointF(pt_b[0] + 1.1 * s, pt_b[1]))

    # 4. Oversized Sculpted Verdigris Bowknot perched on the right side of the crown!
    bx, by, bz = pose.proj(24.0, -34.0, 42.8)
    if bz > 4.0:
        painter.save()
        painter.translate(bx, by)
        painter.rotate(18.0)
        for side in (-1, 1):
            loop = QPainterPath()
            loop.moveTo(0.0, 0.0)
            loop.cubicTo(side * 6.5 * s, -12.5 * s, side * 19.5 * s, -9.5 * s, side * 17.5 * s, 1.5 * s)
            loop.cubicTo(side * 16.0 * s, 10.5 * s, side * 6.0 * s, 9.0 * s, 0.0, 2.0 * s)
            loop.closeSubpath()
            bg = QRadialGradient(QPointF(side * 7.5 * s, -3.5 * s), 16.0 * s)
            bg.setColorAt(0.0, _c("#5B9884"))
            bg.setColorAt(0.55, _c("#336656"))
            bg.setColorAt(1.0, _c("#1B3B31"))
            painter.setPen(QPen(_c("#122720", 200), 1.0 * s))
            painter.setBrush(QBrush(bg))
            painter.drawPath(loop)

            # Inner sculpted dimple crease on each bow wing
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#1C3D32", 185))
            painter.drawEllipse(QPointF(side * 9.5 * s, 0.2 * s), 4.0 * s, 2.5 * s)

        # Plump sculpted bow center knot
        kg = QRadialGradient(QPointF(-1.5 * s, -1.8 * s), 7.5 * s)
        kg.setColorAt(0.0, _c("#68A590"))
        kg.setColorAt(0.6, _c("#366B5A"))
        kg.setColorAt(1.0, _c("#1B3B31"))
        painter.setPen(QPen(_c("#122720", 200), 0.95 * s))
        painter.setBrush(QBrush(kg))
        painter.drawEllipse(QPointF(0.0, 0.5 * s), 5.6 * s, 5.2 * s)
        painter.restore()

    # 5. Raised Statue of Liberty Torch on the left side (when in front)
    _, _, tz = pose.proj(-58.0, -5.0, 16.0)
    if tz >= -2.0:
        _draw_liberty_torch(painter, pose)


# =============================================================================
# 9. WUKONG GOLDEN HEADBAND (紧箍咒 — Black Myth antiqued brushed gold)
# =============================================================================

def _draw_wukong_gold_stroke(painter: QPainter, path: QPainterPath, s: float, base_w: float, glint: float) -> None:
    """Renders a 3D cylindrical solid brushed-gold tube along any QPainterPath."""
    # 1. Dark antiqued bronze shadow outline
    p_dark = QPen(_c("#5B3808", 230), (base_w + 2.2) * s)
    p_dark.setCapStyle(Qt.PenCapStyle.RoundCap)
    p_dark.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(p_dark)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)

    # 2. Deep metallic antique gold body
    p_mid = QPen(_c("#B87E22"), base_w * s)
    p_mid.setCapStyle(Qt.PenCapStyle.RoundCap)
    p_mid.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(p_mid)
    painter.drawPath(path)

    # 3. Warm brushed satin gold upper core
    p_hi = QPen(_c("#E8BD5C"), base_w * 0.58 * s)
    p_hi.setCapStyle(Qt.PenCapStyle.RoundCap)
    p_hi.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(p_hi)
    painter.drawPath(path)

    # 4. Crisp gleaming specular gold highlight ridge
    p_spec = QPen(_c("#FFF5C8", int(185 + 55 * glint)), base_w * 0.22 * s)
    p_spec.setCapStyle(Qt.PenCapStyle.RoundCap)
    p_spec.setJoinStyle(Qt.PenJoinStyle.RoundJoin)
    painter.setPen(p_spec)
    painter.drawPath(path)


def _wukong_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Rear golden band hugging smoothly behind Orbi's upper sphere
    pts: list[QPointF] = []
    for i in range(25):
        az = math.radians(180.0 + (i / 24.0) * 180.0)
        px, py, _ = pose.proj(*pose.rim_point(az, 46.6, 1.08, 0.14, 0.16))
        pts.append(QPointF(px, py))
    path = QPainterPath()
    path.moveTo(pts[0])
    for pt in pts[1:]:
        path.lineTo(pt)
    p = QPen(_c("#7C5214", 230), 4.6 * s)
    p.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(p)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(path)


def _wukong_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Tight metallic contact shadow directly beneath the front golden circlet
    pts: list[QPointF] = []
    for i in range(28):
        az = math.radians(10.0 + (i / 27.0) * 160.0)
        px, py, _ = pose.proj(*pose.rim_point(az, 45.8, 1.12, 0.24, 0.10))
        pts.append(QPointF(px, py + 2.4 * s))
    p = QPainterPath()
    p.moveTo(pts[0])
    for pt in pts[1:]:
        p.lineTo(pt)
    pen = QPen(QColor(0, 0, 0, 115), 5.6 * s)
    pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(p)


def _wukong_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    glint = 0.5 + 0.5 * math.cos(pose.tx * 2.2)

    # Draw symmetrical left & right golden arms sweeping forward into twin inward-curling spirals!
    for side in (-1, 1):
        # 1. Temple-to-forehead fitted metallic side band
        arm_pts: list[QPointF] = []
        for i in range(15):
            frac = i / 14.0
            # Sweep from temple (az=6 deg or 174 deg) inward toward front brow (az=72 or 108 deg)
            az_deg = (6.0 + frac * 66.0) if side == 1 else (174.0 - frac * 66.0)
            az = math.radians(az_deg)
            lat = 1.07 - 0.12 * (frac ** 1.4)
            px, py, _ = pose.proj(*pose.rim_point(az, 47.2, lat, 0.20, 0.10))
            arm_pts.append(QPointF(px, py))

        arm_path = QPainterPath()
        arm_path.moveTo(arm_pts[0])
        for pt in arm_pts[1:]:
            arm_path.lineTo(pt)
        _draw_wukong_gold_stroke(painter, arm_path, s, base_w=4.4, glint=glint)

        # 2. Iconic curled inward spiral scroll ("紧箍双卷云") rising above center brow!
        # Trace a crisp 3D parametric spiral coiling inward from the end of the temple band
        scroll_pts: list[QPointF] = []
        # Anchor start smoothly onto the end of the side band
        end_az = math.radians(72.0 if side == 1 else 108.0)
        sx0, sy0, sz0 = pose.rim_point(end_az, 47.4, 0.95, 0.20, 0.10)
        # Spiral center sits proudly above the upper-center forehead
        cx = side * 14.5
        cy = -46.5
        cz = 34.5

        # Smooth entry sweep up into outer volute + tight 1.15-turn inward coil
        # Control waypoints in 3D head-local space
        raw_3d = [
            (sx0, sy0, sz0),
            (side * 12.0, -35.5, 38.8),
            (side * 4.5, -39.5, 39.2),
            (side * 4.8, -50.0, 36.2),
            (side * 13.5, -56.5, 33.5),
            (side * 23.0, -52.0, 33.8),
            (side * 24.5, -42.5, 36.0),
            (side * 17.5, -39.2, 37.8),
            (side * 12.2, -43.5, 37.2),
            (side * 14.2, -48.5, 35.8),
            (side * 18.2, -46.8, 36.2),
        ]
        for wx, wy, wz in raw_3d:
            px, py, _ = pose.proj(wx, wy, wz)
            scroll_pts.append(QPointF(px, py))

        scroll = QPainterPath()
        scroll.moveTo(scroll_pts[0])
        for i in range(1, len(scroll_pts) - 1):
            mid = QPointF(
                (scroll_pts[i].x() + scroll_pts[i + 1].x()) * 0.5,
                (scroll_pts[i].y() + scroll_pts[i + 1].y()) * 0.5,
            )
            scroll.quadTo(scroll_pts[i], mid)
        scroll.lineTo(scroll_pts[-1])

        _draw_wukong_gold_stroke(painter, scroll, s, base_w=4.3, glint=glint)


# =============================================================================
# 10. SHAUN SHEEP PLUSH HOOD (小黑羊 — fuzzy black wool sleeve + white wool cloud)
# =============================================================================

def _draw_sheep_ear(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    """Droopy floppy charcoal-black woolly sheep ear hanging gently off each side."""
    s = pose.s
    bounce = pose.sway * 3.8 + math.sin(pose.phase * 1.6 + side) * 1.4

    e0 = pose.pt(side * 44.0, -10.0, 8.0)
    e1 = pose.pt(side * 60.0, -7.0 + bounce * 0.3, 6.0)
    e2 = pose.pt(side * 73.5, 7.5 + bounce, 4.0)
    e3 = pose.pt(side * 66.5, 20.5 + bounce * 1.1, 7.0)
    e4 = pose.pt(side * 51.0, 14.5 + bounce * 0.5, 12.0)
    e5 = pose.pt(side * 43.0, 4.0, 12.0)

    ear = QPainterPath()
    ear.moveTo(e0)
    ear.cubicTo(e1, e2, e3)
    ear.quadTo(e4, e5)
    ear.closeSubpath()

    eg = QLinearGradient(e0, e3)
    eg.setColorAt(0.0, _c("#343740"))
    eg.setColorAt(0.55, _c("#1E2027"))
    eg.setColorAt(1.0, _c("#111216"))
    # Soft rim stroke so charcoal ears read clearly on dark wallpapers too
    painter.setPen(QPen(_c("#4A4F5C", 155), 1.1 * s))
    painter.setBrush(QBrush(eg))
    painter.drawPath(ear)

    # Subtle interior wool texture flecks nestled cleanly inside the ear silhouette
    painter.setPen(Qt.PenStyle.NoPen)
    for tx, ty, tz in (
        (side * 54.0, -0.5 + bounce * 0.3, 8.0),
        (side * 63.0, 6.0 + bounce * 0.7, 6.5),
        (side * 61.5, 13.5 + bounce * 0.9, 7.5),
        (side * 52.0, 8.5 + bounce * 0.4, 10.5),
    ):
        px, py, _ = pose.proj(tx, ty, tz)
        painter.setBrush(_c("#4A4F5D", 80))
        painter.drawEllipse(QPointF(px, py), 2.1 * s, 1.7 * s)


def _sheep_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Full rear fluffy charcoal-black sherpa backing behind Orbi's sphere
    back_pts: list[QPointF] = []
    for i in range(44):
        ang = (i / 44.0) * math.tau
        bump = 1.7 * math.sin(i * 5.0) + 0.8 * math.cos(i * 9.0)
        r = 50.2 + bump
        back_pts.append(QPointF(r * math.cos(ang) * s, r * math.sin(ang) * s))
    bg = QRadialGradient(QPointF(-10.0 * s, -16.0 * s), 64.0 * s)
    bg.setColorAt(0.0, _c("#32353E"))
    bg.setColorAt(0.6, _c("#1E2027"))
    bg.setColorAt(1.0, _c("#101115"))
    painter.setPen(QPen(_c("#474B57", 120), 0.9 * s))
    painter.setBrush(QBrush(bg))
    painter.drawPolygon(QPolygonF(back_pts))

    for side in (-1, 1):
        _, _, ez = pose.proj(side * 60.0, 6.0, 6.0)
        if ez < -2.0:
            _draw_sheep_ear(painter, pose, side)


def _sheep_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    # 360-deg recessed plush ring shadow around OLED glass
    s = pose.s
    ring = QPainterPath()
    for i in range(44):
        ang = (i / 44.0) * math.tau
        px, py, _ = pose.proj(35.0 * math.cos(ang), 35.0 * math.sin(ang), 26.8)
        if i == 0:
            ring.moveTo(px, py)
        else:
            ring.lineTo(px, py)
    ring.closeSubpath()
    painter.setPen(QPen(QColor(0, 0, 0, 90), 5.5 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(ring)


def _sheep_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Droopy black woolly sheep ears (drawn before or after sleeve smoothly)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 60.0, 6.0, 6.0)
        if ez >= -2.0:
            _draw_sheep_ear(painter, pose, side)

    # 2. Full 360-deg fuzzy charcoal-black sherpa wool sleeve framing Orbi's OLED face!
    suit = QPainterPath()
    suit.setFillRule(Qt.FillRule.OddEvenFill)

    outer_n = 56
    for i in range(outer_n):
        ang = (i / outer_n) * math.tau
        fluff = 1.8 * math.sin(i * 4.0) + 0.9 * math.cos(i * 7.0)
        r_out = 50.0 + fluff
        ox = r_out * math.cos(ang) * s
        oy = r_out * math.sin(ang) * s
        if i == 0:
            suit.moveTo(ox, oy)
        else:
            suit.lineTo(ox, oy)
    suit.closeSubpath()

    inner_hole = QPainterPath()
    inner_n = 48
    for i in range(inner_n):
        ang = (i / inner_n) * math.tau
        fluff_in = 0.85 * math.sin(i * 6.0)
        r_in = 34.4 + fluff_in
        ix, iy, _ = pose.proj(r_in * math.cos(ang), r_in * math.sin(ang), 27.6)
        if i == 0:
            inner_hole.moveTo(ix, iy)
        else:
            inner_hole.lineTo(ix, iy)
    inner_hole.closeSubpath()
    suit.addPath(inner_hole)

    fg = QRadialGradient(pose.pt(-14.0, -20.0, 26.0), 74.0 * s)
    fg.setColorAt(0.0, _c("#3A3E48"))
    fg.setColorAt(0.45, _c("#22252C"))
    fg.setColorAt(0.85, _c("#15171C"))
    fg.setColorAt(1.0, _c("#0D0E12"))
    painter.setPen(QPen(_c("#4D5260", 140), 1.0 * s))
    painter.setBrush(QBrush(fg))
    painter.drawPath(suit)

    # Tactile curly black wool flecks around the black plush ring
    painter.setPen(Qt.PenStyle.NoPen)
    for deg in range(15, 360, 24):
        ang = math.radians(deg)
        fx = 43.2 * math.cos(ang) * s
        fy = 43.2 * math.sin(ang) * s
        painter.setBrush(_c("#4F5464", 82))
        painter.drawEllipse(QPointF(fx, fy), 2.3 * s, 1.9 * s)

    # 3. BIG FLUFFY CREAMY-WHITE WOOL CLOUD CROWN piled on top + adorable bangs tufts!
    # Each tuple: (x, y, z, rx, ry) in 3D head-local space, sorted back-to-front by projected depth
    wool_puffs = [
        # Rear crown volume
        (-24.0, -56.0, -4.0, 13.5, 11.5),
        (0.0, -64.5, -5.0, 15.0, 12.5),
        (24.0, -56.0, -4.0, 13.5, 11.5),
        # Mid plump cloud volume
        (-33.5, -45.5, 10.0, 13.0, 11.0),
        (-16.5, -60.5, 10.0, 14.5, 12.5),
        (4.0, -63.5, 10.0, 15.0, 13.0),
        (22.5, -57.5, 10.0, 14.0, 12.0),
        (34.0, -44.5, 11.0, 12.8, 10.8),
        # Front plush wool curls & signature bangs draping gently over upper brow!
        (-28.0, -39.0, 26.0, 11.5, 9.8),
        (-13.5, -46.5, 29.0, 12.8, 10.8),
        (4.5, -48.0, 30.0, 13.5, 11.2),
        (21.0, -44.5, 28.0, 12.2, 10.5),
        (31.5, -37.0, 24.0, 10.8, 9.2),
        # Foreground hanging wool bangs tufts (exact Shaun-the-Sheep silhouette!)
        (-21.0, -31.0, 35.5, 8.8, 7.8),
        (-3.5, -35.0, 37.5, 9.6, 8.2),
        (11.5, -29.0, 37.0, 9.0, 9.2),
        (24.5, -32.0, 33.5, 8.0, 7.4),
        (-6.0, -55.0, 24.0, 12.5, 10.5),
        (14.5, -53.5, 23.0, 12.0, 10.2),
    ]
    projected_puffs: list[tuple[float, float, float, float, float]] = []
    for wx, wy, wz, rx, ry in wool_puffs:
        px, py, pz = pose.proj(wx, wy, wz)
        projected_puffs.append((pz, px, py, rx * s, ry * s))
    projected_puffs.sort(key=lambda item: item[0])

    for pz, px, py, rx, ry in projected_puffs:
        wg = QRadialGradient(QPointF(px - rx * 0.25, py - ry * 0.30), max(rx, ry) * 1.45)
        wg.setColorAt(0.0, _c("#FFFFFF"))
        wg.setColorAt(0.58, _c("#F5F3EC"))
        wg.setColorAt(0.88, _c("#DFDAD0"))
        wg.setColorAt(1.0, _c("#C7C1B5"))
        painter.setPen(QPen(_c("#B8B2A5", 115), 0.75 * s))
        painter.setBrush(QBrush(wg))
        painter.drawEllipse(QPointF(px, py), rx, ry)


# =============================================================================
# 11. OFFICER BUNNY / JUDY HOOD (警官兔 — grey plush + floppy pink ears + blue cap + carrot)
# =============================================================================

def _draw_judy_ear(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    """Long floppy plush heather-grey bunny ear with soft coral-pink fuzzy inner lining."""
    s = pose.s
    sway = pose.sway * 3.5 + math.sin(pose.phase * 1.5 + side) * 1.3

    # Outer fluffy grey floppy ear curving down along the side cheek
    p0 = pose.pt(side * 36.0, -24.0, 12.0)
    p1 = pose.pt(side * 57.5, -12.0, 12.0)
    p2 = pose.pt(side * 68.5 + sway * 0.7, 16.0, 10.0)
    p3 = pose.pt(side * 59.5 + sway * 0.8, 35.5, 13.0)
    p4 = pose.pt(side * 46.5 + sway * 0.4, 30.0, 18.0)
    p5 = pose.pt(side * 41.0, 6.0, 19.0)

    ear = QPainterPath()
    ear.moveTo(p0)
    ear.cubicTo(p1, p2, p3)
    ear.quadTo(p4, p5)
    ear.closeSubpath()

    eg = QLinearGradient(p0, p3)
    eg.setColorAt(0.0, _c("#B4BAC3"))
    eg.setColorAt(0.55, _c("#8B919B"))
    eg.setColorAt(1.0, _c("#646973"))
    painter.setPen(QPen(_c("#4F545E", 175), 1.0 * s))
    painter.setBrush(QBrush(eg))
    painter.drawPath(ear)

    # Cozy coral-pink plush inner ear lining
    i0 = pose.pt(side * 42.5, -13.0, 16.5)
    i1 = pose.pt(side * 54.0 + sway * 0.35, -3.0, 16.5)
    i2 = pose.pt(side * 60.5 + sway * 0.65, 18.5, 15.0)
    i3 = pose.pt(side * 53.5 + sway * 0.65, 27.5, 17.0)
    i4 = pose.pt(side * 45.5 + sway * 0.3, 14.0, 20.5)

    inner = QPainterPath()
    inner.moveTo(i0)
    inner.cubicTo(i1, i2, i3)
    inner.quadTo(i4, i0)
    inner.closeSubpath()

    ig = QLinearGradient(i0, i3)
    ig.setColorAt(0.0, _c("#FDB4AC"))
    ig.setColorAt(0.55, _c("#F48A80"))
    ig.setColorAt(1.0, _c("#DE6B62"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(ig))
    painter.drawPath(inner)


def _judy_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Full rear fluffy grey plush backing behind Orbi's sphere
    back_pts: list[QPointF] = []
    for i in range(44):
        ang = (i / 44.0) * math.tau
        bump = 1.5 * math.sin(i * 5.0) + 0.7 * math.cos(i * 9.0)
        r = 49.6 + bump
        back_pts.append(QPointF(r * math.cos(ang) * s, r * math.sin(ang) * s))
    bg = QRadialGradient(QPointF(-10.0 * s, -16.0 * s), 64.0 * s)
    bg.setColorAt(0.0, _c("#B2B8C2"))
    bg.setColorAt(0.6, _c("#838994"))
    bg.setColorAt(1.0, _c("#585D66"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(bg))
    painter.drawPolygon(QPolygonF(back_pts))

    # Rear royal-blue police cap shell
    rim = _sample_rim(pose, radius=48.0, lat_side=1.06, arch_front=0.20, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#172554", outer_color="#1E40AF", apex_y=-65.0)

    for side in (-1, 1):
        _, _, ez = pose.proj(side * 56.0, 10.0, 12.0)
        if ez < -2.0:
            _draw_judy_ear(painter, pose, side)


def _judy_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    # 360-deg recessed plush ring shadow around OLED face
    s = pose.s
    ring = QPainterPath()
    for i in range(44):
        ang = (i / 44.0) * math.tau
        px, py, _ = pose.proj(35.0 * math.cos(ang), 35.0 * math.sin(ang), 26.8)
        if i == 0:
            ring.moveTo(px, py)
        else:
            ring.lineTo(px, py)
    ring.closeSubpath()
    painter.setPen(QPen(QColor(0, 0, 0, 82), 5.5 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(ring)


def _judy_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Full 360-deg fuzzy heather-grey plush bunny sleeve framing Orbi's OLED face
    suit = QPainterPath()
    suit.setFillRule(Qt.FillRule.OddEvenFill)

    outer_n = 56
    for i in range(outer_n):
        ang = (i / outer_n) * math.tau
        fluff = 1.65 * math.sin(i * 4.0) + 0.8 * math.cos(i * 7.0)
        r_out = 49.4 + fluff
        ox = r_out * math.cos(ang) * s
        oy = r_out * math.sin(ang) * s
        if i == 0:
            suit.moveTo(ox, oy)
        else:
            suit.lineTo(ox, oy)
    suit.closeSubpath()

    inner_hole = QPainterPath()
    inner_n = 48
    for i in range(inner_n):
        ang = (i / inner_n) * math.tau
        fluff_in = 0.8 * math.sin(i * 6.0)
        r_in = 34.4 + fluff_in
        ix, iy, _ = pose.proj(r_in * math.cos(ang), r_in * math.sin(ang), 27.6)
        if i == 0:
            inner_hole.moveTo(ix, iy)
        else:
            inner_hole.lineTo(ix, iy)
    inner_hole.closeSubpath()
    suit.addPath(inner_hole)

    sg = QRadialGradient(pose.pt(-14.0, -18.0, 26.0), 74.0 * s)
    sg.setColorAt(0.0, _c("#C2C7D0"))
    sg.setColorAt(0.48, _c("#9398A2"))
    sg.setColorAt(0.85, _c("#6B707A"))
    sg.setColorAt(1.0, _c("#4E535C"))
    painter.setPen(QPen(_c("#4B505A", 150), 0.9 * s))
    painter.setBrush(QBrush(sg))
    painter.drawPath(suit)

    # 2. Long floppy plush grey bunny ears with pink linings (when in front)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 56.0, 10.0, 12.0)
        if ez >= -2.0:
            _draw_judy_ear(painter, pose, side)

    # 3. Tucked knitted orange carrot peeking out on the upper-left side of the blue police cap!
    cx, cy, cz = pose.proj(-27.5, -54.5, 20.0)
    if cz > -8.0:
        painter.save()
        painter.translate(cx, cy)
        painter.rotate(-22.0)
        # Green leafy carrot top sprouts
        painter.setPen(QPen(_c("#365314", 180), 0.8 * s))
        for ang_l, lx, ly in ((-28, -4.5, -13.5), (0, 0.0, -15.5), (28, 4.5, -13.5)):
            painter.save()
            painter.translate(lx * s, ly * s)
            painter.rotate(ang_l)
            painter.setBrush(_c("#84CC16"))
            painter.drawEllipse(QPointF(0.0, 0.0), 2.8 * s, 5.2 * s)
            painter.restore()
        # Plump knitted orange carrot body
        carrot = QPainterPath()
        carrot.moveTo(-6.2 * s, -10.0 * s)
        carrot.quadTo(0.0, -12.5 * s, 6.2 * s, -10.0 * s)
        carrot.quadTo(5.8 * s, 2.0 * s, 3.2 * s, 11.0 * s)
        carrot.quadTo(0.0, 13.0 * s, -3.2 * s, 11.0 * s)
        carrot.quadTo(-5.8 * s, 2.0 * s, -6.2 * s, -10.0 * s)
        carrot.closeSubpath()
        cg = QLinearGradient(-6.0 * s, 0.0, 6.0 * s, 0.0)
        cg.setColorAt(0.0, _c("#FB923C"))
        cg.setColorAt(0.55, _c("#F97316"))
        cg.setColorAt(1.0, _c("#C2410C"))
        painter.setPen(QPen(_c("#9A3412", 180), 0.9 * s))
        painter.setBrush(QBrush(cg))
        painter.drawPath(carrot)
        # Horizontal knit grooves on carrot
        painter.setPen(QPen(_c("#9A3412", 130), 0.85 * s))
        for ry in (-5.5, -1.0, 3.5, 7.5):
            w_r = 4.6 - (ry + 5.5) * 0.14
            painter.drawLine(QPointF(-w_r * s, ry * s), QPointF(w_r * s, ry * s))
        painter.restore()

    # 4. Chunky knitted royal-blue officer cap dome sitting squarely on top!
    rim = _sample_rim(pose, radius=48.2, lat_side=1.06, arch_front=0.20, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-34.0, 44.5),
        (-44.0, 40.5),
        (-54.0, 34.0),
        (-62.0, 24.0),
        (-66.5, 11.5),
    ]
    cap = _dome_silhouette_path(pose, front_rim, slices, (0.0, -68.0, 0.0))
    bg = QRadialGradient(pose.pt(-12.0, -58.0, 22.0), 66.0 * s)
    bg.setColorAt(0.0, _c("#3B82F6"))
    bg.setColorAt(0.45, _c("#1D4ED8"))
    bg.setColorAt(1.0, _c("#1E3A8A"))
    painter.setPen(QPen(_c("#172554", 190), 1.0 * s))
    painter.setBrush(QBrush(bg))
    painter.drawPath(cap)

    # Sky-cyan knitted police hatband stripe across lower cap
    stripe = _band_strip_path(pose, radius=48.8, lat_top=0.86, lat_bot=0.97, arch_front=0.20, drop_back=0.14)
    stg = QLinearGradient(pose.pt(-44.0, -38.0, 18.0), pose.pt(44.0, -36.0, 18.0))
    stg.setColorAt(0.0, _c("#38BDF8"))
    stg.setColorAt(0.55, _c("#0EA5E9"))
    stg.setColorAt(1.0, _c("#0369A1"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(stg))
    painter.drawPath(stripe)

    # Thick fuzzy royal-blue knitted brim/cuff hugging across the brow
    cuff = _band_strip_path(pose, radius=51.4, lat_top=0.93, lat_bot=1.10, arch_front=0.20, drop_back=0.14)
    cug = QLinearGradient(pose.pt(-48.0, -30.0, 22.0), pose.pt(48.0, -26.0, 22.0))
    cug.setColorAt(0.0, _c("#3B82F6"))
    cug.setColorAt(0.5, _c("#2563EB"))
    cug.setColorAt(1.0, _c("#1E3A8A"))
    painter.setPen(QPen(_c("#172554", 180), 0.95 * s))
    painter.setBrush(QBrush(cug))
    painter.drawPath(cuff)

    # Fluffy blue knit edge puffs along the cap cuff
    painter.setPen(Qt.PenStyle.NoPen)
    for deg in range(16, 168, 13):
        az = math.radians(deg)
        px, py, pz = pose.proj(*pose.rim_point(az, 51.6, 1.04, 0.20, 0.14))
        if pz > 0.0:
            painter.setBrush(_c("#2563EB", 230))
            painter.drawEllipse(QPointF(px, py), 3.8 * s, 3.0 * s)

    # 5. Shiny Golden Police Shield Badge centered on the front of the blue cap!
    bx, by, bz = pose.proj(0.0, -49.5, 41.5)
    if bz > 6.0:
        painter.save()
        painter.translate(bx, by)
        shield = QPainterPath()
        shield.moveTo(0.0, -8.5 * s)
        shield.quadTo(4.2 * s, -6.5 * s, 8.2 * s, -7.8 * s)
        shield.cubicTo(8.5 * s, -0.5 * s, 6.2 * s, 6.0 * s, 0.0, 9.2 * s)
        shield.cubicTo(-6.2 * s, 6.0 * s, -8.5 * s, -0.5 * s, -8.2 * s, -7.8 * s)
        shield.quadTo(-4.2 * s, -6.5 * s, 0.0, -8.5 * s)
        shield.closeSubpath()

        gg = QRadialGradient(QPointF(-2.5 * s, -3.0 * s), 13.0 * s)
        gg.setColorAt(0.0, _c("#FEF9C3"))
        gg.setColorAt(0.4, _c("#FACC15"))
        gg.setColorAt(0.85, _c("#CA8A04"))
        gg.setColorAt(1.0, _c("#854D0E"))
        painter.setPen(QPen(_c("#713F12", 210), 1.0 * s))
        painter.setBrush(QBrush(gg))
        painter.drawPath(shield)

        # Embossed inner gold emblem ridges
        painter.setPen(QPen(_c("#854D0E", 165), 0.85 * s))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawEllipse(QPointF(0.0, -0.5 * s), 3.6 * s, 4.0 * s)
        painter.drawLine(QPointF(0.0, -4.5 * s), QPointF(0.0, 4.5 * s))
        painter.drawLine(QPointF(-3.8 * s, -0.5 * s), QPointF(3.8 * s, -0.5 * s))
        painter.restore()


# =============================================================================
# 12. MR. POPO TURBAN + EARS + GRIN (波波先生 — white turban, cyan gem, gold hoops & lips)
# =============================================================================

def _draw_popo_ear(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    """Pointed matte-charcoal genie/elf ear with a gleaming metallic gold hoop earring."""
    s = pose.s
    p0 = pose.pt(side * 42.5, -5.0, 6.0)
    p1 = pose.pt(side * 58.0, -10.5, 4.0)
    p2 = pose.pt(side * 71.0, -16.5, 2.0)
    p3 = pose.pt(side * 61.5, 7.5, 6.0)
    p4 = pose.pt(side * 44.5, 13.5, 10.0)

    ear = QPainterPath()
    ear.moveTo(p0)
    ear.quadTo(p1, p2)
    ear.cubicTo(pose.pt(side * 68.5, -3.0, 4.0), p3, p4)
    ear.closeSubpath()

    eg = QLinearGradient(p2, p4)
    eg.setColorAt(0.0, _c("#3B3F4A"))
    eg.setColorAt(0.55, _c("#22252D"))
    eg.setColorAt(1.0, _c("#111318"))
    painter.setPen(QPen(_c("#565B69", 145), 1.0 * s))
    painter.setBrush(QBrush(eg))
    painter.drawPath(ear)

    # Subtle sculpted inner ear fold
    inner = QPainterPath()
    inner.moveTo(pose.pt(side * 46.5, -1.0, 8.5))
    inner.quadTo(pose.pt(side * 57.0, -6.5, 6.5), pose.pt(side * 63.5, -11.0, 4.5))
    painter.setPen(QPen(_c("#101116", 170), 1.6 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(inner)

    # Shiny 3D metallic golden hoop earring piercing lower lobe!
    hx, hy, _ = pose.proj(side * 53.5, 13.5, 9.5)
    painter.save()
    painter.translate(hx, hy)
    painter.rotate(side * -14.0)
    # Dark bronze outer rim
    painter.setPen(QPen(_c("#78350F", 215), 3.6 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawEllipse(QPointF(0.0, 0.0), 3.4 * s, 6.8 * s)
    # Warm gold ring body
    painter.setPen(QPen(_c("#FACC15"), 2.1 * s))
    painter.drawEllipse(QPointF(0.0, 0.0), 3.4 * s, 6.8 * s)
    # Bright specular glint on hoop
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#FEF9C3", 230))
    painter.drawEllipse(QPointF(-1.1 * s, -2.5 * s), 1.3 * s, 2.2 * s)
    painter.restore()


def _popo_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=47.0, lat_side=1.18, arch_front=0.20, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#64748B", outer_color="#CBD5E1", apex_y=-62.0)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 56.0, -2.0, 5.0)
        if ez < -2.0:
            _draw_popo_ear(painter, pose, side)


def _popo_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.0, lat_side=1.18, arch_front=0.20, strength=1.10)


def _popo_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s

    # 1. Pointed genie ears + golden hoop earrings (drawn before turban edges tuck cleanly over them)
    for side in (-1, 1):
        _, _, ez = pose.proj(side * 56.0, -2.0, 5.0)
        if ez >= -2.0:
            _draw_popo_ear(painter, pose, side)

    # 2. Sculpted layered white genie turban hugging Orbi's upper hemisphere!
    rim = _sample_rim(pose, radius=48.0, lat_side=1.20, arch_front=0.24, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-24.0, 47.0),
        (-36.0, 48.0),
        (-47.5, 43.0),
        (-56.5, 32.0),
        (-62.5, 16.0),
    ]
    turban = _dome_silhouette_path(pose, front_rim, slices, (0.0, -64.5, -1.0))
    tg = QRadialGradient(pose.pt(-14.0, -54.0, 26.0), 74.0 * s)
    tg.setColorAt(0.0, _c("#FFFFFF"))
    tg.setColorAt(0.45, _c("#F1F5F9"))
    tg.setColorAt(0.82, _c("#CBD5E1"))
    tg.setColorAt(1.0, _c("#94A3B8"))
    painter.setPen(QPen(_c("#64748B", 175), 1.0 * s))
    painter.setBrush(QBrush(tg))
    painter.drawPath(turban)

    # Signature criss-crossing silk turban wrap fold creases (clipped inside turban dome!)
    painter.save()
    painter.setClipPath(turban)
    fold_curves = [
        # Left diagonal wraps sweeping upward toward right crown
        ((-46.0, -22.0, 14.0), (-12.0, -44.0, 38.0), (36.0, -52.0, 18.0)),
        ((-44.0, -34.0, 14.0), (-8.0, -55.0, 32.0), (32.0, -58.0, 12.0)),
        # Right diagonal wraps sweeping upward toward left crown
        ((46.0, -22.0, 14.0), (10.0, -42.0, 39.0), (-34.0, -52.0, 18.0)),
        ((43.0, -35.0, 14.0), (8.0, -54.0, 32.0), (-30.0, -58.0, 12.0)),
    ]
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for p0_3d, p1_3d, p2_3d in fold_curves:
        fp = QPainterPath()
        fp.moveTo(pose.pt(*p0_3d))
        fp.quadTo(pose.pt(*p1_3d), pose.pt(*p2_3d))
        # Soft slate fold shadow
        painter.setPen(QPen(_c("#94A3B8", 160), 2.4 * s))
        painter.drawPath(fp)
        # Crisp bright satin ridge just above the shadow crease
        fp_hi = QPainterPath()
        fp_hi.moveTo(pose.pt(p0_3d[0], p0_3d[1] - 2.0, p0_3d[2]))
        fp_hi.quadTo(pose.pt(p1_3d[0], p1_3d[1] - 2.0, p1_3d[2]), pose.pt(p2_3d[0], p2_3d[1] - 2.0, p2_3d[2]))
        painter.setPen(QPen(_c("#FFFFFF", 205), 1.6 * s))
        painter.drawPath(fp_hi)
    painter.restore()

    # 3. Oval Cyan-Turquoise Cabochon Jewel in a Raised Gold Bezel (center front of turban!)
    jx, jy, jz = pose.proj(0.0, -41.5, 44.5)
    if jz > 6.0:
        # Soft drop shadow on white silk
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(30, 41, 59, 65))
        painter.drawEllipse(QPointF(jx + 0.8 * s, jy + 1.8 * s), 8.2 * s, 11.4 * s)

        # Raised metallic gold bezel setting
        bg = QLinearGradient(jx - 8.0 * s, jy - 11.0 * s, jx + 8.0 * s, jy + 11.0 * s)
        bg.setColorAt(0.0, _c("#FEF08A"))
        bg.setColorAt(0.45, _c("#EAB308"))
        bg.setColorAt(1.0, _c("#854D0E"))
        painter.setPen(QPen(_c("#713F12", 195), 0.95 * s))
        painter.setBrush(QBrush(bg))
        painter.drawEllipse(QPointF(jx, jy), 7.8 * s, 11.0 * s)

        # Luminous cyan-turquoise cabochon gem
        gg = QRadialGradient(QPointF(jx - 2.0 * s, jy - 3.0 * s), 11.5 * s)
        gg.setColorAt(0.0, _c("#CFFAFE"))
        gg.setColorAt(0.32, _c("#22D3EE"))
        gg.setColorAt(0.75, _c("#0891B2"))
        gg.setColorAt(1.0, _c("#164E63"))
        painter.setPen(QPen(_c("#0E7490", 180), 0.7 * s))
        painter.setBrush(QBrush(gg))
        painter.drawEllipse(QPointF(jx, jy), 5.9 * s, 8.9 * s)

        # Crisp glossy white specular crescent on the cyan gem
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FFFFFF", 210))
        painter.drawEllipse(QPointF(jx - 1.8 * s, jy - 3.6 * s), 1.8 * s, 3.2 * s)

    # 4. Signature Mr. Popo Coral-Red Smiling Lips + Cute Single White Tooth on OLED face!
    mx, my, mz = pose.proj(0.0, 14.8, 37.0)
    if mz > 10.0:
        # Subtle foreshortening when turning head left/right
        wx = (1.0 - 0.14 * abs(pose.tx)) * s
        painter.save()
        painter.translate(mx, my)

        # Plump outer coral-red crescent lips
        lips = QPainterPath()
        lips.moveTo(-15.5 * wx, -2.5 * s)
        lips.cubicTo(-9.0 * wx, -5.8 * s, 9.0 * wx, -5.8 * s, 15.5 * wx, -2.5 * s)
        lips.cubicTo(18.5 * wx, -0.5 * s, 17.5 * wx, 5.0 * s, 12.0 * wx, 7.2 * s)
        lips.cubicTo(5.0 * wx, 10.2 * s, -5.0 * wx, 10.2 * s, -12.0 * wx, 7.2 * s)
        lips.cubicTo(-17.5 * wx, 5.0 * s, -18.5 * wx, -0.5 * s, -15.5 * wx, -2.5 * s)
        lips.closeSubpath()

        lg = QLinearGradient(0.0, -5.5 * s, 0.0, 9.5 * s)
        lg.setColorAt(0.0, _c("#FF7A6B"))
        lg.setColorAt(0.45, _c("#EF5345"))
        lg.setColorAt(1.0, _c("#B92B20"))
        painter.setPen(QPen(_c("#7F1D1D", 185), 0.9 * s))
        painter.setBrush(QBrush(lg))
        painter.drawPath(lips)

        # Dark charcoal inner smile opening
        cavity = QPainterPath()
        cavity.moveTo(-11.2 * wx, -0.2 * s)
        cavity.quadTo(0.0, 1.8 * s, 11.2 * wx, -0.2 * s)
        cavity.cubicTo(8.0 * wx, 4.8 * s, -8.0 * wx, 4.8 * s, -11.2 * wx, -0.2 * s)
        cavity.closeSubpath()
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#12141A"))
        painter.drawPath(cavity)

        # Single cute rounded white tooth peeking on the lower-right of the grin!
        painter.setBrush(_c("#FFFFFF"))
        painter.drawRoundedRect(QRectF(4.2 * wx, 0.2 * s, 3.8 * wx, 2.9 * s), 1.3 * s, 1.3 * s)

        # Glossy lower lip catchlight
        painter.setBrush(_c("#FECACA", 115))
        painter.drawEllipse(QPointF(0.0, 6.4 * s), 6.2 * wx, 1.2 * s)
        painter.restore()


# =============================================================================
# REGISTRY & PUBLIC 3-LAYER RENDER ENTRY POINTS
# =============================================================================

_HAT_LAYERS: dict[str, tuple[Callable, Callable, Callable]] = {
    "sprout_chick": (_sprout_chick_back, _sprout_chick_shadow, _sprout_chick_front),
    "cockroach": (_cockroach_back, _cockroach_shadow, _cockroach_front),
    "cowboy": (_cowboy_back, _cowboy_shadow, _cowboy_front),
    "beanie": (_beanie_back, _beanie_shadow, _beanie_front),
    "doom": (_doom_back, _doom_shadow, _doom_front),
    "christmas": (_christmas_back, _christmas_shadow, _christmas_front),
    "ushanka": (_ushanka_back, _ushanka_shadow, _ushanka_front),
    "liberty": (_liberty_back, _liberty_shadow, _liberty_front),
    "wukong": (_wukong_back, _wukong_shadow, _wukong_front),
    "sheep": (_sheep_back, _sheep_shadow, _sheep_front),
    "judy": (_judy_back, _judy_shadow, _judy_front),
    "popo": (_popo_back, _popo_shadow, _popo_front),
}


def _pose_from_pet(pet: PetPhysics, scale: float) -> HeadPose3D:
    sway = max(-1.0, min(1.0, -pet.tilt / 14.0))
    return HeadPose3D(pet.turn_x, pet.turn_y, scale, sway=sway, phase=pet.breath_phase)


def draw_hat_back(painter: QPainter, hat_key: str, pet: PetPhysics, scale: float) -> None:
    """Layer 1: Draws rear brim / rear hood wrap / far appendages BEHIND Orbi's metallic sphere."""
    layers = _HAT_LAYERS.get(hat_key)
    if layers is None:
        return
    painter.save()
    layers[0](painter, _pose_from_pet(pet, scale))
    painter.restore()


def draw_hat_shadow(painter: QPainter, hat_key: str, pet: PetPhysics, scale: float) -> None:
    """Layer 2: Draws sphere-clipped curved ambient occlusion shadow ON Orbi's shell & top glass."""
    layers = _HAT_LAYERS.get(hat_key)
    if layers is None:
        return
    painter.save()
    layers[1](painter, _pose_from_pet(pet, scale))
    painter.restore()


def draw_hat_front(
    painter: QPainter,
    hat_key: str,
    pet: PetPhysics,
    finish: ShellFinish,  # noqa: ARG001
    scale: float,
) -> None:
    """Layer 3: Draws front 3D cap dome, wrapped cuff/brim, and foreground details IN FRONT OF sphere."""
    layers = _HAT_LAYERS.get(hat_key)
    if layers is None:
        return
    painter.save()
    layers[2](painter, _pose_from_pet(pet, scale))
    painter.restore()


# Backwards-compatible alias
def draw_hat(painter: QPainter, hat_key: str, pet: PetPhysics, finish: ShellFinish, scale: float) -> None:
    draw_hat_back(painter, hat_key, pet, scale)
    draw_hat_front(painter, hat_key, pet, finish, scale)


_ICON_CACHE: dict[tuple[str, int], QIcon] = {}


def build_hat_icon(hat_key: str, size: int = 22) -> QIcon:
    """Renders a crisp cached mini QIcon preview for each hat (used in Control Center & tray)."""
    cache_key = (hat_key, size)
    cached = _ICON_CACHE.get(cache_key)
    if cached is not None:
        return cached

    dpr = 2
    px_size = size * dpr
    img = QImage(px_size, px_size, QImage.Format.Format_ARGB32_Premultiplied)
    img.fill(Qt.GlobalColor.transparent)
    painter = QPainter(img)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)

    if hat_key == "none" or hat_key not in _HAT_LAYERS:
        c = px_size * 0.5
        r = px_size * 0.34
        grad = QRadialGradient(QPointF(c - r * 0.3, c - r * 0.3), r * 1.4)
        grad.setColorAt(0.0, _c("#E2E8F0"))
        grad.setColorAt(1.0, _c("#64748B"))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(grad))
        painter.drawEllipse(QPointF(c, c), r, r)
        painter.setBrush(_c("#0B101A"))
        painter.drawEllipse(QPointF(c, c), r * 0.72, r * 0.72)
        painter.setPen(QPen(_c("#F3F5F9"), max(1.1, r * 0.13)))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRoundedRect(QRectF(c - r * 0.40, c - r * 0.25, r * 0.25, r * 0.48), r * 0.12, r * 0.12)
        painter.drawRoundedRect(QRectF(c + r * 0.15, c - r * 0.25, r * 0.25, r * 0.48), r * 0.12, r * 0.12)
    else:
        back_fn, _, front_fn = _HAT_LAYERS[hat_key]
        s = px_size / 128.0
        y_off = px_size * 0.90
        if hat_key in ("cockroach", "doom", "sheep", "judy"):
            s = px_size / 150.0
            y_off = px_size * 0.56
        elif hat_key == "christmas":
            s = px_size / 142.0
            y_off = px_size * 0.72
        elif hat_key == "cowboy":
            s = px_size / 138.0
            y_off = px_size * 0.88
        elif hat_key == "ushanka":
            s = px_size / 156.0
            y_off = px_size * 0.70
        elif hat_key == "liberty":
            s = px_size / 164.0
            y_off = px_size * 0.78
        elif hat_key == "wukong":
            s = px_size / 118.0
            y_off = px_size * 0.98
        elif hat_key == "popo":
            s = px_size / 156.0
            y_off = px_size * 0.66
        pose = HeadPose3D(0.0, 0.08, s, sway=0.0, phase=0.0)
        painter.translate(px_size * 0.5, y_off)
        back_fn(painter, pose)
        front_fn(painter, pose)

    painter.end()
    pix = QPixmap.fromImage(img)
    pix.setDevicePixelRatio(float(dpr))
    icon = QIcon(pix)
    _ICON_CACHE[cache_key] = icon
    return icon
