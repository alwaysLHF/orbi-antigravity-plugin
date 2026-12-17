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
    "wizard": HatSpec("wizard", 46.0),
    "caishen": HatSpec("caishen", 32.0),
    "watermelon": HatSpec("watermelon", 28.0),
    "lion": HatSpec("lion", 36.0),
    "bunny": HatSpec("bunny", 48.0),
    "afro": HatSpec("afro", 34.0),
    "pineapple": HatSpec("pineapple", 40.0),
    "sprout_chick": HatSpec("sprout_chick", 42.0),
    "crown": HatSpec("crown", 30.0),
    "beret": HatSpec("beret", 28.0),
    "cockroach": HatSpec("cockroach", 38.0),
    "cowboy": HatSpec("cowboy", 28.0),
    "beanie": HatSpec("beanie", 38.0),
    "doom": HatSpec("doom", 32.0),
    "christmas": HatSpec("christmas", 38.0),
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
# 1. WIZARD HAT (魔法帽)
# =============================================================================

def _wizard_back(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_3d_brim(
        painter,
        pose,
        y_brim=-26.5,
        r_inner=35.5,
        r_outer=54.0,
        is_back=True,
        top_grad_colors=("#3B3654", "#232036", "#13111E"),
        under_color="#0D0B14",
        edge_color="#534D75",
        wavy_amp=2.2,
    )


def _wizard_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.0, lat_side=1.10, arch_front=0.14, strength=1.1)


def _wizard_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    y_brim = -26.5
    r_base = 35.5

    # Front half of the wide witch/wizard brim
    _draw_3d_brim(
        painter,
        pose,
        y_brim=y_brim,
        r_inner=r_base,
        r_outer=54.0,
        is_back=False,
        top_grad_colors=("#3E3959", "#242138", "#13111E"),
        under_color="#0E0C16",
        edge_color="#58527C",
        wavy_amp=2.2,
    )

    # Cute orange accent pips on the front half of the wavy brim (rotate in 3D!)
    for deg in (22, 65, 115, 158):
        az = math.radians(deg)
        wave = math.sin(az * 4.0) * 2.2
        px, py, pz = pose.proj(48.5 * math.cos(az), y_brim + 3.2 + wave, 48.5 * math.sin(az))
        if pz > -6.0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#FB923C"))
            painter.drawEllipse(QPointF(px, py), 2.6 * s, 2.0 * s)

    # 3D curved wizard cone (base wraps snugly over the upper sphere!)
    tip_x = 12.5 + pose.sway * 6.5
    tip_y = -85.0
    tip_z = -3.0

    # Sample cone slices bending softly toward the tip
    base_ring = []
    for i in range(44):
        az = (i / 44) * math.tau
        px, py, pz = pose.proj(r_base * math.cos(az), y_brim - 1.0, r_base * math.sin(az))
        base_ring.append((px, py, pz, az))
    front_base, _ = _extract_front_rim_arc(base_ring)

    left_edge: list[tuple[float, float]] = []
    right_edge: list[tuple[float, float]] = []
    for k in range(1, 9):
        t = k / 9.0
        cx_c = (t ** 1.7) * tip_x
        cy_c = y_brim + t * (tip_y - y_brim)
        cz_c = (t ** 1.7) * tip_z
        rk = r_base * ((1.0 - t) ** 0.92)
        bl, br = (1e9, 0.0), (-1e9, 0.0)
        for i in range(28):
            az = (i / 28) * math.tau
            px, py, _ = pose.proj(cx_c + rk * math.cos(az), cy_c, cz_c + rk * math.sin(az))
            if px < bl[0]:
                bl = (px, py)
            if px > br[0]:
                br = (px, py)
        left_edge.append(bl)
        right_edge.append(br)

    tx_p, ty_p, _ = pose.proj(tip_x, tip_y, tip_z)
    cone_pts = list(front_base) + right_edge + [(tx_p, ty_p)] + list(reversed(left_edge))
    cone = QPainterPath()
    cone.moveTo(cone_pts[0][0], cone_pts[0][1])
    for px, py in cone_pts[1:]:
        cone.lineTo(px, py)
    cone.closeSubpath()

    cone_grad = QLinearGradient(-32.0 * s, -74.0 * s, 32.0 * s, -24.0 * s)
    cone_grad.setColorAt(0.0, _c("#423D5E"))
    cone_grad.setColorAt(0.45, _c("#232036"))
    cone_grad.setColorAt(1.0, _c("#110F1B"))
    painter.setPen(QPen(_c("#56507A", 130), 0.9 * s))
    painter.setBrush(QBrush(cone_grad))
    painter.drawPath(cone)

    # 3D-wrapped orange ribbon band around the base of the cone
    band_bot = []
    band_top = []
    for i in range(44):
        az = (i / 44) * math.tau
        px1, py1, pz1 = pose.proj(35.8 * math.cos(az), y_brim - 1.2, 35.8 * math.sin(az))
        px2, py2, pz2 = pose.proj(31.5 * math.cos(az), y_brim - 9.2, 31.5 * math.sin(az))
        band_bot.append((px1, py1, pz1, az))
        band_top.append((px2, py2, pz2, az))
    fb, _ = _extract_front_rim_arc(band_bot)
    ft, _ = _extract_front_rim_arc(band_top)
    band = QPainterPath()
    band.moveTo(fb[0][0], fb[0][1])
    for px, py in fb[1:]:
        band.lineTo(px, py)
    for px, py in reversed(ft):
        band.lineTo(px, py)
    band.closeSubpath()

    bgrad = QLinearGradient(-32.0 * s, -32.0 * s, 32.0 * s, -32.0 * s)
    bgrad.setColorAt(0.0, _c("#EA580C"))
    bgrad.setColorAt(0.42, _c("#FFA347"))
    bgrad.setColorAt(1.0, _c("#9A3412"))
    painter.setPen(QPen(_c("#7C2D12", 150), 0.8 * s))
    painter.setBrush(QBrush(bgrad))
    painter.drawPath(band)

    # Front golden buckle (moves in exact 3D lockstep with Orbi's face!)
    bx, by, bz = pose.proj(0.0, y_brim - 5.2, 34.0)
    if bz > 0:
        bscale = max(0.65, pose.cy)
        painter.setPen(QPen(_c("#FEF08A"), 1.65 * s))
        painter.setBrush(_c("#1E1B2E", 205))
        painter.drawRoundedRect(
            QRectF(bx - 4.8 * bscale * s, by - 3.3 * s, 9.6 * bscale * s, 6.6 * s),
            1.6 * s,
            1.6 * s,
        )

    # Hand-stitched orange 'X' cross-lacings running up the 3D front face of the cone!
    lace_pen = QPen(_c("#FB923C", 235), 1.65 * s)
    lace_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(lace_pen)
    for idx, t in enumerate((0.29, 0.46, 0.63)):
        cx_c = (t ** 1.7) * tip_x
        cy_c = y_brim + t * (tip_y - y_brim)
        cz_c = (t ** 1.7) * tip_z
        rk = r_base * ((1.0 - t) ** 0.92) + 0.6
        hw = 5.6 - idx * 1.1
        hh = 3.2
        p1 = pose.pt(cx_c - hw, cy_c - hh, cz_c + rk)
        p2 = pose.pt(cx_c + hw, cy_c + hh, cz_c + rk)
        p3 = pose.pt(cx_c + hw, cy_c - hh, cz_c + rk)
        p4 = pose.pt(cx_c - hw, cy_c + hh, cz_c + rk)
        painter.drawLine(p1, p2)
        painter.drawLine(p3, p4)

    # Bouncy orange yarn pom-pom hanging from the bent tip
    bob = math.sin(pose.phase * 1.6) * 1.6
    px_pom, py_pom, _ = pose.proj(tip_x + 4.5, tip_y + 4.8 + bob, tip_z + 2.0)
    _draw_pom_pom(painter, px_pom, py_pom, 5.4 * s, "#FED7AA", "#FB923C", "#C2410C")


# =============================================================================
# 2. CAISHEN / FORTUNE HAT (财神帽)
# =============================================================================

def _draw_caishen_wing(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    s = pose.s
    wing_bob = math.sin(pose.phase * 1.4) * 1.2 * side
    # Stem connecting dome to inner edge of wing
    p0 = pose.pt(side * 33.0, -37.0, -2.0)
    p1 = pose.pt(side * 46.0, -37.0 + wing_bob * 0.6, -2.0)
    wx, wy, wz = pose.proj(side * 54.0, -37.0 + wing_bob, -2.0)

    # Foreshortening & subtle scaling as the wing rotates forward/behind the head
    depth_scale = max(0.76, min(1.12, 1.0 + wz * 0.0045))
    horiz_squash = max(0.55, abs(pose.cy) * 0.92 + 0.08)

    stem_pen = QPen(_c("#BE123C"), 6.6 * s * depth_scale)
    stem_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(stem_pen)
    painter.drawLine(p0, p1)

    rx = 15.8 * s * depth_scale * horiz_squash
    ry = 14.0 * s * depth_scale

    wing_grad = QRadialGradient(QPointF(wx - side * 3.0 * s, wy - 4.0 * s), 19.0 * s * depth_scale)
    wing_grad.setColorAt(0.0, _c("#FB7185"))
    wing_grad.setColorAt(0.45, _c("#E11D48"))
    wing_grad.setColorAt(1.0, _c("#881337"))
    painter.setPen(QPen(_c("#FACC15", 225), 1.4 * s))
    painter.setBrush(QBrush(wing_grad))
    painter.drawEllipse(QPointF(wx, wy), rx, ry)

    # Golden ancient coin ring (方孔钱)
    coin_rx = 9.8 * s * depth_scale * horiz_squash
    coin_ry = 8.8 * s * depth_scale
    coin_grad = QLinearGradient(wx - coin_rx, wy - coin_ry, wx + coin_rx, wy + coin_ry)
    coin_grad.setColorAt(0.0, _c("#FEF08A"))
    coin_grad.setColorAt(0.5, _c("#F59E0B"))
    coin_grad.setColorAt(1.0, _c("#B45309"))
    painter.setPen(QPen(QBrush(coin_grad), 2.7 * s * depth_scale))
    painter.setBrush(_c("#9F1239", 215))
    painter.drawEllipse(QPointF(wx, wy), coin_rx, coin_ry)

    painter.setPen(QPen(_c("#FDE047"), 1.7 * s * depth_scale))
    painter.drawLine(QPointF(wx - coin_rx * 0.92, wy), QPointF(wx + coin_rx * 0.92, wy))
    painter.drawLine(QPointF(wx, wy - coin_ry * 0.92), QPointF(wx, wy + coin_ry * 0.92))
    sq_w = 3.3 * s * depth_scale * horiz_squash
    sq_h = 3.3 * s * depth_scale
    painter.setBrush(_c("#881337"))
    painter.setPen(QPen(_c("#FEF08A"), 1.4 * s * depth_scale))
    painter.drawRect(QRectF(wx - sq_w, wy - sq_h, sq_w * 2.0, sq_h * 2.0))


def _caishen_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.4, lat_side=1.24, arch_front=0.22, drop_back=0.10)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#450A14", outer_color="#881337", apex_y=-55.0)
    # Draw whichever wing has rotated behind the head (z < 0) in the back layer!
    for side in (-1, 1):
        _, _, wz = pose.proj(side * 54.0, -37.0, -2.0)
        if wz < 0.0:
            _draw_caishen_wing(painter, pose, side)


def _caishen_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.8, lat_side=1.24, arch_front=0.22, strength=1.0)


def _caishen_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Draw wings that are at/in front of equator (z >= 0) behind the main cap edge
    for side in (-1, 1):
        _, _, wz = pose.proj(side * 54.0, -37.0, -2.0)
        if wz >= 0.0:
            _draw_caishen_wing(painter, pose, side)

    rim = _sample_rim(pose, radius=46.4, lat_side=1.24, arch_front=0.22, drop_back=0.10)
    front_rim, _ = _extract_front_rim_arc(rim)

    slices = [
        (-28.0, 42.5),
        (-38.0, 37.0),
        (-47.0, 29.0),
        (-54.5, 19.0),
        (-58.5, 9.5),
    ]
    dome = _dome_silhouette_path(pose, front_rim, slices, (0.0, -60.5, 0.0))
    hl_pt = pose.pt(-14.0, -52.0, 18.0)
    dome_grad = QRadialGradient(hl_pt, 54.0 * s)
    dome_grad.setColorAt(0.0, _c("#FF4D6D"))
    dome_grad.setColorAt(0.45, _c("#DC2626"))
    dome_grad.setColorAt(1.0, _c("#881337"))
    painter.setPen(QPen(_c("#7F1D1D", 165), 1.0 * s))
    painter.setBrush(QBrush(dome_grad))
    painter.drawPath(dome)

    # Top imperial finial knob with golden leaf motif
    kx, ky, _ = pose.proj(0.0, -62.5, 0.0)
    knob_grad = QRadialGradient(QPointF(kx - 3.0 * s, ky - 3.5 * s), 14.0 * s)
    knob_grad.setColorAt(0.0, _c("#FF6B81"))
    knob_grad.setColorAt(0.55, _c("#DC2626"))
    knob_grad.setColorAt(1.0, _c("#881337"))
    painter.setPen(QPen(_c("#FACC15", 225), 1.3 * s))
    painter.setBrush(QBrush(knob_grad))
    painter.drawEllipse(QPointF(kx, ky), 11.4 * s, 9.2 * s)

    leaf_pen = QPen(_c("#FEF08A"), 1.6 * s)
    leaf_pen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(leaf_pen)
    p_bot = pose.pt(0.0, -58.5, 10.5)
    p_top = pose.pt(0.0, -66.5, 9.5)
    p_l = pose.pt(-4.2, -64.0, 9.8)
    p_r = pose.pt(4.2, -64.0, 9.8)
    painter.drawLine(p_top, p_bot)
    painter.drawLine(p_l, p_bot)
    painter.drawLine(p_r, p_bot)

    # 3D-wrapped golden brocade forehead trim band
    trim = _band_strip_path(pose, radius=46.8, lat_top=1.06, lat_bot=1.24, arch_front=0.22, drop_back=0.10)
    gold_grad = QLinearGradient(-44.0 * s, -30.0 * s, 44.0 * s, -22.0 * s)
    gold_grad.setColorAt(0.0, _c("#A16207"))
    gold_grad.setColorAt(0.28, _c("#FEF08A"))
    gold_grad.setColorAt(0.52, _c("#F59E0B"))
    gold_grad.setColorAt(0.76, _c("#FEF08A"))
    gold_grad.setColorAt(1.0, _c("#854D0E"))
    painter.setPen(QPen(_c("#78350F", 160), 0.9 * s))
    painter.setBrush(QBrush(gold_grad))
    painter.drawPath(trim)

    # 5 luminous pearls orbiting in 3D along the golden band!
    for az_deg, pr in ((54, 2.5), (72, 2.9), (90, 3.6), (108, 2.9), (126, 2.5)):
        az = math.radians(az_deg)
        x, y, z = pose.rim_point(az, radius=47.3, lat_side=1.15, arch_front=0.22, drop_back=0.10)
        px, py, pz = pose.proj(x, y, z)
        if pz > 2.0:
            pg = QRadialGradient(QPointF(px - 0.8 * s, py - 0.9 * s), pr * 1.5 * s)
            pg.setColorAt(0.0, QColor(255, 255, 255, 255))
            pg.setColorAt(0.65, _c("#FFFDF5"))
            pg.setColorAt(1.0, _c("#D6D3D1"))
            painter.setPen(QPen(_c("#B45309", 150), 0.7 * s))
            painter.setBrush(QBrush(pg))
            painter.drawEllipse(QPointF(px, py), pr * s, pr * s)


# =============================================================================
# 3. WATERMELON BUCKET HAT (西瓜帽)
# =============================================================================

def _watermelon_back(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_3d_brim(
        painter,
        pose,
        y_brim=-26.0,
        r_inner=36.5,
        r_outer=52.5,
        is_back=True,
        top_grad_colors=("#4ADE80", "#22C55E", "#15803D"),
        under_color="#14532D",
        edge_color="#166534",
        wavy_amp=1.6,
        outer_droop=5.8,
    )


def _watermelon_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.2, lat_side=1.14, arch_front=0.10, strength=1.05)


def _watermelon_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    y_brim = -26.0
    r_base = 36.8

    # Front half of the crocheted watermelon-green bucket brim (sloped downward like a real bucket hat!)
    _draw_3d_brim(
        painter,
        pose,
        y_brim=y_brim,
        r_inner=r_base,
        r_outer=52.5,
        is_back=False,
        top_grad_colors=("#4ADE80", "#22C55E", "#15803D"),
        under_color="#14532D",
        edge_color="#166534",
        wavy_amp=1.6,
        outer_droop=5.8,
    )

    # Pale mint rind stripe hugging the base of the bucket crown
    rind_ring = []
    for i in range(44):
        az = (i / 44) * math.tau
        px, py, pz = pose.proj((r_base + 1.4) * math.cos(az), y_brim - 1.5, (r_base + 1.4) * math.sin(az))
        rind_ring.append((px, py, pz, az))
    front_rind, _ = _extract_front_rim_arc(rind_ring)
    rp = QPainterPath()
    rp.moveTo(front_rind[0][0], front_rind[0][1])
    for px, py in front_rind[1:]:
        rp.lineTo(px, py)
    rpen = QPen(_c("#DCFCE7", 235), 3.0 * s)
    rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(rpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(rp)

    # 3D flat-topped crocheted watermelon bucket crown
    base_ring = []
    for i in range(44):
        az = (i / 44) * math.tau
        px, py, pz = pose.proj(r_base * math.cos(az), y_brim - 2.2, r_base * math.sin(az))
        base_ring.append((px, py, pz, az))
    front_base, _ = _extract_front_rim_arc(base_ring)

    slices = [
        (-33.0, 35.4),
        (-42.0, 33.4),
        (-51.0, 30.8),
        (-58.5, 26.5),
        (-61.8, 19.0),
    ]
    crown = _dome_silhouette_path(pose, front_base, slices, (0.0, -62.5, 0.0))
    hl_pt = pose.pt(-12.0, -54.0, 18.0)
    red_grad = QRadialGradient(hl_pt, 50.0 * s)
    red_grad.setColorAt(0.0, _c("#FB7185"))
    red_grad.setColorAt(0.42, _c("#E11D48"))
    red_grad.setColorAt(1.0, _c("#9F1239"))
    painter.setPen(QPen(_c("#881337", 175), 1.0 * s))
    painter.setBrush(QBrush(red_grad))
    painter.drawPath(crown)

    # Subtle 3D flat-top highlight oval (strictly clipped inside crown, visible when looking straight/down!)
    if pose.ty > -0.15:
        painter.save()
        painter.setClipPath(crown)
        top_pts = [
            pose.pt(21.5 * math.cos(i * math.tau / 28), -61.5, 21.5 * math.sin(i * math.tau / 28))
            for i in range(28)
        ]
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FDA4AF", 48))
        painter.drawPolygon(QPolygonF(top_pts))
        painter.restore()

    # Horizontal 3D crochet knit lines
    painter.setPen(QPen(_c("#FFE4E6", 46), 0.9 * s))
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for ky, kr in ((-36.0, 34.8), (-45.0, 32.6), (-54.0, 29.2)):
        kring = [(pose.proj(kr * math.cos(i * math.tau / 36), ky, kr * math.sin(i * math.tau / 36)) + (0.0,)) for i in range(36)]
        kf, _ = _extract_front_rim_arc(kring)
        kp = QPainterPath()
        kp.moveTo(kf[0][0], kf[0][1])
        for px, py in kf[1:]:
            kp.lineTo(px, py)
        painter.drawPath(kp)

    # Glossy dark teardrop watermelon seeds placed around the 3D cylinder (orbit as head turns!)
    seeds_3d = [
        (35, -39.0, 34.2, -12.0),
        (64, -50.0, 31.2, -6.0),
        (90, -37.0, 34.6, 0.0),
        (116, -49.5, 31.2, 8.0),
        (145, -39.5, 34.2, 14.0),
        (52, -55.0, 28.5, -10.0),
        (128, -55.0, 28.5, 10.0),
        (12, -46.0, 32.4, -15.0),
        (168, -46.0, 32.4, 15.0),
    ]
    for deg, sy, sr, tilt_deg in seeds_3d:
        az = math.radians(deg)
        px, py, pz = pose.proj(sr * math.cos(az), sy, sr * math.sin(az))
        if pz > 8.0:
            foreshort = max(0.35, min(1.0, pz / sr))
            painter.save()
            painter.translate(px, py)
            painter.rotate(tilt_deg)
            seed = QPainterPath()
            seed.moveTo(0.0, -3.1 * s)
            seed.cubicTo(2.1 * foreshort * s, -0.4 * s, 1.8 * foreshort * s, 2.7 * s, 0.0, 2.7 * s)
            seed.cubicTo(-1.8 * foreshort * s, 2.7 * s, -2.1 * foreshort * s, -0.4 * s, 0.0, -3.1 * s)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#1F171A", 235))
            painter.drawPath(seed)
            painter.setBrush(_c("#FFFFFF", 110))
            painter.drawEllipse(QPointF(-0.3 * s, 0.2 * s), 0.5 * foreshort * s, 0.85 * s)
            painter.restore()


# =============================================================================
# 4. LION DANCE HAT (醒狮帽)
# =============================================================================

def _draw_lion_tassel(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    s = pose.s
    sway = pose.sway * 4.5
    p0 = pose.pt(side * 42.5, -14.0, 6.0)
    p1 = pose.pt(side * 46.5 + sway * 0.5, 3.0, 6.0)
    p2x, p2y, _ = pose.proj(side * 43.0 + sway, 19.0, 7.0)
    rope = QPainterPath()
    rope.moveTo(p0)
    rope.quadTo(p1, QPointF(p2x, p2y))
    rpen = QPen(_c("#F5EFE6", 230), 2.5 * s)
    rpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(rpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(rope)
    _draw_pom_pom(painter, p2x, p2y + 1.5 * s, 4.0 * s, "#FFF1F2", "#FDA4AF", "#E11D48")


def _lion_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.8, lat_side=1.28, arch_front=0.26, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#4A3F35", outer_color="#DFD5C5", apex_y=-58.0)
    for side in (-1, 1):
        _, _, tz = pose.proj(side * 43.0, 10.0, 6.0)
        if tz < 0.0:
            _draw_lion_tassel(painter, pose, side)


def _lion_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=46.0, lat_side=1.28, arch_front=0.26, strength=0.95)


def _lion_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Dangling cheek ties that are on the front side
    for side in (-1, 1):
        _, _, tz = pose.proj(side * 43.0, 10.0, 6.0)
        if tz >= 0.0:
            _draw_lion_tassel(painter, pose, side)

    # Ears & horns behind top fur silhouette, depth-sorted!
    ear_items = []
    for side in (-1, 1):
        ex, ey, ez = pose.proj(side * 31.0, -54.0, -4.0)
        ear_items.append((ez, side, ex, ey))
    ear_items.sort(key=lambda t: t[0])
    for ez, side, ex, ey in ear_items:
        dscale = max(0.82, min(1.12, 1.0 + ez * 0.003))
        painter.setPen(QPen(_c("#CFC5B4", 190), 1.0 * s))
        painter.setBrush(_c("#FFFBEB"))
        painter.drawEllipse(QPointF(ex, ey), 9.6 * s * dscale, 9.0 * s * dscale)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FDA4AF", 215))
        painter.drawEllipse(QPointF(ex + side * 0.8 * s, ey + 0.4 * s), 5.0 * s * dscale, 4.6 * s * dscale)

    # Twin curved festive golden-coral horns in 3D
    for side in (-1, 1):
        h0 = pose.pt(side * 14.0, -57.0, 4.0)
        h1 = pose.pt(side * 19.5, -67.0, 2.0)
        h2 = pose.pt(side * 18.0, -76.0, 0.0)
        h3 = pose.pt(side * 8.0, -64.0, 4.0)
        h4 = pose.pt(side * 6.5, -58.0, 6.0)
        horn = QPainterPath()
        horn.moveTo(h0)
        horn.quadTo(h1, h2)
        horn.quadTo(h3, h4)
        horn.closeSubpath()
        hgrad = QLinearGradient(h2, h0)
        hgrad.setColorAt(0.0, _c("#FEF08A"))
        hgrad.setColorAt(0.55, _c("#FB923C"))
        hgrad.setColorAt(1.0, _c("#EA580C"))
        painter.setPen(QPen(_c("#C2410C", 160), 0.9 * s))
        painter.setBrush(QBrush(hgrad))
        painter.drawPath(horn)

    # Plush white lion hood cap hugging around Orbi's sphere
    rim = _sample_rim(pose, radius=46.8, lat_side=1.28, arch_front=0.26, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-26.0, 44.5),
        (-36.0, 41.2),
        (-46.0, 34.5),
        (-55.0, 23.5),
        (-60.5, 11.5),
    ]
    cap = _dome_silhouette_path(pose, front_rim, slices, (0.0, -62.5, 0.0))
    hl_pt = pose.pt(-12.0, -54.0, 22.0)
    fur_grad = QRadialGradient(hl_pt, 54.0 * s)
    fur_grad.setColorAt(0.0, _c("#FFFFFF"))
    fur_grad.setColorAt(0.55, _c("#FAF5EB"))
    fur_grad.setColorAt(1.0, _c("#DDD2C0"))
    painter.setPen(QPen(_c("#C4B7A0", 185), 1.0 * s))
    painter.setBrush(QBrush(fur_grad))
    painter.drawPath(cap)

    # Festive red brow trim hugging the front rim
    brow = _band_strip_path(pose, radius=47.1, lat_top=1.20, lat_bot=1.28, arch_front=0.26, drop_back=0.14)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#EF4444", 230))
    painter.drawPath(brow)

    # Expressive turquoise-gold cartoon lion eyes on the 3D forehead (turn in exact sync!)
    for side in (-1, 1):
        lx, ly, lz = pose.proj(side * 13.8, -42.5, 34.0)
        if lz > 4.0:
            fs = max(0.55, min(1.05, lz / 34.0))
            painter.setPen(QPen(_c("#D97706", 205), 1.2 * s))
            painter.setBrush(_c("#FDE047"))
            painter.drawEllipse(QPointF(lx, ly), 7.8 * fs * s, 6.8 * s)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(_c("#FFFFFF"))
            painter.drawEllipse(QPointF(lx, ly), 5.9 * fs * s, 5.1 * s)
            painter.setBrush(_c("#14B8A6"))
            painter.drawEllipse(QPointF(lx, ly + 0.3 * s), 4.0 * fs * s, 3.8 * s)
            painter.setBrush(_c("#0F172A"))
            painter.drawEllipse(QPointF(lx, ly + 0.4 * s), 2.1 * fs * s, 2.1 * s)
            painter.setBrush(_c("#FFFFFF"))
            painter.drawEllipse(QPointF(lx - 1.2 * fs * s, ly - 1.0 * s), 1.1 * s, 1.1 * s)

    # Forehead golden-red pom & rosy lion nose in 3D
    px_f, py_f, pz_f = pose.proj(0.0, -56.0, 21.5)
    if pz_f > 0:
        _draw_pom_pom(painter, px_f, py_f, 4.6 * s, "#FDE68A", "#F59E0B", "#DC2626")

    nx, ny, nz = pose.proj(0.0, -35.8, 38.0)
    if nz > 4.0:
        painter.setPen(QPen(_c("#B45309", 150), 0.8 * s))
        painter.setBrush(_c("#FB7185"))
        painter.drawEllipse(QPointF(nx, ny), 4.7 * s, 3.3 * s)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FFE4E6", 190))
        painter.drawEllipse(QPointF(nx - 1.1 * s, ny - 0.8 * s), 1.5 * s, 0.9 * s)


# =============================================================================
# 5. BUNNY EARS HOOD (兔耳帽)
# =============================================================================

def _draw_bunny_ear(painter: QPainter, pose: HeadPose3D, side: int) -> None:
    s = pose.s
    ear_wave = math.sin(pose.phase * 1.35) * 3.0 + pose.sway * 7.5
    bx, by, bz = pose.proj(side * 15.5, -45.5, 4.0)
    deg = (-13.0 if side == -1 else 17.5) + ear_wave * (0.7 if side == -1 else 1.0) + pose.tx * 7.0
    dscale = max(0.84, min(1.12, 1.0 + bz * 0.004))
    ew = 10.0 * dscale
    eh = (40.0 if side == -1 else 41.5) * dscale

    painter.save()
    painter.translate(bx, by)
    painter.rotate(deg)

    outer = QPainterPath()
    outer.moveTo(-ew * 0.72 * s, 3.0 * s)
    outer.cubicTo(-ew * 1.15 * s, -eh * 0.45 * s, -ew * 0.95 * s, -eh * 0.98 * s, 0.0, -eh * s)
    outer.cubicTo(ew * 0.95 * s, -eh * 0.98 * s, ew * 1.15 * s, -eh * 0.45 * s, ew * 0.72 * s, 3.0 * s)
    outer.closeSubpath()

    ear_grad = QLinearGradient(-ew * s, -eh * s, ew * s, 0.0)
    ear_grad.setColorAt(0.0, _c("#DDD6FE"))
    ear_grad.setColorAt(0.5, _c("#B794F4"))
    ear_grad.setColorAt(1.0, _c("#7C3AED"))
    painter.setPen(QPen(_c("#6D28D9", 150), 1.0 * s))
    painter.setBrush(QBrush(ear_grad))
    painter.drawPath(outer)

    # Inner pink hollow shifts subtly with yaw to show 3D ear concavity!
    inner_shift = pose.tx * 2.2 * s
    inner = QPainterPath()
    inner.moveTo(-ew * 0.36 * s + inner_shift, -3.0 * s)
    inner.cubicTo(
        -ew * 0.56 * s + inner_shift, -eh * 0.42 * s,
        -ew * 0.44 * s + inner_shift, -eh * 0.80 * s,
        inner_shift * 0.7, -eh * 0.82 * s,
    )
    inner.cubicTo(
        ew * 0.44 * s + inner_shift, -eh * 0.80 * s,
        ew * 0.56 * s + inner_shift, -eh * 0.42 * s,
        ew * 0.36 * s + inner_shift, -3.0 * s,
    )
    inner.closeSubpath()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#FBCFE8", 232))
    painter.drawPath(inner)
    painter.restore()


def _bunny_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.6, lat_side=1.28, arch_front=0.25, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#3B0764", outer_color="#7C3AED", apex_y=-50.0)


def _bunny_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.8, lat_side=1.28, arch_front=0.25, strength=0.95)


def _bunny_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Depth-sort the two plush bunny ears back-to-front
    ears = sorted((-1, 1), key=lambda side: pose.proj(side * 15.5, -45.5, 4.0)[2])
    for side in ears:
        _draw_bunny_ear(painter, pose, side)

    # Cozy lavender knit hood wrapping past Orbi's outer edges
    rim = _sample_rim(pose, radius=46.6, lat_side=1.28, arch_front=0.25, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-24.0, 44.8),
        (-34.0, 40.5),
        (-43.0, 32.5),
        (-50.0, 20.5),
        (-53.5, 9.0),
    ]
    cap = _dome_silhouette_path(pose, front_rim, slices, (0.0, -54.8, 0.0))
    hl_pt = pose.pt(-12.0, -48.0, 22.0)
    cap_grad = QRadialGradient(hl_pt, 52.0 * s)
    cap_grad.setColorAt(0.0, _c("#EDE9FE"))
    cap_grad.setColorAt(0.45, _c("#B794F4"))
    cap_grad.setColorAt(1.0, _c("#7C3AED"))
    painter.setPen(QPen(_c("#6D28D9", 155), 1.0 * s))
    painter.setBrush(QBrush(cap_grad))
    painter.drawPath(cap)

    # Cozy scalloped yarn puffs orbiting along the 3D front rim
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#DDD6FE", 215))
    for deg in range(12, 172, 16):
        az = math.radians(deg)
        x, y, z = pose.rim_point(az, radius=47.0, lat_side=1.27, arch_front=0.25, drop_back=0.14)
        px, py, pz = pose.proj(x, y, z)
        if pz > -4.0:
            painter.drawEllipse(QPointF(px, py), 4.0 * s, 3.1 * s)

    # Sky-blue daisy flower pinned at the right ear base (moves in 3D!)
    fx, fy, fz = pose.proj(17.5, -40.5, 31.5)
    if fz > 2.0:
        painter.setPen(QPen(_c("#0284C7", 155), 0.7 * s))
        painter.setBrush(_c("#7DD3FC"))
        for i in range(5):
            ang = i * (math.tau / 5.0) - 0.3
            painter.drawEllipse(
                QPointF(fx + math.cos(ang) * 4.3 * s, fy + math.sin(ang) * 4.3 * s),
                3.2 * s,
                3.2 * s,
            )
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c("#FEF08A"))
        painter.drawEllipse(QPointF(fx, fy), 2.5 * s, 2.5 * s)


# =============================================================================
# 6. AFRO + RAINBOW HEADBAND (爆炸头)
# =============================================================================

_AFRO_PUFFS_3D: list[tuple[float, float, float, float, int]] = [
    # Ring 1 (lower crown around headband)
    (-37.0, -39.0, 12.0, 10.2, 0),
    (-26.0, -42.0, 26.0, 10.6, 1),
    (-11.0, -44.0, 34.0, 10.8, 0),
    (6.0, -44.0, 35.0, 10.8, 1),
    (22.0, -42.0, 28.0, 10.5, 0),
    (36.0, -39.0, 14.0, 10.2, 1),
    (-35.0, -40.0, -14.0, 10.6, 0),
    (35.0, -40.0, -14.0, 10.6, 1),
    (-20.0, -44.0, -28.0, 11.0, 0),
    (20.0, -44.0, -28.0, 11.0, 1),
    (0.0, -46.0, -34.0, 11.2, 0),
    # Ring 2 (mid lush curls)
    (-28.0, -53.0, 8.0, 11.0, 1),
    (-16.0, -56.0, 22.0, 11.2, 0),
    (0.0, -58.0, 26.0, 11.5, 1),
    (16.0, -56.0, 22.0, 11.2, 0),
    (28.0, -53.0, 8.0, 11.0, 1),
    (-22.0, -55.0, -16.0, 11.2, 0),
    (22.0, -55.0, -16.0, 11.2, 1),
    (0.0, -58.0, -24.0, 11.6, 0),
    # Crown top puffs
    (-12.0, -64.0, 6.0, 11.4, 0),
    (12.0, -64.0, 6.0, 11.4, 1),
    (0.0, -67.0, 0.0, 12.2, 0),
    (-6.0, -65.0, -10.0, 11.0, 1),
    (8.0, -65.0, -10.0, 11.0, 0),
]


def _draw_afro_puff(painter: QPainter, px: float, py: float, pr: float, variant: int, s: float) -> None:
    col_hi = "#854D27" if variant == 0 else "#713F12"
    g = QRadialGradient(QPointF(px - 2.6 * s, py - 3.0 * s), pr * 1.35)
    g.setColorAt(0.0, _c(col_hi))
    g.setColorAt(0.62, _c("#5C2D12"))
    g.setColorAt(1.0, _c("#3F1D0B"))
    painter.setPen(QPen(_c("#2C1205", 130), 0.7 * s))
    painter.setBrush(QBrush(g))
    painter.drawEllipse(QPointF(px, py), pr, pr * 0.93)
    if variant == 0:
        cpen = QPen(_c("#A16237", 140), 1.2 * s)
        cpen.setCapStyle(Qt.PenCapStyle.RoundCap)
        painter.setPen(cpen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawArc(QRectF(px - pr * 0.42, py - pr * 0.42, pr * 0.84, pr * 0.72), 35 * 16, 130 * 16)


def _afro_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    bounce = math.sin(pose.phase * 1.5) * 0.9
    rim = _sample_rim(pose, radius=46.5, lat_side=1.24, arch_front=0.22, drop_back=0.10)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#2C1205", outer_color="#3F1D0B", apex_y=-55.0)
    # Draw rear afro curls behind sphere
    back_puffs = []
    for x, y, z, r, v in _AFRO_PUFFS_3D:
        px, py, pz = pose.proj(x, y + bounce, z)
        if pz < -6.0:
            back_puffs.append((pz, px, py, r * s, v))
    back_puffs.sort(key=lambda t: t[0])
    for _, px, py, pr, v in back_puffs:
        _draw_afro_puff(painter, px, py, pr, v, s)


def _afro_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.8, lat_side=1.24, arch_front=0.22, strength=1.05)


def _afro_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    bounce = math.sin(pose.phase * 1.5) * 0.9

    # Depth-sorted 3D afro curls sitting above & around the sphere!
    front_puffs = []
    for x, y, z, r, v in _AFRO_PUFFS_3D:
        px, py, pz = pose.proj(x, y + bounce, z)
        if pz >= -6.0:
            dscale = max(0.88, min(1.08, 1.0 + pz * 0.0022))
            front_puffs.append((pz, px, py, r * s * dscale, v))
    front_puffs.sort(key=lambda t: t[0])
    for _, px, py, pr, v in front_puffs:
        _draw_afro_puff(painter, px, py, pr, v, s)

    # 3-stripe knitted rainbow sweatband wrapping 3D tightly over Orbi's forehead!
    for hex_col, l_top, l_bot in (
        ("#EF4444", 0.98, 1.07),
        ("#FACC15", 1.07, 1.16),
        ("#06B6D4", 1.16, 1.25),
    ):
        strip = _band_strip_path(pose, radius=46.9, lat_top=l_top, lat_bot=l_bot, arch_front=0.22, drop_back=0.10)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(_c(hex_col, 248))
        painter.drawPath(strip)

    # Vertical knitted rib stitches rotating along the 3D rainbow band!
    painter.setPen(QPen(QColor(0, 0, 0, 52), 0.9 * s))
    for deg in range(10, 175, 11):
        az = math.radians(deg)
        p1x, p1y, p1z = pose.proj(*pose.rim_point(az, 47.1, 0.98, 0.22, 0.10))
        p2x, p2y, p2z = pose.proj(*pose.rim_point(az, 47.1, 1.25, 0.22, 0.10))
        if p1z > 0.0 and p2z > 0.0:
            painter.drawLine(QPointF(p1x, p1y), QPointF(p2x, p2y))


# =============================================================================
# 7. PINEAPPLE HAT (菠萝帽)
# =============================================================================

def _pineapple_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.4, lat_side=1.24, arch_front=0.22, drop_back=0.12)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#713F12", outer_color="#CA8A04", apex_y=-58.0)


def _pineapple_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.6, lat_side=1.24, arch_front=0.22, strength=0.95)


def _pineapple_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # 3D spiky emerald pineapple leaf crown (depth-sorted!)
    leaf_sway = pose.sway * 5.0 + math.sin(pose.phase * 1.5) * 1.8
    leaves_3d = [
        (-15.0, -56.0, -6.0, -27.0 + leaf_sway * 0.5, -75.0, -8.0, -5.0, -59.0, -4.0, "#15803D"),
        (15.0, -56.0, -6.0, 27.0 + leaf_sway * 0.5, -75.0, -8.0, 5.0, -59.0, -4.0, "#15803D"),
        (-10.0, -58.0, 2.0, -15.0 + leaf_sway * 0.8, -82.0, 4.0, 0.0, -61.0, 2.0, "#22C55E"),
        (10.0, -58.0, 2.0, 15.0 + leaf_sway * 0.8, -82.0, 4.0, 0.0, -61.0, 2.0, "#22C55E"),
        (-6.0, -59.0, 6.0, 0.0 + leaf_sway, -86.0, 8.0, 6.0, -59.0, 6.0, "#4ADE80"),
    ]
    for x1, y1, z1, tx, ty, tz, x2, y2, z2, col in leaves_3d:
        p1 = pose.pt(x1, y1, z1)
        pt = pose.pt(tx, ty, tz)
        p2 = pose.pt(x2, y2, z2)
        c1 = pose.pt((x1 + tx) * 0.52, (y1 + ty) * 0.5, (z1 + tz) * 0.5)
        c2 = pose.pt((x2 + tx) * 0.48, (y2 + ty) * 0.5, (z2 + tz) * 0.5)
        leaf = QPainterPath()
        leaf.moveTo(p1)
        leaf.quadTo(c1, pt)
        leaf.quadTo(c2, p2)
        leaf.closeSubpath()
        painter.setPen(QPen(_c("#14532D", 165), 0.9 * s))
        painter.setBrush(_c(col))
        painter.drawPath(leaf)

    # Golden knitted pineapple dome hugging the sphere
    rim = _sample_rim(pose, radius=46.4, lat_side=1.24, arch_front=0.22, drop_back=0.12)
    front_rim, _ = _extract_front_rim_arc(rim)
    slices = [
        (-28.0, 43.2),
        (-38.0, 38.5),
        (-48.0, 30.8),
        (-56.5, 20.5),
        (-62.0, 9.5),
    ]
    dome = _dome_silhouette_path(pose, front_rim, slices, (0.0, -64.0, 0.0))
    hl_pt = pose.pt(-12.0, -55.0, 20.0)
    pgrad = QRadialGradient(hl_pt, 54.0 * s)
    pgrad.setColorAt(0.0, _c("#FEF08A"))
    pgrad.setColorAt(0.48, _c("#FACC15"))
    pgrad.setColorAt(1.0, _c("#CA8A04"))
    painter.setPen(QPen(_c("#A16207", 170), 1.0 * s))
    painter.setBrush(QBrush(pgrad))
    painter.drawPath(dome)

    # True 3D spiral diagonal pineapple crosshatch stitches wrapping around the dome!
    painter.save()
    painter.setClipPath(dome)
    grid_pen = QPen(_c("#B45309", 130), 1.15 * s)
    painter.setPen(grid_pen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for start_deg in range(0, 360, 28):
        for direction in (-1, 1):
            sp = QPainterPath()
            started = False
            for k in range(10):
                t = k / 9.0
                lat = 1.18 * (1.0 - t) + 0.14 * t
                az = math.radians(start_deg + direction * t * 72.0)
                r_dome = 45.8 * math.sin(lat)
                y_dome = -24.0 - 40.5 * math.cos(lat)
                px, py, pz = pose.proj(r_dome * math.cos(az), y_dome, r_dome * math.sin(az))
                if pz > -6.0:
                    if not started:
                        sp.moveTo(px, py)
                        started = True
                    else:
                        sp.lineTo(px, py)
                else:
                    started = False
            painter.drawPath(sp)
    painter.restore()

    # Chunky 3D-wrapped knitted ribbed golden cuff
    cuff = _band_strip_path(pose, radius=47.0, lat_top=1.08, lat_bot=1.25, arch_front=0.22, drop_back=0.12)
    cgrad = QLinearGradient(-44.0 * s, -28.0 * s, 44.0 * s, -22.0 * s)
    cgrad.setColorAt(0.0, _c("#D97706"))
    cgrad.setColorAt(0.42, _c("#FDE047"))
    cgrad.setColorAt(1.0, _c("#A16207"))
    painter.setPen(QPen(_c("#92400E", 155), 0.9 * s))
    painter.setBrush(QBrush(cgrad))
    painter.drawPath(cuff)

    painter.setPen(QPen(_c("#92400E", 105), 0.95 * s))
    for deg in range(14, 170, 12):
        az = math.radians(deg)
        p1x, p1y, p1z = pose.proj(*pose.rim_point(az, 47.2, 1.08, 0.22, 0.12))
        p2x, p2y, p2z = pose.proj(*pose.rim_point(az, 47.2, 1.25, 0.22, 0.12))
        if p1z > 0.0 and p2z > 0.0:
            painter.drawLine(QPointF(p1x, p1y), QPointF(p2x, p2y))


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
# 9. MINI ROYAL CROWN (小皇冠)
# =============================================================================

def _crown_back(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Draw rear crown points (z < 0) behind the crimson velvet cushion!
    r_base = 24.5
    r_top = 28.5
    y_bot = -37.0
    y_val = -47.5
    y_peak = -63.0
    num_pts = 5
    for k in range(num_pts):
        az_peak = math.radians(90 + k * (360 / num_pts))
        az_l = az_peak - math.radians(36)
        az_r = az_peak + math.radians(36)
        _, _, pz = pose.proj(r_top * math.cos(az_peak), y_peak, r_top * math.sin(az_peak))
        if pz < 0.0:
            p = QPainterPath()
            p.moveTo(pose.pt(r_base * math.cos(az_l), y_bot, r_base * math.sin(az_l)))
            p.lineTo(pose.pt(r_base * math.cos(az_l), y_val, r_base * math.sin(az_l)))
            p.lineTo(pose.pt(r_top * math.cos(az_peak), y_peak, r_top * math.sin(az_peak)))
            p.lineTo(pose.pt(r_base * math.cos(az_r), y_val, r_base * math.sin(az_r)))
            p.lineTo(pose.pt(r_base * math.cos(az_r), y_bot, r_base * math.sin(az_r)))
            p.closeSubpath()
            painter.setPen(QPen(_c("#78350F", 160), 0.9 * s))
            painter.setBrush(_c("#B45309"))
            painter.drawPath(p)


def _crown_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=44.5, lat_side=0.64, arch_front=0.0, drop_back=0.0, strength=0.95)


def _crown_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    r_base = 24.5
    r_top = 28.5
    y_bot = -37.0
    y_val = -47.5
    y_peak = -63.0

    # Inner royal-crimson velvet dome cushion inside the circular crown ring
    vc_ring = []
    for i in range(32):
        az = (i / 32) * math.tau
        px, py, pz = pose.proj(21.0 * math.cos(az), y_bot - 2.0, 21.0 * math.sin(az))
        vc_ring.append((px, py, pz, az))
    vf, _ = _extract_front_rim_arc(vc_ring)
    velvet = _dome_silhouette_path(pose, vf, [(-45.0, 19.5), (-52.0, 15.0), (-56.0, 8.0)], (0.0, -57.5, 0.0))
    vgrad = QRadialGradient(pose.pt(-6.0, -52.0, 10.0), 26.0 * s)
    vgrad.setColorAt(0.0, _c("#F43F5E"))
    vgrad.setColorAt(1.0, _c("#881337"))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QBrush(vgrad))
    painter.drawPath(velvet)

    # All 5 royal 3D crown prongs depth-sorted so front prongs cleanly overlap rear ones!
    num_pts = 5
    prongs = []
    for k in range(num_pts):
        az_peak = math.radians(90 + k * (360 / num_pts))
        _, _, pz = pose.proj(r_top * math.cos(az_peak), y_peak, r_top * math.sin(az_peak))
        if pz >= -4.0:
            prongs.append((pz, k, az_peak))
    prongs.sort(key=lambda t: t[0])

    # Build continuous curved front band + spikes
    gold = QLinearGradient(-26.0 * s, -62.0 * s, 26.0 * s, -34.0 * s)
    gold.setColorAt(0.0, _c("#D97706"))
    gold.setColorAt(0.28, _c("#FEF08A"))
    gold.setColorAt(0.55, _c("#F59E0B"))
    gold.setColorAt(0.82, _c("#FDE047"))
    gold.setColorAt(1.0, _c("#B45309"))

    for pz, k, az_peak in prongs:
        az_l = az_peak - math.radians(38)
        az_r = az_peak + math.radians(38)
        peak_h = y_peak - (3.5 if k == 0 else 0.0)
        p = QPainterPath()
        p.moveTo(pose.pt(r_base * math.cos(az_l), y_bot, r_base * math.sin(az_l)))
        p.lineTo(pose.pt(r_base * math.cos(az_l), y_val, r_base * math.sin(az_l)))
        p.lineTo(pose.pt(r_top * math.cos(az_peak), peak_h, r_top * math.sin(az_peak)))
        p.lineTo(pose.pt(r_base * math.cos(az_r), y_val, r_base * math.sin(az_r)))
        p.lineTo(pose.pt(r_base * math.cos(az_r), y_bot, r_base * math.sin(az_r)))
        p.closeSubpath()
        painter.setPen(QPen(_c("#92400E", 190), 1.0 * s))
        painter.setBrush(QBrush(gold))
        painter.drawPath(p)

        # Golden finial orb on each peak
        ox, oy, _ = pose.proj(r_top * math.cos(az_peak), peak_h - 1.5, r_top * math.sin(az_peak))
        r_orb = (3.6 if k == 0 else 2.9) * s
        og = QRadialGradient(QPointF(ox - 0.9 * s, oy - 1.0 * s), r_orb * 1.6)
        og.setColorAt(0.0, _c("#FFFFFF"))
        og.setColorAt(0.45, _c("#FEF08A"))
        og.setColorAt(1.0, _c("#B45309"))
        painter.setPen(QPen(_c("#92400E", 165), 0.7 * s))
        painter.setBrush(QBrush(og))
        painter.drawEllipse(QPointF(ox, oy), r_orb, r_orb)

    # Smooth continuous circular gold lower band hugging Orbi's upper crown!
    band_bot = [(pose.proj(r_base * math.cos(i * math.tau / 40), y_bot, r_base * math.sin(i * math.tau / 40)) + (0.0,)) for i in range(40)]
    band_top = [(pose.proj((r_base + 0.5) * math.cos(i * math.tau / 40), y_bot - 8.5, (r_base + 0.5) * math.sin(i * math.tau / 40)) + (0.0,)) for i in range(40)]
    fb, _ = _extract_front_rim_arc(band_bot)
    ft, _ = _extract_front_rim_arc(band_top)
    band = QPainterPath()
    band.moveTo(fb[0][0], fb[0][1])
    for px, py in fb[1:]:
        band.lineTo(px, py)
    for px, py in reversed(ft):
        band.lineTo(px, py)
    band.closeSubpath()
    painter.setPen(QPen(_c("#92400E", 185), 0.9 * s))
    painter.setBrush(QBrush(gold))
    painter.drawPath(band)

    # Animated metallic shimmer sweep across band
    glint_x = (((pose.phase * 0.55) % 2.2) - 1.1) * 32.0 * s
    painter.save()
    painter.setClipPath(band)
    painter.setPen(QPen(QColor(255, 255, 255, 125), 4.0 * s))
    painter.drawLine(QPointF(glint_x - 8.0 * s, -52.0 * s), QPointF(glint_x + 8.0 * s, -30.0 * s))
    painter.restore()

    # Sparkling 3D gemstones orbiting around the circular crown band!
    for deg, gr, c_hi, c_lo in (
        (45, 2.6, "#67E8F9", "#0284C7"),
        (90, 3.4, "#FDA4AF", "#E11D48"),
        (135, 2.6, "#67E8F9", "#0284C7"),
        (0, 2.4, "#A7F3D0", "#059669"),
        (180, 2.4, "#A7F3D0", "#059669"),
    ):
        az = math.radians(deg)
        gx, gy, gz = pose.proj((r_base + 1.0) * math.cos(az), y_bot - 4.2, (r_base + 1.0) * math.sin(az))
        if gz > 2.0:
            jg = QRadialGradient(QPointF(gx - 0.7 * s, gy - 0.8 * s), gr * 1.5 * s)
            jg.setColorAt(0.0, _c("#FFFFFF"))
            jg.setColorAt(0.45, _c(c_hi))
            jg.setColorAt(1.0, _c(c_lo))
            painter.setPen(QPen(_c("#78350F", 165), 0.8 * s))
            painter.setBrush(QBrush(jg))
            painter.drawEllipse(QPointF(gx, gy), gr * s, gr * s)


# =============================================================================
# 10. ARTIST BERET (画家帽)
# =============================================================================

def _beret_pose(pose: HeadPose3D) -> tuple[float, float]:
    """Subtle permanent French jaunty slant (+10 deg right) for the beret."""
    return 6.5, 0.16


def _beret_back(painter: QPainter, pose: HeadPose3D) -> None:
    rim = _sample_rim(pose, radius=46.0, lat_side=1.18, arch_front=0.20, drop_back=0.14)
    _draw_back_cap_shell(painter, pose, rim, inner_color="#3B0414", outer_color="#6B0B26", apex_y=-54.0)


def _beret_shadow(painter: QPainter, pose: HeadPose3D) -> None:
    _draw_rim_cast_shadow(painter, pose, radius=45.4, lat_side=1.18, arch_front=0.20, strength=1.05)


def _beret_front(painter: QPainter, pose: HeadPose3D) -> None:
    s = pose.s
    # Snug dark bordeaux headband hugging the sphere
    rim_band = _band_strip_path(pose, radius=46.4, lat_top=1.08, lat_bot=1.18, arch_front=0.20, drop_back=0.14)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(_c("#4C0519"))
    painter.drawPath(rim_band)

    # Asymmetric plump draped French felt crown rotating in 3D!
    # Built as a tilted & slightly right-draped oblate 3D spheroid sitting above the rim
    drape_x = 7.0
    drape_z = -2.0
    rim = _sample_rim(pose, radius=46.4, lat_side=1.10, arch_front=0.20, drop_back=0.14)
    front_rim, _ = _extract_front_rim_arc(rim)

    left_side: list[tuple[float, float]] = []
    right_side: list[tuple[float, float]] = []
    beret_slices = [
        (-31.0, 44.5, 2.5),
        (-38.5, 51.0, 6.5),
        (-46.0, 52.5, 8.0),
        (-53.5, 44.5, 6.5),
        (-59.0, 30.0, 4.5),
        (-62.2, 14.5, 3.0),
    ]
    for y_val, r_val, x_off in beret_slices:
        bl, br = (1e9, 0.0), (-1e9, 0.0)
        for i in range(32):
            az = (i / 32) * math.tau
            # Subtle jaunty slant: right side droops slightly lower
            slant_y = y_val + math.cos(az) * 3.8
            px, py, _ = pose.proj(x_off + r_val * math.cos(az), slant_y, drape_z + r_val * math.sin(az))
            if px < bl[0]:
                bl = (px, py)
            if px > br[0]:
                br = (px, py)
        left_side.append(bl)
        right_side.append(br)

    ax, ay, _ = pose.proj(drape_x * 0.45, -62.5, drape_z)
    pts = list(front_rim) + right_side + [(ax, ay)] + list(reversed(left_side))
    body = QPainterPath()
    body.moveTo(pts[0][0], pts[0][1])
    for px, py in pts[1:]:
        body.lineTo(px, py)
    body.closeSubpath()

    hl_pt = pose.pt(-10.0, -54.0, 22.0)
    felt = QRadialGradient(hl_pt, 62.0 * s)
    felt.setColorAt(0.0, _c("#E11D48"))
    felt.setColorAt(0.45, _c("#9F1239"))
    felt.setColorAt(1.0, _c("#4C0519"))
    painter.setPen(QPen(_c("#4C0519", 185), 1.0 * s))
    painter.setBrush(QBrush(felt))
    painter.drawPath(body)

    # Soft velvet fold highlight following 3D surface
    fold = QPainterPath()
    f1 = pose.pt(-24.0, -47.0, 36.0)
    f2 = pose.pt(-2.0, -55.0, 34.0)
    f3 = pose.pt(26.0, -47.0, 30.0)
    fold.moveTo(f1)
    fold.quadTo(f2, f3)
    fpen = QPen(_c("#FDA4AF", 72), 2.8 * s)
    fpen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(fpen)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(fold)

    # Cute little curved beret stem on top in 3D
    st0 = pose.pt(3.0, -61.5, -1.0)
    st1 = pose.pt(5.5, -68.5, -1.5)
    st2 = pose.pt(10.5, -68.0, -1.5)
    stem = QPainterPath()
    stem.moveTo(st0)
    stem.quadTo(st1, st2)
    spen = QPen(_c("#881337"), 3.0 * s)
    spen.setCapStyle(Qt.PenCapStyle.RoundCap)
    painter.setPen(spen)
    painter.drawPath(stem)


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
# REGISTRY & PUBLIC 3-LAYER RENDER ENTRY POINTS
# =============================================================================

_HAT_LAYERS: dict[str, tuple[Callable, Callable, Callable]] = {
    "wizard": (_wizard_back, _wizard_shadow, _wizard_front),
    "caishen": (_caishen_back, _caishen_shadow, _caishen_front),
    "watermelon": (_watermelon_back, _watermelon_shadow, _watermelon_front),
    "lion": (_lion_back, _lion_shadow, _lion_front),
    "bunny": (_bunny_back, _bunny_shadow, _bunny_front),
    "afro": (_afro_back, _afro_shadow, _afro_front),
    "pineapple": (_pineapple_back, _pineapple_shadow, _pineapple_front),
    "sprout_chick": (_sprout_chick_back, _sprout_chick_shadow, _sprout_chick_front),
    "crown": (_crown_back, _crown_shadow, _crown_front),
    "beret": (_beret_back, _beret_shadow, _beret_front),
    "cockroach": (_cockroach_back, _cockroach_shadow, _cockroach_front),
    "cowboy": (_cowboy_back, _cowboy_shadow, _cowboy_front),
    "beanie": (_beanie_back, _beanie_shadow, _beanie_front),
    "doom": (_doom_back, _doom_shadow, _doom_front),
    "christmas": (_christmas_back, _christmas_shadow, _christmas_front),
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
        painter.setBrush(_c("#38BDF8"))
        painter.drawRoundedRect(QRectF(c - r * 0.36, c - r * 0.22, r * 0.22, r * 0.44), r * 0.1, r * 0.1)
        painter.drawRoundedRect(QRectF(c + r * 0.14, c - r * 0.22, r * 0.22, r * 0.44), r * 0.1, r * 0.1)
    else:
        back_fn, _, front_fn = _HAT_LAYERS[hat_key]
        s = px_size / 128.0
        y_off = px_size * 0.90
        if hat_key == "caishen":
            s = px_size / 148.0
            y_off = px_size * 0.88
        elif hat_key in ("wizard", "bunny"):
            s = px_size / 118.0
            y_off = px_size * 0.94
        elif hat_key == "crown":
            s = px_size / 96.0
            y_off = px_size * 1.12
        elif hat_key in ("cockroach", "doom"):
            s = px_size / 146.0
            y_off = px_size * 0.56
        elif hat_key == "christmas":
            s = px_size / 142.0
            y_off = px_size * 0.72
        elif hat_key == "cowboy":
            s = px_size / 138.0
            y_off = px_size * 0.88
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
