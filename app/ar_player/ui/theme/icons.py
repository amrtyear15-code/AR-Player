"""Original geometric SVG icon system for AR Player.

Every icon is authored here as a small 24x24 SVG using #CURRENT for the
monochrome stroke colour and #ACCENT for the optional duotone highlight.
No third-party icon artwork is used.
"""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

from ...constants import ICON_DIR

_WRAP = ('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 24 24" '
         'fill="none" stroke="#CURRENT" stroke-width="1.5" '
         'stroke-linecap="round" stroke-linejoin="round">{body}</svg>')

# Simple, original line geometry. Filled marks use fill="#CURRENT" stroke="none".
PATHS: dict[str, str] = {
    "menu": '<circle cx="5" cy="12" r="1.4" fill="#CURRENT" stroke="none"/><circle cx="12" cy="12" r="1.4" fill="#CURRENT" stroke="none"/><circle cx="19" cy="12" r="1.4" fill="#CURRENT" stroke="none"/>',
    "more": '<circle cx="5" cy="12" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="12" cy="12" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="19" cy="12" r="1.2" fill="#CURRENT" stroke="none"/>',
    "play": '<path d="M8 5.5v13l10-6.5z" fill="#CURRENT" stroke="none"/>',
    "pause": '<rect x="6.5" y="5" width="3.6" height="14" rx="1" fill="#CURRENT" stroke="none"/><rect x="13.9" y="5" width="3.6" height="14" rx="1" fill="#CURRENT" stroke="none"/>',
    "stop": '<rect x="6.5" y="6.5" width="11" height="11" rx="1.2" fill="#CURRENT" stroke="none"/>',
    "prev": '<path d="M18 6v12M6 6l8 6-8 6z" fill="#CURRENT" stroke="none"/>',
    "next": '<path d="M6 6v12M18 6l-8 6 8 6z" fill="#CURRENT" stroke="none"/>',
    "back10": '<path d="M11 7H6v5"/><path d="M6.6 11.4A7 7 0 1 0 9 5.7"/>',
    "forward10": '<path d="M13 7h5v5"/><path d="M17.4 11.4A7 7 0 1 1 15 5.7"/>',
    "volume": '<path d="M4 9.5h3.5L12 5.8v12.4l-4.5-3.7H4z" fill="#CURRENT" stroke="none"/><path d="M15.5 8.6a5 5 0 0 1 0 6.8M18.2 6a8.5 8.5 0 0 1 0 12"/>',
    "volume_low": '<path d="M4 9.5h3.5L12 5.8v12.4l-4.5-3.7H4z" fill="#CURRENT" stroke="none"/><path d="M15.5 9a4.5 4.5 0 0 1 0 6"/>',
    "volume_mute": '<path d="M4 9.5h3.5L12 5.8v12.4l-4.5-3.7H4z" fill="#CURRENT" stroke="none"/><path d="M16 9.5l5 5m0-5l-5 5"/>',
    "volume_off": '<path d="M4 9.5h3.5L12 5.8v12.4l-4.5-3.7H4z" fill="#CURRENT" stroke="none"/><path d="M16 9.5l5 5m0-5l-5 5"/>',
    "subtitle": '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M6.5 11h4M6.5 14.2h2.5M13 11h4.5M16 14.2h1.5"/>',
    "subtitles": '<rect x="2.5" y="5" width="19" height="14" rx="2.2"/><path d="M10.3 9.8a2.3 2.3 0 1 0 0 4.4M16.7 9.8a2.3 2.3 0 1 0 0 4.4"/>',
    "audio": '<path d="M4 9.5h3.5L12 5.8v12.4l-4.5-3.7H4z"/><path d="M15.5 8.8a4.8 4.8 0 0 1 0 6.4M18.2 6.2a8.2 8.2 0 0 1 0 11.6"/>',
    "skip_back": '<path d="M11 7H6v5"/><path d="M6.6 11.4A7 7 0 1 0 9 5.7"/>',
    "skip_forward": '<path d="M13 7h5v5"/><path d="M17.4 11.4A7 7 0 1 1 15 5.7"/>',
    "frame_back": '<path d="M7 6v12M17 6l-7 6 7 6z"/>',
    "frame_forward": '<path d="M17 6v12M7 6l7 6-7 6z"/>',
    "ab_loop": '<path d="M5 9h11l-2.5-2.5M19 15H8l2.5 2.5"/><circle cx="6.5" cy="15" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="17.5" cy="9" r="1.2" fill="#CURRENT" stroke="none"/>',
    "sliders": '<path d="M4 7h16M4 12h16M4 17h16"/><circle cx="9" cy="7" r="2" fill="#CURRENT" stroke="none"/><circle cx="15" cy="12" r="2" fill="#CURRENT" stroke="none"/><circle cx="10" cy="17" r="2" fill="#CURRENT" stroke="none"/>',
    "gauge": '<path d="M4.5 17a8.5 8.5 0 1 1 15 0"/><path d="M12 13l4-4"/><circle cx="12" cy="13" r="1.3" fill="#CURRENT" stroke="none"/>',
    "user": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-4 3.4-6 7-6s6.2 2 7 6"/>',
    "sidebar": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M15 4.5v15"/><path d="M17.6 9h.1M17.6 12h.1M17.6 15h.1"/>',
    "sidebar_right": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M15 4.5v15"/><path d="M17.6 9h.1M17.6 12h.1M17.6 15h.1"/>',
    "sidebar_left": '<rect x="3.5" y="4.5" width="17" height="15" rx="2"/><path d="M9 4.5v15"/>',
    "fullscreen": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "fullscreen_exit": '<path d="M9 4v5H4M15 4v5h5M9 20v-5H4M15 20v-5h5"/>',
    "pin": '<path d="M9 4h6l-.6 5 3 3v2H6.6v-2l3-3z"/><path d="M12 14v6"/>',
    "pip": '<rect x="3" y="5" width="18" height="14" rx="2"/><rect x="12" y="11.5" width="7" height="5.2" rx="1" fill="#CURRENT" stroke="none"/>',
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="5.5" y="5.5" width="13" height="13" rx="1.5"/>',
    "restore": '<rect x="4.5" y="8" width="11" height="11" rx="1.5"/><path d="M8.5 8V5.5h11v11H17"/>',
    "close": '<path d="M6 6l12 12M18 6L6 18"/>',
    "home": '<path d="M4 11l8-6.5 8 6.5"/><path d="M6 10.2V19h12v-8.8"/><path d="M10 19v-5h4v5"/>',
    "videos": '<rect x="3" y="5.5" width="18" height="13" rx="2"/><path d="M10 9.5l4.5 2.5-4.5 2.5z" fill="#CURRENT" stroke="none"/>',
    "music": '<path d="M9 18V6l10-2v12"/><circle cx="6.5" cy="18" r="2.5"/><circle cx="16.5" cy="16" r="2.5"/>',
    "network": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.6 2.4 3.8 5.3 3.8 8.5S14.6 18.1 12 20.5C9.4 18.1 8.2 15.2 8.2 12S9.4 5.9 12 3.5z"/>',
    "playlists": '<path d="M4 7h11M4 12h9M4 17h6"/><path d="M17 14v6"/><path d="M20 12v-4l-3 1"/>',
    "recent": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7v5.3l3.4 2"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "minus": '<path d="M5 12h14"/>',
    "search": '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l4.5 4.5"/>',
    "grid": '<rect x="4" y="4" width="7" height="7" rx="1.2"/><rect x="13" y="4" width="7" height="7" rx="1.2"/><rect x="4" y="13" width="7" height="7" rx="1.2"/><rect x="13" y="13" width="7" height="7" rx="1.2"/>',
    "list": '<path d="M9 6h11M9 12h11M9 18h11"/><circle cx="4.6" cy="6" r="1.1" fill="#CURRENT" stroke="none"/><circle cx="4.6" cy="12" r="1.1" fill="#CURRENT" stroke="none"/><circle cx="4.6" cy="18" r="1.1" fill="#CURRENT" stroke="none"/>',
    "sort": '<path d="M7 4v16M4 17l3 3 3-3"/><path d="M13 7h7M13 12h5M13 17h3"/>',
    "filter": '<path d="M4 5h16l-6 7v6l-4 2v-8z"/>',
    "chevron_down": '<path d="M6 9.5l6 6 6-6"/>',
    "chevron_right": '<path d="M9.5 6l6 6-6 6"/>',
    "chevron_left": '<path d="M14.5 6l-6 6 6 6"/>',
    "chevron_up": '<path d="M6 14.5l6-6 6 6"/>',
    "folder": '<path d="M3.5 7.5A1.5 1.5 0 0 1 5 6h4l2 2h8a1.5 1.5 0 0 1 1.5 1.5v8A1.5 1.5 0 0 1 19 19H5a1.5 1.5 0 0 1-1.5-1.5z"/>',
    "bookmark": '<path d="M6.5 4.5h11v15l-5.5-3.5-5.5 3.5z"/>',
    "bookmark_add": '<path d="M6.5 4.5h11v15l-5.5-3.5-5.5 3.5z"/><path d="M12 8v5M9.5 10.5h5"/>',
    "bookmark_solid": '<path d="M6.5 4.5h11v15l-5.5-3.5-5.5 3.5z" fill="#ACCENT" stroke="#ACCENT"/>',
    "settings": '<circle cx="12" cy="12" r="3.1"/><path d="M12 3.5v2.2M12 18.3v2.2M4.9 7.7l1.9 1.1M17.2 15.2l1.9 1.1M4.9 16.3l1.9-1.1M17.2 8.8l1.9-1.1"/>',
    "queue": '<path d="M4 6h10M4 10.5h10M4 15h10"/><path d="M4 19.5h10"/><path d="M17.5 8.5l4 2.3-4 2.2z" fill="#ACCENT" stroke="none"/>',
    "chapters": '<path d="M5 4.5h13.5v15H5z"/><path d="M8.5 8.5h6M8.5 12h6M8.5 15.5h6"/><path d="M8.5 4.5v15" stroke="#ACCENT"/>',
    "subtitles_studio": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M6.5 9.5h5M6.5 13h8M6.5 16.5h3" stroke="#ACCENT"/><path d="M14 9.5h3.5"/>',
    "audio_studio": '<path d="M4 14V9.5M8 17V7M12 15V9M16 18V5.5M20 14.5V9"/><path d="M4 19.5h16" stroke="#ACCENT"/>',
    "video_studio": '<rect x="3" y="6" width="13" height="12" rx="2"/><path d="M16 10.5l4.5-2.5v8L16 13.5" stroke="#ACCENT"/>',
    "playback_studio": '<circle cx="12" cy="12" r="8.5"/><path d="M10 8.5l5.5 3.5-5.5 3.5z" fill="#ACCENT" stroke="#ACCENT"/>',
    "back": '<path d="M19 12H5M11 6l-6 6 6 6"/>',
    "forward": '<path d="M5 12h14M13 6l6 6-6 6"/>',
    "star": '<path d="M12 4l2.4 5 5.6.7-4.1 3.9 1.1 5.4-5-2.8-5 2.8 1.1-5.4L4 9.7 9.6 9z"/>',
    "record": '<circle cx="12" cy="12" r="7" fill="#E84D38" stroke="none"/><circle cx="12" cy="12" r="3.4" fill="#F4F4F4" stroke="none"/>',
    "camera": '<path d="M4 8.5A1.5 1.5 0 0 1 5.5 7h9A1.5 1.5 0 0 1 16 8.5v7A1.5 1.5 0 0 1 14.5 17h-9A1.5 1.5 0 0 1 4 15.5z"/><path d="M16 11l4-2.5v7L16 13"/>',
    "repeat": '<path d="M5 8.5h11.5l-2.5-2.5M19 15.5H7.5L10 18"/>',
    "shuffle": '<path d="M4 7h3c3 0 4.5 2.5 6 5s3 5 6 5h1"/><path d="M17 4l3 3-3 3M17 14l3 3-3 3"/>',
    "zoom": '<circle cx="10.5" cy="10.5" r="6"/><path d="M15 15l4.5 4.5M8 10.5h5M10.5 8v5"/>',
    "hdr": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M6.5 9.5v5M10 9.5v5M6.5 12H10M12.5 9.5v5h1.6a2.5 2.5 0 0 0 0-5zM18 9.5v5M18 12h1.5a1.3 1.3 0 0 0 0-2.5H18"/>',
    "screenshot": '<path d="M4 8h3l1.5-2h7L17 8h3v11H4z"/><circle cx="12" cy="13" r="3.2"/>',
    "trash": '<path d="M5 7h14M9.5 7V4.5h5V7M7 7l1 12.5h8L17 7"/><path d="M10 10.5v6M14 10.5v6"/>',
    "link": '<path d="M10 14a4 4 0 0 0 5.6 0l2.4-2.4a4 4 0 0 0-5.6-5.6L11 7.4"/><path d="M14 10a4 4 0 0 0-5.6 0L6 12.4a4 4 0 0 0 5.6 5.6l1.4-1.4"/>',
    "check": '<path d="M5 12.5l4.2 4.2L19 7"/>',
    "moon": '<path d="M19 14.5A7.5 7.5 0 0 1 9.5 5 8 8 0 1 0 19 14.5z"/>',
    "sun": '<circle cx="12" cy="12" r="4"/><path d="M12 3v2M12 19v2M3 12h2M19 12h2M5.6 5.6l1.4 1.4M17 17l1.4 1.4M18.4 5.6L17 7M7 17l-1.4 1.4"/>',
    "skip_intro": '<path d="M4 6l7 6-7 6zM13 6l7 6-7 6z" fill="#CURRENT" stroke="none"/>',
    "waveform": '<path d="M3 12h2M7 8v8M11 5v14M15 9v6M19 6v12M22 12h-1"/>',
    "keyboard": '<rect x="3" y="6" width="18" height="12" rx="2"/><path d="M6 9.5h.1M9 9.5h.1M12 9.5h.1M15 9.5h.1M18 9.5h.1M7.5 13h.1M10.5 13h.1M13.5 13h.1M16.5 13h.1M8 16h8"/>',
    "monitor": '<rect x="3" y="4.5" width="18" height="12.5" rx="2"/><path d="M9 20.5h6M12 17v3.5"/>',
    "clock": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.5V12l3 2"/>',
    "bell": '<path d="M6 16.5V11a6 6 0 0 1 12 0v5.5l1.5 2H4.5z"/><path d="M10 20.5h4"/>',
    "download": '<path d="M12 4v11M7.5 10.5L12 15l4.5-4.5M4 19.5h16"/>',
    "edit": '<path d="M4 20l4.5-1 10-10-3.5-3.5-10 10z"/><path d="M13.5 6.5L17 10"/>',
    "info": '<circle cx="12" cy="12" r="8.5"/><path d="M12 11v5.5M12 8h.1"/>',
    "expand": '<path d="M4 9V4h5M20 9V4h-5M4 15v5h5M20 15v5h-5"/>',
    "theater": '<rect x="3" y="4.5" width="18" height="15" rx="2"/><path d="M9 10l3 2-3 2M15 10l-3 2 3 2"/>',
    "crop": '<path d="M7 3v14h14M3 7h14v14"/>',
    "speed": '<path d="M4.5 17a8.5 8.5 0 1 1 15 0"/><path d="M12 13l4-4"/><circle cx="12" cy="13" r="1.3" fill="#CURRENT" stroke="none"/>',
    "timer": '<circle cx="12" cy="13.5" r="7"/><path d="M12 9.5v4.5l3 2M9 3h6M12 3v2"/>',
    "disc": '<circle cx="12" cy="12" r="8.5"/><circle cx="12" cy="12" r="2.2"/><path d="M12 3.5v2M12 18.5v2"/>',
    "tv": '<rect x="3" y="6" width="18" height="13" rx="2"/><path d="M8 3l4 3 4-3"/>',
    "globe": '<circle cx="12" cy="12" r="8.5"/><path d="M3.5 12h17M12 3.5c2.6 2.4 3.8 5.3 3.8 8.5S14.6 18.1 12 20.5C9.4 18.1 8.2 15.2 8.2 12S9.4 5.9 12 3.5z"/>',
    "wifi": '<path d="M3 9a13 13 0 0 1 18 0M6.5 12.5a8 8 0 0 1 11 0M10 16a3.5 3.5 0 0 1 4 0"/><circle cx="12" cy="19" r="1" fill="#CURRENT" stroke="none"/>',
    "power": '<path d="M12 3v8"/><path d="M7 6.5a7 7 0 1 0 10 0"/>',
    "capture": '<circle cx="12" cy="12" r="3"/><path d="M4 8V5h3M20 8V5h-3M4 16v3h3M20 16v3h-3"/>',
    "convert": '<path d="M4 8h13l-3-3M20 16H7l3 3"/>',
    "profile": '<circle cx="12" cy="8.5" r="3.5"/><path d="M5 20c.8-4 3.4-6 7-6s6.2 2 7 6"/>',
    "list_music": '<path d="M4 6h10M4 10h7M4 14h7"/><circle cx="6" cy="19" r="2"/><path d="M13 17.5V8l6-1.5v9"/><circle cx="16.5" cy="17" r="2"/>',
    "layers": '<path d="M12 3.5l8.5 4.5L12 12.5 3.5 8z"/><path d="M3.5 12L12 16.5 20.5 12M3.5 16L12 20.5 20.5 16"/>',
    "sparkle": '<path d="M12 3l1.7 5.3L19 10l-5.3 1.7L12 17l-1.7-5.3L5 10l5.3-1.7z"/><path d="M18.5 15.5l.7 2 2 .7-2 .7-.7 2-.7-2-2-.7 2-.7z" stroke="#ACCENT"/>',
    "eye": '<path d="M2.5 12S6 6 12 6s9.5 6 9.5 6-3.5 6-9.5 6-9.5-6-9.5-6z"/><circle cx="12" cy="12" r="2.8"/>',
    "eye_off": '<path d="M4 4l16 16"/><path d="M9.5 5.8A9.4 9.4 0 0 1 12 5.5c6 0 9.5 6.5 9.5 6.5a16 16 0 0 1-2.6 3.2M6.5 8A16 16 0 0 0 2.5 12s3.5 6.5 9.5 6.5a9 9 0 0 0 3-.5"/>',
    "grip": '<circle cx="9" cy="6" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="15" cy="6" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="9" cy="12" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="15" cy="12" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="9" cy="18" r="1.2" fill="#CURRENT" stroke="none"/><circle cx="15" cy="18" r="1.2" fill="#CURRENT" stroke="none"/>',
}


def ensure_icon_files() -> None:
    """Write the authored SVG set to resources/icons on first run."""
    try:
        ICON_DIR.mkdir(parents=True, exist_ok=True)
        for name, body in PATHS.items():
            path = ICON_DIR / f"{name}.svg"
            if not path.exists():
                path.write_text(_WRAP.format(body=body), encoding="utf-8")
        emblem = ICON_DIR / "emblem.svg"
        if not emblem.exists():
            emblem.write_text(EMBLEM_SVG, encoding="utf-8")
    except OSError:
        pass


EMBLEM_SVG = """<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">
  <defs><linearGradient id="g" x1="0" y1="0" x2="1" y2="1">
    <stop offset="0" stop-color="#F2A03B"/><stop offset="1" stop-color="#D96D0A"/>
  </linearGradient></defs>
  <rect x="4" y="4" width="56" height="56" rx="13" fill="#1C1C1C" stroke="#3A3A3A"/>
  <path d="M22 19.5 L38 32 L22 44.5 Z" fill="url(#g)"/>
  <path d="M34 19.5 L50 32 L34 44.5 Z" fill="none" stroke="url(#g)" stroke-width="3" stroke-linejoin="round" opacity="0.85"/>
  <circle cx="16" cy="48" r="3.2" fill="#E88318"/>
</svg>"""


def paint_emblem(painter: QPainter, rect: QRectF) -> None:
    """Original geometric emblem: twin play chevrons inside a soft square."""
    painter.save()
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    side = min(rect.width(), rect.height())
    x = rect.x() + (rect.width() - side) / 2
    y = rect.y() + (rect.height() - side) / 2
    s = side / 64.0
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#232323"))
    painter.drawRoundedRect(QRectF(x + 3 * s, y + 3 * s, 58 * s, 58 * s), 13 * s, 13 * s)
    painter.setBrush(QColor("#E88318"))
    painter.drawEllipse(QRectF(x + 12 * s, y + 45 * s, 7 * s, 7 * s))
    pen = painter.pen()
    pen.setColor(QColor("#F0A044"))
    pen.setWidthF(max(1.4, 3.4 * s))
    painter.setPen(pen)
    from PyQt6.QtGui import QPainterPath
    tri = QPainterPath()
    tri.moveTo(x + 20 * s, y + 17 * s)
    tri.lineTo(x + 38 * s, y + 32 * s)
    tri.lineTo(x + 20 * s, y + 47 * s)
    tri.closeSubpath()
    painter.setBrush(QColor("#E88318"))
    painter.drawPath(tri)
    second = QPainterPath()
    second.moveTo(x + 33 * s, y + 18 * s)
    second.lineTo(x + 50 * s, y + 32 * s)
    second.lineTo(x + 33 * s, y + 46 * s)
    painter.setBrush(Qt.BrushStyle.NoBrush)
    painter.drawPath(second)
    painter.restore()


def emblem_pixmap(size: int = 32) -> QPixmap:
    dpr = 2.0
    pix = QPixmap(int(size * dpr), int(size * dpr))
    pix.setDevicePixelRatio(dpr)
    pix.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pix)
    paint_emblem(painter, QRectF(0, 0, size, size))
    painter.end()
    return pix


class IconFactory:
    """Renders cached SVG icons with a themeable stroke/accent colour."""

    _cache: dict[tuple, QPixmap] = {}

    @classmethod
    def pixmap(cls, name: str, size: int = 20, color: str = "#E5E5E5",
               accent: str = "#E88318") -> QPixmap:
        key = (name, size, color, accent)
        cached = cls._cache.get(key)
        if cached is not None:
            return cached
        body = PATHS.get(name, PATHS["info"])
        svg = _WRAP.format(body=body).replace("#CURRENT", color).replace("#ACCENT", accent)
        renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
        dpr = 2.0
        pix = QPixmap(int(size * dpr), int(size * dpr))
        pix.setDevicePixelRatio(dpr)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, size, size))
        painter.end()
        if len(cls._cache) > 800:
            cls._cache.clear()
        cls._cache[key] = pix
        return pix

    @classmethod
    def icon(cls, name: str, size: int = 20, color: str = "#E5E5E5",
             accent: str = "#E88318") -> QIcon:
        return QIcon(cls.pixmap(name, size, color, accent))


def icon_path(name: str) -> Path:
    return ICON_DIR / f"{name}.svg"
