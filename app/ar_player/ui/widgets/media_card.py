"""Poster card used across Home, Library, Drawer and Queue."""
from __future__ import annotations

import threading
from pathlib import Path
from PyQt6.QtCore import QMimeData, QPoint, QRectF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QDrag, QFont, QLinearGradient, QPainter, QPen, QPixmap
from PyQt6.QtWidgets import QApplication, QWidget

from ..theme import theme
from ..theme.icons import IconFactory
from .artwork import paint_artwork


def image_key(path: str) -> str:
    return path or "placeholder"


class MediaCard(QWidget):
    activated = pyqtSignal(dict)
    bookmarkClicked = pyqtSignal(dict)
    queueClicked = pyqtSignal(dict)
    menuRequested = pyqtSignal(dict, QPoint)
    _thumbReady = pyqtSignal(str, str)
    _thumb_cache: dict[str, QPixmap] = {}
    _thumb_pending: set[str] = set()

    def __init__(self, row: dict, width: int = 286, compact: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.row = dict(row)
        self.card_width = width
        self.compact = compact
        self.bookmarked = False
        self.hovered = False
        self._hover_bookmark = False
        self._hover_queue = False
        thumb_h = int(width * 0.5625)
        self.thumb_rect = QRectF(0, 0, width, thumb_h)
        self.setFixedSize(width, thumb_h + (34 if compact else 50))
        self.setMouseTracking(True)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setToolTip(str(row.get("title") or ""))
        self._thumbReady.connect(self._on_thumb_ready)
        self._ensure_thumbnail()

    def _ensure_thumbnail(self) -> None:
        path = str(self.row.get("path") or "")
        if not path or path.startswith("demo://") or self.row.get("kind") == "audio":
            return
        if path in self._thumb_cache or path in self._thumb_pending:
            return
        if not Path(path).is_file():
            return
        self._thumb_pending.add(path)
        dur = float(self.row.get("duration_sec") or 0)
        seek_sec = max(15.0, min(180.0, dur * 0.12)) if dur > 20 else 2.0

        def _worker() -> None:
            from ...services.thumbnails import hover_frame
            img = hover_frame(path, seek_sec, 480, 270)
            self._thumbReady.emit(path, str(img) if img.exists() else "")

        threading.Thread(target=_worker, daemon=True).start()

    def _on_thumb_ready(self, path: str, img_path: str) -> None:
        self._thumb_pending.discard(path)
        if img_path:
            pix = QPixmap(img_path)
            if not pix.isNull():
                self._thumb_cache[path] = pix
                if str(self.row.get("path") or "") == path:
                    self.update()

    def set_row(self, row: dict) -> None:
        self.row = dict(row)
        self.update()

    def set_bookmarked(self, value: bool) -> None:
        self.bookmarked = value
        self.update()

    @property
    def progress(self) -> float:
        try:
            value = float(self.row.get("progress") or self.row.get("percent") or 0)
        except (TypeError, ValueError):
            value = 0.0
        if value > 1.5:
            value /= 100.0
        return max(0.0, min(1.0, value))

    def _bookmark_rect(self) -> QRectF:
        return QRectF(self.thumb_rect.right() - 31, 7, 24, 24)

    def _queue_rect(self) -> QRectF:
        return QRectF(self.thumb_rect.right() - 61, 7, 24, 24)

    # -- paint -----------------------------------------------------------
    def paintEvent(self, event) -> None:
        t = theme()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        width = self.width()
        thumb = QRectF(0, 0, width, self.thumb_rect.height())
        path = str(self.row.get("path") or "")
        real_pix = self._thumb_cache.get(path)
        if real_pix is not None and not real_pix.isNull():
            from PyQt6.QtGui import QPainterPath
            clip = QPainterPath()
            clip.addRoundedRect(thumb, 6, 6)
            p.save()
            p.setClipPath(clip)
            scaled = real_pix.scaled(int(thumb.width()), int(thumb.height()),
                                     Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                                     Qt.TransformationMode.SmoothTransformation)
            sx = int((thumb.width() - scaled.width()) / 2)
            sy = int((thumb.height() - scaled.height()) / 2)
            p.drawPixmap(sx, sy, scaled)
            p.restore()
        elif self.hovered:
            paint_artwork(p, thumb.adjusted(-1, -1, 1, 1), self._seed(), rounded=6)
        else:
            paint_artwork(p, thumb, self._seed(), rounded=6)

        # readable bottom gradient
        shade = QLinearGradient(0, thumb.height() * 0.55, 0, thumb.height())
        shade.setColorAt(0, QColor(0, 0, 0, 0))
        shade.setColorAt(1, QColor(0, 0, 0, 150))
        p.save()
        p.setClipRect(thumb)
        p.fillRect(thumb, shade)
        p.restore()

        if self.hovered:
            p.setPen(QPen(QColor(t.accent), 1.2))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(thumb.adjusted(0.5, 0.5, -0.5, -0.5), 6, 6)
            # play affordance (rectangular, never a pill)
            play_rect = QRectF(12, thumb.height() - 44, 26, 26)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(t.accent))
            p.drawRoundedRect(play_rect, 4, 4)
            p.drawPixmap(int(play_rect.x() + 5), int(play_rect.y() + 5),
                         IconFactory.pixmap("play", 16, t.on_accent, t.accent))
            # queue affordance
            qr = self._queue_rect()
            p.setBrush(QColor(20, 20, 20, 185))
            p.drawRoundedRect(qr, 4, 4)
            p.drawPixmap(int(qr.x() + 4), int(qr.y() + 4),
                         IconFactory.pixmap("plus", 16, t.text, t.accent))

        # bookmark three-state affordance
        br = self._bookmark_rect()
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(20, 20, 20, 185) if (self.hovered or self.bookmarked) else QColor(20, 20, 20, 90))
        p.drawRoundedRect(br, 4, 4)
        icon = "bookmark_solid" if self.bookmarked else ("bookmark_add" if self._hover_bookmark else "bookmark")
        p.drawPixmap(int(br.x() + 4), int(br.y() + 4),
                     IconFactory.pixmap(icon, 16, t.accent if self.bookmarked else t.text, t.accent))

        # duration badge
        duration = float(self.row.get("duration_sec") or 0)
        if duration:
            badge = _duration_badge(duration)
            fm = p.fontMetrics()
            bw = fm.horizontalAdvance(badge) + 12
            rect = QRectF(thumb.right() - bw - 8, thumb.bottom() - 24, bw, 17)
            p.setBrush(QColor(12, 12, 12, 200))
            p.drawRoundedRect(rect, 3, 3)
            p.setPen(QColor("#EDEDED"))
            font = p.font()
            font.setPixelSize(10)
            font.setWeight(600)
            p.setFont(font)
            p.drawText(rect, Qt.AlignmentFlag.AlignCenter, badge)

        # progress rail — 3 px accent bar on the bottom edge of the thumbnail
        progress = self.progress
        if progress > 0.001:
            rail = QRectF(0, thumb.height() - 3, width, 3)
            p.setBrush(QColor(0, 0, 0, 120))
            p.drawRect(rail)
            p.setBrush(QColor(t.accent))
            p.drawRect(QRectF(0, thumb.height() - 3, width * progress, 3))
            if self.row.get("watched"):
                p.setBrush(QColor(t.accent))
                p.drawRect(QRectF(0, thumb.height() - 3, width, 3))

        # text block
        title = str(self.row.get("title") or "Untitled")
        meta = self._meta()
        p.setPen(QColor(t.text))
        font = p.font()
        font.setPixelSize(13 if self.compact else 14)
        font.setWeight(600)
        p.setFont(font)
        fm = p.fontMetrics()
        p.drawText(QRectF(1, thumb.height() + 6, width - 2, 19),
                   Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(title, Qt.TextElideMode.ElideRight, width - 2))
        p.setPen(QColor(t.muted))
        font.setPixelSize(11)
        font.setWeight(400)
        p.setFont(font)
        fm = p.fontMetrics()
        p.drawText(QRectF(1, thumb.height() + 24, width - 2, 16),
                   Qt.AlignmentFlag.AlignVCenter,
                   fm.elidedText(meta, Qt.TextElideMode.ElideRight, width - 2))
        p.end()

    def _seed(self) -> str:
        row = self.row
        return str(row.get("artwork") or row.get("series") or row.get("album")
                   or row.get("title") or "harbour").split("::")[0].replace(" ", "-").lower()

    def _meta(self) -> str:
        row = self.row
        parts = []
        if row.get("series"):
            parts.append(str(row["series"]))
        if row.get("season") is not None and row.get("episode") is not None:
            parts.append(f"S{int(row['season']):02d}E{int(row['episode']):02d}")
        elif row.get("artist"):
            parts.append(str(row["artist"]))
        if row.get("album"):
            parts.append(str(row["album"]))
        if not parts and row.get("year"):
            parts.append(str(row["year"]))
        if self.progress > 0 and not row.get("watched"):
            parts.append(f"{int(self.progress * 100)}% watched")
        return "  ·  ".join(parts) or "Video"

    # -- interaction -----------------------------------------------------
    def enterEvent(self, event) -> None:
        self.hovered = True
        self.update()
        super().enterEvent(event)

    def leaveEvent(self, event) -> None:
        self.hovered = False
        self._hover_bookmark = False
        self._hover_queue = False
        self.update()
        super().leaveEvent(event)

    def mouseMoveEvent(self, event) -> None:
        pos = event.position()
        hb = self._bookmark_rect().contains(pos)
        hq = self._queue_rect().contains(pos) and self.hovered
        if hb != self._hover_bookmark or hq != self._hover_queue:
            self._hover_bookmark, self._hover_queue = hb, hq
            self.update()
        super().mouseMoveEvent(event)

    def mousePressEvent(self, event) -> None:
        pos = event.position()
        if event.button() == Qt.MouseButton.LeftButton:
            if self._bookmark_rect().contains(pos):
                self.bookmarkClicked.emit(self.row)
                return
            if self._queue_rect().contains(pos) and self.hovered:
                self.queueClicked.emit(self.row)
                return
            if event.position().y() <= self.thumb_rect.height():
                self.activated.emit(self.row)
        elif event.button() == Qt.MouseButton.RightButton:
            self.menuRequested.emit(self.row, event.globalPosition().toPoint())
        super().mousePressEvent(event)

    def mouseDoubleClickEvent(self, event) -> None:
        if event.position().y() <= self.thumb_rect.height():
            self.activated.emit(self.row)
        super().mouseDoubleClickEvent(event)

    def startDrag(self) -> None:
        drag = QDrag(self)
        mime = QMimeData()
        mime.setData("application/x-ar-media", str(self.row.get("id", "")).encode())
        mime.setText(str(self.row.get("title", "")))
        drag.setMimeData(mime)
        pixmap = self.grab().scaledToWidth(180, Qt.TransformationMode.SmoothTransformation)
        drag.setPixmap(pixmap)
        drag.setHotSpot(QPoint(20, 20))
        drag.exec(Qt.DropAction.CopyAction)


def _duration_badge(seconds: float) -> str:
    seconds = int(seconds)
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    return f"{h}:{m:02d}:{s:02d}" if h else f"{m}:{s:02d}"
