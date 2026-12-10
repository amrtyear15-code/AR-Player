"""Original procedural artwork: every thumbnail and album cover is painted.

No photographs or third-party images are used. Each seed maps to a small
generative composition with a consistent palette, grain and vignette.
"""
from __future__ import annotations

import hashlib
import math

from PyQt6.QtCore import QPointF, QRectF, Qt
from PyQt6.QtGui import (QColor, QLinearGradient, QPainter, QPainterPath, QPen,
                         QRadialGradient)

PALETTES = {
    "harbour": ("#0E1B24", "#1E4650", "#E88318", "#F4C27A", "#081116"),
    "signal": ("#1B0F12", "#59241F", "#E85B38", "#F6B26B", "#140A0C"),
    "lighthouse": ("#08131F", "#12324C", "#1AA8D8", "#EAF4FA", "#050C14"),
    "moons": ("#1A1224", "#4A3059", "#E6A0B8", "#F6E0D2", "#100A16"),
    "bloom": ("#160D18", "#3A1B36", "#E63E9C", "#8A3FFC", "#0C070E"),
    "coast": ("#0B1A18", "#1B4840", "#22B136", "#D8E9B8", "#07100E"),
    "night": ("#0B0D1A", "#20204A", "#8A3FFC", "#E88318", "#05060D"),
    "vinyl": ("#191410", "#3A2C1F", "#D4A82A", "#F6E7C6", "#0F0B08"),
    "glass": ("#101820", "#2A4A5A", "#9ED8E6", "#EAF6F8", "#080D12"),
    "field": ("#14160E", "#3B4426", "#D4A82A", "#F1E7C8", "#0B0C08"),
}


def _rng(seed: str) -> list[float]:
    digest = hashlib.sha256(seed.encode("utf-8")).digest()
    return [b / 255.0 for b in digest]


def palette_for(seed: str) -> tuple[str, str, str, str, str]:
    key = seed.split("/")[-1].split("-")[0].lower()
    if key in PALETTES:
        return PALETTES[key]
    digest = hashlib.md5(seed.encode()).hexdigest()
    keys = list(PALETTES)
    return PALETTES[keys[int(digest[:2], 16) % len(keys)]]


def paint_artwork(painter: QPainter, rect: QRectF, seed: str = "harbour",
                  rounded: float = 0.0, grain: bool = True) -> None:
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    clip = QPainterPath()
    if rounded > 0:
        clip.addRoundedRect(rect, rounded, rounded)
    else:
        clip.addRect(rect)
    painter.setClipPath(clip)
    key = seed.split("/")[-1].split("-")[0].lower()
    colors = palette_for(seed)
    gradient = QLinearGradient(rect.topLeft(), rect.bottomRight())
    gradient.setColorAt(0.0, QColor(colors[0]))
    gradient.setColorAt(0.55, QColor(colors[1]))
    gradient.setColorAt(1.0, QColor(colors[4]))
    painter.fillRect(rect, gradient)
    rng = _rng(seed)
    if key in {"harbour", "signal", "lighthouse", "night"}:
        _paint_horizon(painter, rect, colors, rng, key)
    elif key == "moons":
        _paint_moons(painter, rect, colors, rng)
    elif key == "bloom":
        _paint_bloom(painter, rect, colors, rng)
    elif key == "coast":
        _paint_coast(painter, rect, colors, rng)
    elif key == "glass":
        _paint_glass(painter, rect, colors, rng)
    elif key == "vinyl":
        _paint_vinyl(painter, rect, colors, rng)
    else:
        _paint_field(painter, rect, colors, rng)
    if grain:
        _paint_grain(painter, rect, rng)
    # cinematic vignette
    vignette = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.72)
    vignette.setColorAt(0.55, QColor(0, 0, 0, 0))
    vignette.setColorAt(1.0, QColor(0, 0, 0, 150))
    painter.fillRect(rect, vignette)
    painter.restore()


def _paint_horizon(painter: QPainter, rect: QRectF, colors, rng, key: str) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    sun_x = x + w * (0.66 + 0.08 * (rng[0] - 0.5))
    sun_y = y + h * 0.38
    glow = QRadialGradient(QPointF(sun_x, sun_y), w * 0.32)
    glow.setColorAt(0, QColor(255, 186, 96, 210 if key != "lighthouse" else 120))
    glow.setColorAt(0.45, QColor(232, 131, 24, 70))
    glow.setColorAt(1, QColor(232, 131, 24, 0))
    painter.fillRect(rect, glow)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors[2] if key != "lighthouse" else colors[2]))
    radius = w * (0.075 if key != "lighthouse" else 0.05)
    painter.drawEllipse(QPointF(sun_x, sun_y), radius, radius)

    if key == "night":
        painter.setBrush(QColor("#0A0B14"))
        baseline = y + h * 0.72
        columns = 14
        for i in range(columns):
            bw = w / columns
            bh = h * (0.11 + 0.24 * rng[i % len(rng)])
            bx = x + i * bw
            painter.drawRect(QRectF(bx, baseline - bh, bw * 0.86, bh))
            painter.setBrush(QColor(colors[3] if i % 3 else colors[2]))
            for row in range(int(bh // 14)):
                for col in range(2):
                    if (i + row + col) % 3:
                        painter.drawRect(QRectF(bx + 4 + col * 6, baseline - bh + 6 + row * 12, 2.2, 3.5))
            painter.setBrush(QColor("#0A0B14"))
        painter.setBrush(QColor("#070810"))
        painter.drawRect(QRectF(x, baseline, w, h * 0.28))
        return

    # layered ridges
    painter.setBrush(QColor(colors[4]))
    ridge = QPainterPath()
    ridge.moveTo(x, y + h)
    ridge.lineTo(x, y + h * 0.70)
    for i in range(9):
        px = x + w * i / 8
        py = y + h * (0.58 + 0.08 * math.sin(i * 1.7 + rng[1] * 6))
        ridge.lineTo(px, py)
    ridge.lineTo(x + w, y + h)
    ridge.closeSubpath()
    painter.drawPath(ridge)

    # water with horizon line and reflections
    horizon = y + h * 0.62
    water = QLinearGradient(QPointF(0, horizon), QPointF(0, y + h))
    water.setColorAt(0, QColor(colors[1]).darker(130))
    water.setColorAt(1, QColor(colors[4]))
    painter.fillRect(QRectF(x, horizon, w, y + h - horizon), water)
    painter.setPen(QPen(QColor(255, 196, 120, 90), max(1.0, h * 0.006)))
    for i in range(7):
        ry = horizon + h * 0.04 + i * h * 0.035
        rw = w * (0.08 + 0.014 * i)
        painter.drawLine(QPointF(sun_x - rw / 2, ry), QPointF(sun_x + rw / 2, ry))
    painter.setBrush(QColor("#05090C"))
    # lighthouse / signal tower silhouette on one side
    tower_x = x + w * (0.16 if key != "signal" else 0.24)
    tower_w = w * 0.026
    painter.drawRect(QRectF(tower_x, horizon - h * 0.34, tower_w, h * 0.34))
    painter.drawPolygon(
        QPointF(tower_x - tower_w * 0.6, horizon - h * 0.34),
        QPointF(tower_x + tower_w * 1.6, horizon - h * 0.34),
        QPointF(tower_x + tower_w * 0.5, horizon - h * 0.39))
    if key == "lighthouse":
        beam = QPainterPath()
        beam.moveTo(tower_x + tower_w * 0.5, horizon - h * 0.37)
        beam.lineTo(x + w, horizon - h * 0.52)
        beam.lineTo(x + w, horizon - h * 0.28)
        beam.closeSubpath()
        beam_grad = QLinearGradient(QPointF(tower_x, horizon), QPointF(x + w, horizon))
        beam_grad.setColorAt(0, QColor(180, 235, 255, 120))
        beam_grad.setColorAt(1, QColor(180, 235, 255, 0))
        painter.setBrush(beam_grad)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawPath(beam)
    else:
        painter.setPen(QPen(QColor(12, 16, 18), max(1.0, h * 0.004)))
        for i in range(4):
            ly = horizon - h * (0.34 + i * 0.05)
            painter.drawLine(QPointF(tower_x - w * 0.02, ly), QPointF(tower_x + w * 0.2, ly))
    painter.setBrush(QColor("#0A0F12"))
    painter.drawRect(QRectF(x, y + h * 0.787, w, h * 0.012))


def _paint_moons(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    glow = QRadialGradient(QPointF(x + w * 0.7, y + h * 0.35), w * 0.4)
    glow.setColorAt(0, QColor(255, 236, 220, 110))
    glow.setColorAt(1, QColor(255, 236, 220, 0))
    painter.fillRect(rect, glow)
    painter.setBrush(QColor(colors[3]))
    painter.drawEllipse(QPointF(x + w * 0.7, y + h * 0.35), w * 0.13, w * 0.13)
    painter.setBrush(QColor(colors[1]))
    painter.drawEllipse(QPointF(x + w * 0.755, y + h * 0.315), w * 0.115, w * 0.115)
    # folded paper boats
    for i in range(3):
        bx = x + w * (0.12 + 0.22 * i)
        by = y + h * (0.78 - 0.06 * i)
        scale = w * (0.06 + 0.02 * i)
        path = QPainterPath()
        path.moveTo(bx, by)
        path.lineTo(bx + scale, by)
        path.lineTo(bx + scale * 0.8, by + scale * 0.35)
        path.lineTo(bx + scale * 0.2, by + scale * 0.35)
        path.closeSubpath()
        painter.setBrush(QColor(colors[3]) if i % 2 == 0 else QColor(colors[2]))
        painter.drawPath(path)
        sail = QPainterPath()
        sail.moveTo(bx + scale * 0.5, by)
        sail.lineTo(bx + scale * 0.5, by - scale * 0.7)
        sail.lineTo(bx + scale * 0.9, by)
        sail.closeSubpath()
        painter.setBrush(QColor(colors[3]).lighter(110))
        painter.drawPath(sail)
    painter.setPen(QPen(QColor(240, 220, 230, 70), 1))
    for i in range(3):
        wy = y + h * (0.82 + i * 0.04)
        painter.drawArc(QRectF(x + w * 0.05, wy, w * 0.9, h * 0.06), 0, 180 * 16)


def _paint_bloom(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for ring in range(9):
        radius = w * (0.04 + ring * 0.052)
        alpha = 150 - ring * 12
        painter.setPen(QPen(QColor(colors[2] if ring % 2 else colors[3]), max(1.0, w * 0.006),
                            Qt.PenStyle.SolidLine))
        painter.setOpacity(max(0.2, alpha / 150))
        painter.drawEllipse(QPointF(x + w * 0.58, y + h * 0.5), radius, radius * 0.74)
    painter.setOpacity(1.0)
    for i in range(16):
        angle = rng[i % len(rng)] * math.tau
        r = w * (0.08 + 0.28 * rng[(i * 3) % len(rng)])
        cx = x + w * 0.58 + math.cos(angle) * r
        cy = y + h * 0.5 + math.sin(angle) * r * 0.7
        painter.setPen(QPen(QColor(colors[3]), max(1.0, w * 0.0035)))
        painter.drawLine(QPointF(x + w * 0.58, y + h * 0.5), QPointF(cx, cy))
        painter.setBrush(QColor(colors[2]))
        size = w * (0.006 + 0.008 * rng[(i * 5) % len(rng)])
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(QPointF(cx, cy), size, size)


def _paint_coast(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#0B2B27"))
    painter.drawRect(rect)
    for layer in range(4):
        path = QPainterPath()
        path.moveTo(x, y + h * (0.2 + layer * 0.18))
        for i in range(9):
            px = x + w * i / 8
            py = y + h * (0.2 + layer * 0.18 + 0.05 * math.sin(i * 1.2 + layer + rng[0] * 3))
            path.lineTo(px, py)
        path.lineTo(x + w, y + h)
        path.lineTo(x, y + h)
        path.closeSubpath()
        shade = QColor(colors[2])
        shade = shade.lighter(100 + layer * 22)
        shade.setAlpha(120 + layer * 30)
        painter.setBrush(shade)
        painter.drawPath(path)
    painter.setBrush(QColor(colors[3]).darker(120))
    for i in range(7):
        px = x + w * rng[i % len(rng)]
        py = y + h * (0.45 + 0.4 * rng[(i + 4) % len(rng)])
        painter.drawEllipse(QPointF(px, py), w * 0.006, w * 0.006)


def _paint_glass(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(5):
        px = x + w * (0.08 + 0.19 * i)
        skew = QPainterPath()
        skew.moveTo(px, y)
        skew.lineTo(px + w * 0.18, y)
        skew.lineTo(px + w * (0.10 + rng[i % len(rng)] * 0.16), y + h)
        skew.lineTo(px + w * 0.01, y + h)
        skew.closeSubpath()
        color = QColor(colors[2])
        color.setAlpha(24 + i * 12)
        painter.setBrush(color)
        painter.drawPath(skew)
    painter.setBrush(QColor(colors[3]))
    painter.drawEllipse(QPointF(x + w * 0.78, y + h * 0.26), w * 0.085, w * 0.085)
    painter.setBrush(QColor(colors[0]).lighter(160))
    painter.setPen(QPen(QColor(colors[3]), max(1.0, w * 0.004)))
    painter.drawEllipse(QPointF(x + w * 0.78, y + h * 0.26), w * 0.15, w * 0.15)


def _paint_vinyl(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    cx, cy = x + w * 0.5, y + h * 0.5
    painter.setBrush(QColor("#0B0906"))
    painter.drawEllipse(QPointF(cx, cy), w * 0.4, w * 0.4)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    for ring in range(12):
        painter.setPen(QPen(QColor(255, 255, 255, 18), 1))
        painter.drawEllipse(QPointF(cx, cy), w * (0.12 + ring * 0.023), w * (0.12 + ring * 0.023))
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor(colors[2]))
    painter.drawEllipse(QPointF(cx, cy), w * 0.13, w * 0.13)
    painter.setBrush(QColor(colors[0]))
    painter.drawEllipse(QPointF(cx, cy), w * 0.018, w * 0.018)
    painter.setPen(QPen(QColor(colors[3]), max(1.0, w * 0.01), Qt.PenStyle.SolidLine))
    painter.drawArc(QRectF(x + w * 0.04, y + h * 0.12, w * 0.24, w * 0.24), 200 * 16, 120 * 16)


def _paint_field(painter: QPainter, rect: QRectF, colors, rng) -> None:
    w, h = rect.width(), rect.height()
    x, y = rect.x(), rect.y()
    painter.setPen(Qt.PenStyle.NoPen)
    for i in range(5):
        painter.setBrush(QColor(colors[2] if i % 2 else colors[1]).lighter(100 + i * 14))
        painter.drawRect(QRectF(x + w * (0.05 + i * 0.16), y + h * (0.3 + 0.1 * math.sin(i)), w * 0.16, h * 0.8))
    painter.setBrush(QColor(colors[3]))
    painter.drawEllipse(QPointF(x + w * 0.22, y + h * 0.28), w * 0.08, w * 0.08)


def _paint_grain(painter: QPainter, rect: QRectF, rng) -> None:
    painter.save()
    count = 260
    for i in range(count):
        px = rect.x() + rect.width() * rng[i % len(rng)]
        py = rect.y() + rect.height() * rng[(i * 7 + 3) % len(rng)]
        alpha = 10 + int(18 * rng[(i * 3) % len(rng)])
        painter.setPen(QColor(255, 255, 255, alpha))
        painter.drawPoint(QPointF(px, py))
    painter.restore()


def art_seed(*parts: object) -> str:
    return "/".join(str(p) for p in parts if p)
