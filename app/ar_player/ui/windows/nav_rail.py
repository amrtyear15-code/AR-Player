"""Sleek icon-only left navigation rail."""
from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import QButtonGroup, QFrame, QToolButton, QVBoxLayout, QWidget

from ...i18n import translate_widget_tree, translator
from ..theme import theme
from ..theme.icons import IconFactory


class NavButton(QToolButton):
    def __init__(self, key: str, icon: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.key, self.icon_name, self.label_text = key, icon, label
        self.setToolTip(label)
        self.setText(f"  {label}")
        self.setCheckable(True)
        self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
        self.setFixedSize(38, 38)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setIconSize(QSize(19, 19))
        self.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        self.refresh()

    def set_expanded(self, expanded: bool) -> None:
        if expanded:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonTextBesideIcon)
            self.setFixedSize(160, 38)
        else:
            self.setToolButtonStyle(Qt.ToolButtonStyle.ToolButtonIconOnly)
            self.setFixedSize(38, 38)
        self.refresh()

    def refresh(self) -> None:
        t = theme()
        on = self.isChecked()
        if self.toolButtonStyle() == Qt.ToolButtonStyle.ToolButtonTextBesideIcon:
            pad = ("padding-right:10px; text-align:right;" if translator().is_rtl
                   else "padding-left:10px; text-align:left;")
        else:
            pad = ""
        self.setStyleSheet(
            f"QToolButton {{ background:{t.elevated if on else 'transparent'}; "
            f"color:{t.accent if on else t.text}; border:none; border-radius:6px; "
            f"font-size:12px; font-weight:{'600' if on else '500'}; {pad} }}"
            f"QToolButton:hover {{ background:{t.elevated}; }}"
        )
        self.setIcon(IconFactory.icon(self.icon_name, 19, t.accent if on else t.muted, t.accent))

    def nextCheckState(self) -> None:
        self.setChecked(True)
        super().nextCheckState()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self.isChecked():
            p = QPainter(self)
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(theme().accent))
            p.drawRoundedRect(0, 8, 3, self.height() - 16, 1.5, 1.5)
            p.end()


class NavRail(QWidget):
    navigate = pyqtSignal(str)
    newPlaylist = pyqtSignal()
    profileClicked = pyqtSignal()
    ITEMS = [("home", "home", "Home"), ("videos", "videos", "Videos"), ("music", "music", "Music"),
             ("network", "network", "Network"), ("playlists", "playlists", "Playlists"), ("recent", "recent", "Recent")]

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("NavRail")
        self._expanded = False
        self.setFixedWidth(54)
        self._buttons: dict[str, NavButton] = {}
        lay = QVBoxLayout(self)
        lay.setContentsMargins(6, 56, 6, 134)
        lay.setSpacing(6)
        self.collapse_btn = QToolButton()
        self.collapse_btn.setFixedSize(38, 32)
        self.collapse_btn.setToolTip("Expand / Collapse Navigation")
        self.collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self.collapse_btn.clicked.connect(self.toggle_expanded)
        lay.addWidget(self.collapse_btn, alignment=Qt.AlignmentFlag.AlignHCenter)
        grp = QButtonGroup(self)
        grp.setExclusive(True)
        for k, ic, lb in self.ITEMS:
            b = NavButton(k, ic, lb)
            b.clicked.connect(lambda checked=False, key=k: self.navigate.emit(key))
            grp.addButton(b)
            lay.addWidget(b, alignment=Qt.AlignmentFlag.AlignHCenter)
            self._buttons[k] = b
        self.add_button = QToolButton()
        self.add_button.setFixedSize(38, 38)
        self.add_button.setToolTip("Create playlist")
        self.add_button.setCursor(Qt.CursorShape.PointingHandCursor)
        self.add_button.clicked.connect(self.newPlaylist)
        lay.addWidget(self.add_button, alignment=Qt.AlignmentFlag.AlignHCenter)
        line = QFrame()
        line.setFixedHeight(1)
        line.setStyleSheet(f"background:{theme().border}; margin:4px 6px;")
        lay.addWidget(line)
        self.pinned = NavButton("pinned_show", "folder", "Pinned folder")
        self.pinned.clicked.connect(lambda: self.navigate.emit("pinned_show"))
        lay.addWidget(self.pinned, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.pinned2 = NavButton("pinned_playlist", "list_music", "Pinned playlist")
        self.pinned2.clicked.connect(lambda: self.navigate.emit("pinned_playlist"))
        lay.addWidget(self.pinned2, alignment=Qt.AlignmentFlag.AlignHCenter)
        lay.addStretch(1)
        self.settings = QToolButton()
        self.settings.setFixedSize(38, 36)
        self.settings.setToolTip("Settings")
        self.settings.setCursor(Qt.CursorShape.PointingHandCursor)
        self.settings.clicked.connect(lambda: self.navigate.emit("settings"))
        lay.addWidget(self.settings, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.profile = QToolButton()
        self.profile.setText("M")
        self.profile.setFixedSize(28, 28)
        self.profile.setCursor(Qt.CursorShape.PointingHandCursor)
        self.profile.clicked.connect(self.profileClicked)
        lay.addWidget(self.profile, alignment=Qt.AlignmentFlag.AlignHCenter)
        self.refresh()
        translate_widget_tree(self)

    def toggle_expanded(self) -> None:
        self._expanded = not self._expanded
        self.setFixedWidth(176 if self._expanded else 54)
        for b in (*self._buttons.values(), self.pinned, self.pinned2):
            b.set_expanded(self._expanded)
        self.refresh()

    def set_active(self, key: str) -> None:
        if key in self._buttons:
            self._buttons[key].setChecked(True)
            for b in self._buttons.values():
                b.refresh()

    def set_profile_name(self, name: str) -> None:
        c = (name or translator().t("Movies", "Movies")).strip()
        self.profile.setText(c[:1].upper() or "M")
        self.profile.setToolTip(
            translator().t("Workspace profile · {profile}",
                           f"Workspace profile · {c}").format(profile=c))
        translate_widget_tree(self)

    def refresh(self) -> None:
        t = theme()
        rtl = translator().is_rtl
        self.collapse_btn.setIcon(IconFactory.icon(
            ("chevron_right" if self._expanded else "chevron_left") if rtl else
            ("chevron_left" if self._expanded else "chevron_right"),
            16, t.muted, t.accent))
        for b in self._buttons.values():
            b.refresh()
        self.pinned.refresh()
        self.pinned2.refresh()
        self.add_button.setIcon(IconFactory.icon("plus", 18, t.muted, t.accent))
        self.settings.setIcon(IconFactory.icon("settings", 19, t.muted, t.accent))
        self.profile.setStyleSheet(f"background:{t.accent}; color:{t.on_accent}; border-radius:4px; font-weight:700; font-size:12px;")
