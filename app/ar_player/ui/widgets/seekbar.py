"""Segmented seek bar with chapter marks, bookmarks, waveform and thumb."""
from __future__ import annotations

from PyQt6.QtCore import (QEasingCurve, QPointF, QPropertyAnimation, QRectF, Qt,
                          pyqtProperty, pyqtSignal)
from PyQt6.QtGui import QColor, QLinearGradient, QPainter, QPen, QRadialGradient
from PyQt6.QtWidgets import QWidget

from ..theme import theme


class SeekBar(QWidget):
    seekRequested = pyqtSignal(float)
    scrubStarted = pyqtSignal()
    scrubEnded = pyqtSignal()
    hoverTime = pyqtSignal(float, int, int)  # seconds, x, y
    hoverLeft = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setMouseTracking(True)
        self.setFixedHeight(30)
        self.setMinimumWidth(200)
        self.duration = 0.0
        self.position = 0.0
        self.chapters: list[dict] = []
        self.bookmarks: list[float] = []
        self.peaks: list[float] = []
        self.show_waveform = False
        self._hovering = False
        self._dragging = False
        self._hover_segment = -1
        self._hover_x = 0
        self._base_bar = 8.0
        self._bar = 8.0
        self._anim = QPropertyAnimation(self, b"barHeight", self)
        self._anim.setDuration(150)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

    # animated track thickness
    def get_bar_height(self) -> float:
        return self._bar

    def set_bar_height(self, value: float) -> None:
        self._bar = value
        self.update()

    barHeight = pyqtProperty(float, get_bar_height, set_bar_height)

    def set_track_thickness(self, px: float) -> None:
        self._base_bar = max(4.0, min(26.0, float(px)))
        self._bar = self._base_bar
        self.setFixedHeight(max(24, int(self._base_bar + 16)))
        self.update()

    def set_media(self, duration: float, chapters: list[dict] | None = None,
                  bookmarks: list[float] | None = None,
                  peaks: list[float] | None = None) -> None:
        self.duration = max(0.0, duration)
        self.set_chapters(chapters or [])
        self.bookmarks = bookmarks or []
        self.peaks = peaks or []
        self.update()

    def set_position(self, position: float) -> None:
        if self._dragging:
            return
        self.position = max(0.0, position)
        self.update()

    def set_chapters(self, chapters: list[dict]) -> None:
        ordered = sorted((dict(chapter) for chapter in chapters),
                         key=lambda item: float(item.get("start", 0)))
        for index, chapter in enumerate(ordered):
            start = max(0.0, float(chapter.get("start", 0)))
            end = float(chapter.get("end", 0) or 0)
            if end <= start:
                end = (float(ordered[index + 1].get("start", self.duration))
                       if index + 1 < len(ordered) else self.duration)
            chapter["start"] = start
            chapter["end"] = max(start, end)
        self.chapters = ordered
        self.update()

    def set_bookmarks(self, marks: list[float]) -> None:
        self.bookmarks = marks or []
        self.update()

    # -- geometry helpers ------------------------------------------------
    def _fraction(self, x: float) -> float:
        return max(0.0, min(1.0, x / max(1, self.width())))

    def _time_at(self, x: float) -> float:
        return self._fraction(x) * self.duration

    def _segment_at(self, x: float) -> int:
        if not self.chapters:
            return 0
        t = self._time_at(x)
        for i, chapter in enumerate(self.chapters):
            start = float(chapter.get("start", 0))
            end = float(chapter.get("end", self.duration))
            if start <= t < end or (i == len(self.chapters) - 1
                                    and start <= t <= end):
                return i
        return len(self.chapters) - 1

    # -- events ----------------------------------------------------------
    def enterEvent(self, event) -> None:
        self._hovering = True
        self._anim.stop()
        self._anim.setStartValue(self._bar)
        self._anim.setEndValue(self._base_bar + 4.0)
        self._anim.start()
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self._hovering = False
        self._dragging = False
        self._hover_segment = -1
        self._anim.stop()
        self._anim.setStartValue(self._bar)
        self._anim.setEndValue(self._base_bar)
        self._anim.start()
        self.hoverLeft.emit()
        self.update()
        super().leaveEvent(event)

    def mousePressEvent(self, event) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.duration > 0:
            self._dragging = True
            t = self._time_at(event.position().x())
            self.position = t
            self.scrubStarted.emit()
            self.seekRequested.emit(t)
            self.update()
        super().mousePressEvent(event)

    def mouseMoveEvent(self, event) -> None:
        x = event.position().x()
        self._hover_x = int(x)
        segment = self._segment_at(x)
        if segment != self._hover_segment:
            self._hover_segment = segment
            self.update()
        elif self.show_waveform:
            self.update()
        if self.duration > 0:
            self.hoverTime.emit(self._time_at(x), int(x), int(event.position().y()))
        if self._dragging and self.duration > 0:
            t = self._time_at(x)
            self.position = t
            self.update()
            self.seekRequested.emit(t)
        super().mouseMoveEvent(event)

    def mouseReleaseEvent(self, event) -> None:
        if self._dragging:
            if self.duration > 0:
                t = self._time_at(event.position().x())
                self.position = t
                self.seekRequested.emit(t)
            self._dragging = False
            self.scrubEnded.emit()
            self.update()
        super().mouseReleaseEvent(event)

    # -- painting --------------------------------------------------------
    def paintEvent(self, event) -> None:
        tokens = theme()
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        w = self.width()
        h = self.height()
        cy = h / 2
        bar_h = self._bar
        left = 2.0
        right = w - 2.0
        progress = max(0.0, min(1.0, self.position / self.duration)) if self.duration > 0 else 0.0
        knob_x = left + (right - left) * progress

        # Audio Waveform mode (vertical bars colored up to playhead, muted after)
        if self.show_waveform:
            peaks = self.peaks if self.peaks else [
                0.22 + 0.68 * abs(((i * 37) % 19) / 18.0 - 0.5) * 1.8 for i in range(140)
            ]
            painter.setPen(Qt.PenStyle.NoPen)
            step = 3.2
            count = max(12, int((right - left) / step))
            for i in range(count):
                px = left + i * step
                idx = min(len(peaks) - 1, int(i * len(peaks) / count))
                amp = max(0.14, min(1.0, float(peaks[idx])))
                bh = max(4.0, amp * (h - 6.0))
                painter.setBrush(QColor(tokens.accent) if px <= knob_x else QColor("#555555"))
                painter.drawRoundedRect(QRectF(px, cy - bh / 2, 1.8, bh), 0.9, 0.9)
            if self._hovering:
                glow = QRadialGradient(QPointF(self._hover_x, cy), 42)
                accent_glow = QColor(tokens.accent)
                accent_glow.setAlpha(50)
                no_glow = QColor(tokens.accent)
                no_glow.setAlpha(0)
                glow.setColorAt(0, accent_glow)
                glow.setColorAt(1, no_glow)
                painter.setBrush(glow)
                painter.drawEllipse(QPointF(self._hover_x, cy), 42, 15)
            # Playhead vertical pill
            painter.setBrush(QColor("#F2F2F2"))
            painter.drawRoundedRect(QRectF(max(left, min(right - 3, knob_x - 1.5)), cy - 9, 3.0, 18.0), 1.5, 1.5)
            painter.end()
            return

        track_rect = QRectF(left, cy - bar_h / 2, right - left, bar_h)
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QColor(tokens.track))
        painter.drawRoundedRect(track_rect, 3, 3)

        # hovered chapter segment highlight
        if self.chapters and self._hover_segment >= 0:
            chapter = self.chapters[self._hover_segment]
            start = float(chapter.get("start", 0)) / max(0.001, self.duration)
            end = float(chapter.get("end", self.duration)) / max(0.001, self.duration)
            seg = QRectF(left + (right - left) * start, cy - bar_h / 2,
                         max(2.0, (right - left) * (end - start)), bar_h)
            painter.setBrush(QColor(tokens.text))
            painter.setOpacity(0.10)
            painter.drawRoundedRect(seg, 3, 3)
            painter.setOpacity(1.0)

        if self.duration > 0:
            fraction = max(0.0, min(1.0, self.position / self.duration))
            fill = QRectF(left, cy - bar_h / 2, (right - left) * fraction, bar_h)
            accent = QLinearGradient(fill.topLeft(), fill.topRight())
            accent.setColorAt(0, QColor(tokens.accent))
            accent.setColorAt(1, QColor(tokens.accent_hover))
            painter.setBrush(accent)
            painter.drawRoundedRect(fill, 3, 3)
        else:
            fraction = 0.0

        # chapter boundaries
        if self.chapters and self.duration > 0:
            painter.setPen(QPen(QColor(tokens.canvas), 1.6))
            for chapter in self.chapters[1:]:
                x = left + (right - left) * max(0.0, min(1.0, float(chapter.get("start", 0)) / self.duration))
                painter.drawLine(QPointF(x, cy - bar_h / 2 + 1), QPointF(x, cy + bar_h / 2 - 1))

        # bookmarks as pins above the bar
        if self.bookmarks and self.duration > 0:
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(tokens.accent))
            for mark in self.bookmarks:
                x = left + (right - left) * max(0.0, min(1.0, float(mark) / self.duration))
                painter.drawRoundedRect(QRectF(x - 1.5, cy - bar_h / 2 - 7, 3, 4), 1, 1)

        # playhead: vertical rounded pill 4 x 14
        if self.duration > 0:
            thumb_x = left + (right - left) * fraction
            painter.setBrush(QColor(tokens.text))
            painter.setPen(Qt.PenStyle.NoPen)
            painter.drawRoundedRect(QRectF(thumb_x - 2, cy - 7, 4, 14), 2, 2)
            painter.setBrush(QColor(tokens.accent))
            painter.drawRoundedRect(QRectF(thumb_x - 1, cy - 5, 2, 10), 1, 1)
        painter.end()
