"""Small shared widgets: icon buttons, pills, labels, separators."""
from __future__ import annotations

from PyQt6.QtCore import QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QPainter
from PyQt6.QtWidgets import (QFrame, QHBoxLayout, QLabel, QPushButton, QSizePolicy,
                             QApplication, QMenu, QWidget)

from ...i18n import translator
from ..theme import theme
from ..theme.icons import IconFactory


def exec_menu_at(menu: QMenu, point: QPoint) -> QAction | None:
    menu.ensurePolished()
    menu.adjustSize()
    menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator().is_rtl
                            else Qt.LayoutDirection.LeftToRight)
    screen = QApplication.screenAt(point) or QApplication.primaryScreen()
    if screen is not None:
        bounds = screen.availableGeometry()
        size = menu.sizeHint()
        point = QPoint(
            max(bounds.left(), min(point.x(), bounds.right() - size.width() + 1)),
            max(bounds.top(), min(point.y(), bounds.bottom() - size.height() + 1)),
        )
    return menu.exec(point)


def exec_anchored_menu(menu: QMenu, anchor: QWidget,
                       offset: QPoint | None = None) -> QAction | None:
    local = offset if offset is not None else QPoint(0, anchor.height() + 4)
    point = anchor.mapToGlobal(local)
    menu.setLayoutDirection(Qt.LayoutDirection.RightToLeft if translator().is_rtl
                            else Qt.LayoutDirection.LeftToRight)
    menu.ensurePolished()
    menu.adjustSize()
    if translator().is_rtl:
        point.setX(anchor.mapToGlobal(QPoint(anchor.width(), 0)).x()
                   - menu.sizeHint().width())
    return exec_menu_at(menu, point)


def clock(seconds: float, force_hours: bool = False) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h or force_hours:
        return f"{h:02d}:{m:02d}:{s:02d}"
    return f"{m:02d}:{s:02d}"


def short_clock(seconds: float) -> str:
    seconds = max(0, int(seconds or 0))
    h, rem = divmod(seconds, 3600)
    m, s = divmod(rem, 60)
    if h:
        return f"{h}h {m}m"
    if m:
        return f"{m}m"
    return f"{s}s"


class IconButton(QPushButton):
    """Flat SVG button with hover state and an optional accent dot badge."""

    def __init__(self, name: str, size: int = 18, tooltip: str = "",
                 checkable: bool = False, parent: QWidget | None = None,
                 accent: bool = False) -> None:
        super().__init__(parent)
        self.icon_name = name
        self.icon_size = size
        self._accent = accent
        self.setObjectName("IconButton")
        self.setCheckable(checkable)
        self.setToolTip(tooltip)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFixedSize(size + 14, size + 14)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh(theme())

    def set_icon_name(self, name: str) -> None:
        self.icon_name = name
        self.refresh(theme())

    def refresh(self, tokens) -> None:
        active = self.isChecked()
        color = tokens.accent if (active or self._accent) else tokens.text
        if not active and not self._accent:
            color = "#C9C9C9" if tokens.is_dark else "#333333"
        self.setIcon(IconFactory.icon(self.icon_name, self.icon_size, color, tokens.accent))
        self.setIconSize(QSize(self.icon_size, self.icon_size))
        if active:
            self.setStyleSheet(f"QPushButton#IconButton {{ background: {tokens.accent_ghost}; }}")

    def setActive(self, active: bool) -> None:
        self.setChecked(active)
        self.refresh(theme())

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.isChecked():
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(QColor(theme().accent))
            d = 4
            painter.drawEllipse(self.width() - d - 3, 3, d, d)
            painter.end()


class SwitchToggle(QPushButton):
    """Compact ON/OFF pill toggle illuminated with the active accent color."""

    def __init__(self, label: str = "", checked: bool = False,
                 parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._label = label
        self.setCheckable(True)
        self.setChecked(bool(checked))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.setFixedSize(46, 22)
        self.toggled.connect(lambda _v: self.update())

    def paintEvent(self, event) -> None:
        t = theme()
        on = self.isChecked()
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        w, h = self.width(), self.height()
        p.setPen(QColor(t.accent if on else t.border))
        p.setBrush(QColor(t.accent if on else t.elevated))
        p.drawRoundedRect(0.5, 0.5, w - 1, h - 1, h / 2, h / 2)
        font = p.font()
        font.setPixelSize(9)
        font.setWeight(QFont.Weight.Bold)
        p.setFont(font)
        p.setPen(QColor(t.on_accent if on else t.muted))
        text_rect = (4, 0, w - 22, h) if on else (18, 0, w - 22, h)
        p.drawText(*text_rect, Qt.AlignmentFlag.AlignCenter, "ON" if on else "OFF")
        knob_x = w - 18 if on else 4
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(t.on_accent if on else t.text))
        p.drawEllipse(knob_x, 4, 14, 14)
        p.end()


class PillButton(QPushButton):
    def __init__(self, text: str, icon: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setProperty("variant", "pill")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        if icon:
            self.setIcon(IconFactory.icon(icon, 12, theme().muted, theme().accent))
            self.setIconSize(QSize(12, 12))


class TagLabel(QLabel):
    def __init__(self, text: str, accent: bool = False, parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self.setObjectName("Pill")
        if accent:
            self.setStyleSheet(
                f"background:{theme().accent_ghost}; color:{theme().accent};"
                f"border:1px solid {theme().accent}; border-radius:4px;"
                "padding:2px 8px; font-size:11px; font-weight:700;")
        else:
            self.setStyleSheet(
                f"background:{theme().elevated}; color:{theme().text};"
                f"border:1px solid {theme().border}; border-radius:4px;"
                "padding:2px 8px; font-size:11px; font-weight:600;")


class SectionTitle(QWidget):
    def __init__(self, title: str, action: str = "", parent: QWidget | None = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(8)
        label = QLabel(title)
        label.setObjectName("H2")
        layout.addWidget(label)
        layout.addStretch(1)
        self.action_button = QPushButton(action)
        self.action_button.setProperty("variant", "ghost")
        self.action_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.action_button.setVisible(bool(action))
        layout.addWidget(self.action_button)


class Divider(QFrame):
    def __init__(self, horizontal: bool = True, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("HSep" if horizontal else "VSep")
        if horizontal:
            self.setFixedHeight(1)
            self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        else:
            self.setFixedWidth(1)
            self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)


def muted_label(text: str, tiny: bool = False) -> QLabel:
    label = QLabel(text)
    label.setObjectName("Tiny" if tiny else "Meta")
    return label


def bold(text: str, size: int = 0) -> QLabel:
    label = QLabel(text)
    if size:
        font = label.font()
        font.setPixelSize(size)
        font.setWeight(QFont.Weight.DemiBold)
        label.setFont(font)
    else:
        label.setObjectName("Title")
    return label


class ElidedLabel(QLabel):
    def __init__(self, text: str = "", parent: QWidget | None = None) -> None:
        super().__init__(text, parent)
        self._full = text
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def setText(self, text: str) -> None:
        self._full = text
        super().setText(text)
        self._apply()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._apply()

    def _apply(self) -> None:
        metrics = self.fontMetrics()
        super().setText(metrics.elidedText(self._full, Qt.TextElideMode.ElideRight,
                                           max(20, self.width())))
