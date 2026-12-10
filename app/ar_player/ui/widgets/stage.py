"""Video surface host plus the audio-only Now Playing stage."""
from __future__ import annotations

import math
import time

from PyQt6.QtCore import QPointF, QRectF, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (QColor, QFont, QLinearGradient, QPainter, QPainterPath,
                         QPen, QRadialGradient)
from PyQt6.QtWidgets import QStackedLayout, QWidget

from ..theme import theme
from ..theme.icons import IconFactory, paint_emblem
from .artwork import paint_artwork
from .common import clock

SAMPLE_SUBTITLE = "The tide came in faster than the light could follow."


class VideoStage(QWidget):
    doubleClicked = pyqtSignal()
    singleClicked = pyqtSignal()

    def __init__(self, controller, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.controller = controller
        self.media: dict = {}
        self._renderer = None
        self._tick = 0
        self._anim = QTimer(self)
        self._anim.setInterval(45)
        self._anim.timeout.connect(self._animate)
        self._anim.start()
        self.setMinimumSize(320, 200)
        self.setMouseTracking(True)
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)
        controller.positionChanged.connect(self._on_position)
        if controller.is_real:
            try:
                from ...core.render import MpvRenderWidget
                self._renderer = MpvRenderWidget(controller, self)
                self._renderer.setGeometry(self.rect())
                self._renderer.lower()
            except Exception:
                self._renderer = None

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self._renderer is not None:
            self._renderer.setGeometry(self.rect())

    def set_media(self, media: dict) -> None:
        self.media = dict(media or {})
        path = str(self.media.get("path") or "")
        is_audio = (self.media.get("kind") == "audio") or path.startswith("demo://audio")
        is_real_video = bool(path and not path.startswith("demo://") and not is_audio)
        if self._renderer is not None:
            self._renderer.setVisible(is_real_video)
            if is_real_video:
                self._renderer.setGeometry(self.rect())
                self._renderer.raise_()
        self.update()

    def _on_position(self, _position: float) -> None:
        if self.isVisible() and self.controller.paused is False:
            self.update()

    def _animate(self) -> None:
        if not self.isVisible():
            return
        self._tick += 1
        if self.controller.paused is None:
            return
        if not self.controller.paused:
            self.update()

    def hideEvent(self, event) -> None:
        self._anim.stop()
        super().hideEvent(event)

    def showEvent(self, event) -> None:
        if not self._anim.isActive():
            self._anim.start()
        super().showEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        self.doubleClicked.emit()
        super().mouseDoubleClickEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and not self.controller.paused:
            self.singleClicked.emit()
        elif event.button() == Qt.MouseButton.LeftButton:
            self.singleClicked.emit()
        super().mouseReleaseEvent(event)

    # -- painting --------------------------------------------------------
    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        p.fillRect(self.rect(), QColor("#080808"))
        media = self.media or {}
        is_audio = (media.get("kind") == "audio") or (
            media.get("path", "").startswith("demo://audio"))
        if is_audio:
            self._paint_audio_stage(p, media, t)
        else:
            self._paint_video_stage(p, media, t)
        p.end()

    def _paint_video_stage(self, p: QPainter, media: dict, t) -> None:
        rect = QRectF(self.rect())
        if not media:
            self._paint_empty(p, rect, t)
            return
        path = str(media.get("path") or "")
        is_demo = not path or path.startswith("demo://")
        seed = str(media.get("artwork") or "harbour")
        if self._renderer is not None and self._renderer.isVisible():
            p.fillRect(rect, QColor("#000000"))
        else:
            paint_artwork(p, rect, seed, grain=True)
        # cinematic framing: subtle top/bottom falloff for the bars
        top = QLinearGradient(0, 0, 0, rect.height() * 0.28)
        top.setColorAt(0, QColor(0, 0, 0, 150))
        top.setColorAt(1, QColor(0, 0, 0, 0))
        p.fillRect(QRectF(0, 0, rect.width(), rect.height() * 0.28), top)
        bottom = QLinearGradient(0, rect.height() * 0.62, 0, rect.height())
        bottom.setColorAt(0, QColor(0, 0, 0, 0))
        bottom.setColorAt(1, QColor(0, 0, 0, 205))
        p.fillRect(QRectF(0, rect.height() * 0.62, rect.width(), rect.height() * 0.38), bottom)

        # top-left technical chips
        default_chip = "Demo feature" if is_demo else (media.get("title") or "Video")
        chips = [media.get("series") or default_chip]
        if media.get("season") is not None and media.get("episode") is not None:
            chips.append(f"S{int(media['season']):02d}E{int(media['episode']):02d}")
        chips.append("4K")
        x = 24.0
        y = 66.0
        for index, chip in enumerate(chips):
            font = p.font()
            font.setPixelSize(10)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            w = p.fontMetrics().horizontalAdvance(chip) + 16
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(18, 18, 18, 170) if index != len(chips) - 1 else QColor(t.accent))
            p.drawRoundedRect(QRectF(x, y, w, 20), 3, 3)
            p.setPen(QColor(t.text if index != len(chips) - 1 else t.on_accent))
            p.drawText(QRectF(x, y, w, 20), Qt.AlignmentFlag.AlignCenter, chip)
            x += w + 6

        # demo marker, honest about the preview engine
        p.setPen(QColor(255, 255, 255, 150))
        font = p.font()
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.drawText(QRectF(24, rect.height() - 78, 420, 18),
                   Qt.AlignmentFlag.AlignLeft | Qt.AlignmentFlag.AlignVCenter,
                   "DEMO CONTENT  ·  procedural preview" if self._renderer is None else "")

        # sample subtitle for the stage (demo only)
        if is_demo and not self.controller.paused and self.controller.position > 20:
            text = SAMPLE_SUBTITLE
            font.setPixelSize(19)
            font.setWeight(QFont.Weight.Medium)
            p.setFont(font)
            tw = p.fontMetrics().horizontalAdvance(text)
            box = QRectF((rect.width() - tw) / 2 - 16, rect.height() - 128, tw + 32, 36)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(0, 0, 0, 140))
            p.drawRoundedRect(box, 4, 4)
            p.setPen(QColor("#F2F2F2"))
            p.drawText(box, Qt.AlignmentFlag.AlignCenter, text)

        if self.controller.paused:
            self._paint_paused(p, rect, t)
        # tiny top-right live indicator
        if not self.controller.paused:
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.accent))
            p.drawRoundedRect(QRectF(rect.width() - 92, 70, 6, 6), 1, 1)
            p.setPen(QColor(255, 255, 255, 175))
            font.setPixelSize(10)
            font.setWeight(QFont.Weight.DemiBold)
            p.setFont(font)
            p.drawText(QRectF(rect.width() - 80, 62, 56, 20), Qt.AlignmentFlag.AlignVCenter, "PLAYING")

    def _paint_paused(self, p: QPainter, rect: QRectF, t) -> None:
        size = 68
        box = QRectF(rect.center().x() - size / 2, rect.center().y() - size / 2, size, size)
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(16, 16, 16, 180))
        p.drawRoundedRect(box, 6, 6)
        p.drawPixmap(int(box.x() + 22), int(box.y() + 22),
                     IconFactory.pixmap("play", 28, "#FFFFFF", t.accent))

    def _paint_audio_stage(self, p: QPainter, media: dict, t) -> None:
        rect = QRectF(self.rect())
        seed = str(media.get("artwork") or "vinyl")
        paint_artwork(p, rect, seed, grain=False)
        overlay = QLinearGradient(0, 0, rect.width(), rect.height())
        overlay.setColorAt(0, QColor(8, 8, 8, 226))
        overlay.setColorAt(1, QColor(8, 8, 8, 178))
        p.fillRect(rect, overlay)
        cover_size = min(rect.height() * 0.52, rect.width() * 0.34, 300)
        cover = QRectF(rect.center().x() - cover_size / 2,
                       rect.center().y() - cover_size / 2 - 46, cover_size, cover_size)
        p.setPen(QPen(QColor(255, 255, 255, 30), 1))
        paint_artwork(p, cover, seed, rounded=7)
        p.setBrush(Qt.BrushStyle.NoBrush)
        p.drawRoundedRect(cover, 7, 7)
        title = str(media.get("title") or "Unknown track")
        artist = str(media.get("artist") or "Unknown artist")
        album = str(media.get("album") or "")
        p.setPen(QColor("#F4F4F4"))
        font = p.font()
        font.setPixelSize(23)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(QRectF(cover.left() - 40, cover.bottom() + 22, cover.width() + 80, 30),
                   Qt.AlignmentFlag.AlignHCenter, title)
        p.setPen(QColor("#C9C9C9"))
        font.setPixelSize(13)
        font.setWeight(QFont.Weight.Medium)
        p.setFont(font)
        p.drawText(QRectF(cover.left() - 40, cover.bottom() + 53, cover.width() + 80, 22),
                   Qt.AlignmentFlag.AlignHCenter, f"{artist}" + (f"  ·  {album}" if album else ""))
        # visualizer
        base_y = cover.bottom() + 98
        bars = 64
        available = min(rect.width() * 0.62, 620)
        left = rect.center().x() - available / 2
        for i in range(bars):
            phase = self._tick / 26.0 + i / 6.0
            amp = (0.25 + 0.75 * abs(math.sin(phase))) * (1.0 - 0.5 * abs(i - bars / 2) / bars)
            h = 34 * amp if not self.controller.paused else 8 + 6 * abs(math.sin(i))
            x = left + i * (available / bars)
            color = QColor(t.accent)
            color.setAlpha(110 + int(90 * amp))
            p.setBrush(color)
            p.setPen(Qt.PenStyle.NoPen)
            p.drawRoundedRect(QRectF(x, base_y - h, 3, h), 1.5, 1.5)
        p.setPen(QColor(160, 160, 160))
        font.setPixelSize(10)
        font.setWeight(QFont.Weight.DemiBold)
        p.setFont(font)
        p.drawText(QRectF(cover.left() - 40, base_y + 14, cover.width() + 80, 20),
                   Qt.AlignmentFlag.AlignHCenter,
                   "SPECTROMETER  ·  " + ("PLAYING" if not self.controller.paused else "PAUSED"))

    def _paint_empty(self, p: QPainter, rect: QRectF, t) -> None:
        gradient = QRadialGradient(rect.center(), max(rect.width(), rect.height()) * 0.7)
        gradient.setColorAt(0, QColor("#191919"))
        gradient.setColorAt(1, QColor("#0B0B0B"))
        p.fillRect(rect, gradient)
        emblem_size = 78
        paint_emblem(p, QRectF(rect.center().x() - emblem_size / 2,
                               rect.center().y() - emblem_size - 34, emblem_size, emblem_size))
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(20)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.drawText(QRectF(0, rect.center().y() + 56, rect.width(), 30),
                   Qt.AlignmentFlag.AlignHCenter, "Your screen is ready")
        p.setPen(QColor(t.muted))
        font.setPixelSize(12)
        font.setWeight(QFont.Weight.Normal)
        p.setFont(font)
        p.drawText(QRectF(0, rect.center().y() + 86, rect.width(), 24),
                   Qt.AlignmentFlag.AlignHCenter,
                   "Open a file with Ctrl+O, drop it here, or choose something from your library.")
