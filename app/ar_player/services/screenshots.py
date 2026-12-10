"""Frame capture: FFmpeg for real media, a painted still for preview content."""
from __future__ import annotations

import logging
import time
from pathlib import Path

from PyQt6.QtCore import QRectF, Qt
from PyQt6.QtGui import QColor, QFont, QImage, QLinearGradient, QPainter

from ..constants import DATA_DIR
from ..ui.widgets.artwork import paint_artwork
from ..ui.widgets.common import clock
from . import ffmpeg

log = logging.getLogger(__name__)


def default_directory() -> Path:
    pictures = Path.home() / "Pictures"
    directory = pictures / "AR Player" if pictures.exists() else DATA_DIR / "captures"
    directory.mkdir(parents=True, exist_ok=True)
    return directory


def _painted_still(controller, destination: Path) -> Path | None:
    media = controller.media or {}
    image = QImage(1920, 1080, QImage.Format.Format_ARGB32_Premultiplied)
    image.fill(QColor("#090909"))
    painter = QPainter(image)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    paint_artwork(painter, QRectF(0, 0, 1920, 1080),
                  str(media.get("artwork") or "harbour"), grain=True)
    shade = QLinearGradient(0, 700, 0, 1080)
    shade.setColorAt(0, QColor(0, 0, 0, 0))
    shade.setColorAt(1, QColor(0, 0, 0, 225))
    painter.fillRect(QRectF(0, 700, 1920, 380), shade)
    title = str(media.get("title") or "Preview")
    subtitle = "  ·  ".join(str(x) for x in (
        media.get("series") or "", (f"S{int(media['season']):02d}E{int(media['episode']):02d}"
                                    if media.get("season") is not None else ""),
        f"at {clock(controller.position)}") if x)
    painter.setPen(QColor("#F4F4F4"))
    font = painter.font()
    font.setPixelSize(46)
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.drawText(QRectF(92, 830, 1600, 58), Qt.AlignmentFlag.AlignLeft, title)
    painter.setPen(QColor("#C9C9C9"))
    font.setPixelSize(22)
    font.setWeight(QFont.Weight.Normal)
    painter.setFont(font)
    painter.drawText(QRectF(94, 896, 1500, 34), Qt.AlignmentFlag.AlignLeft, subtitle)
    painter.setPen(QColor("#E88318"))
    font.setPixelSize(16)
    font.setWeight(QFont.Weight.DemiBold)
    painter.setFont(font)
    painter.drawText(QRectF(94, 956, 1200, 24), Qt.AlignmentFlag.AlignLeft,
                     "AR PLAYER  ·  STILL CAPTURE")
    painter.end()
    try:
        if image.save(str(destination), "PNG"):
            return destination
    except Exception as exc:
        log.warning("painted still failed: %s", exc)
    return None


def save_screenshot(controller, directory: str | Path | None = None,
                    stage=None) -> Path | None:
    """Save the current frame. Returns the written path, or None."""
    media = getattr(controller, "media", {}) or {}
    folder = Path(directory).expanduser() if directory else default_directory()
    folder.mkdir(parents=True, exist_ok=True)
    stamp = time.strftime("%Y%m%d-%H%M%S")
    title = str(media.get("title") or "frame").strip().replace(" ", "-")[:48] or "frame"
    path = folder / f"{stamp}-{title}.png"
    source = str(media.get("path") or "")
    if source and not source.startswith("demo://") and Path(source).exists() and ffmpeg.ffmpeg_path():
        try:
            if ffmpeg.screenshot(source, float(getattr(controller, "position", 0)), path):
                return path
        except Exception as exc:
            log.debug("ffmpeg screenshot failed: %s", exc)
    if stage is not None:
        try:
            pixmap = stage.grab()
            if not pixmap.isNull() and pixmap.save(str(path), "PNG"):
                return path
        except Exception:
            pass
    return _painted_still(controller, path)


def copy_frame(controller, stage=None) -> bool:
    """Copy the current frame into the clipboard."""
    from PyQt6.QtGui import QGuiApplication
    from PyQt6.QtWidgets import QApplication
    media = getattr(controller, "media", {}) or {}
    source = str(media.get("path") or "")
    image: QImage | None = None
    if stage is not None:
        pixmap = stage.grab()
        if not pixmap.isNull():
            image = pixmap.toImage()
    if image is None and source and not source.startswith("demo://") and Path(source).exists():
        temporary = default_directory() / "_copy_frame.png"
        if ffmpeg.screenshot(source, float(getattr(controller, "position", 0)), temporary):
            image = QImage(str(temporary))
    if image is not None and not image.isNull():
        QApplication.clipboard().setImage(image)
        return True
    return False
