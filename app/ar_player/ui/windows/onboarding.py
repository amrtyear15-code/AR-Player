"""First-run three-step onboarding wizard."""
from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QRectF, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QLinearGradient, QPainter, QPainterPath
from PyQt6.QtWidgets import (QButtonGroup, QDialog, QFileDialog, QGridLayout,
                             QHBoxLayout, QLabel, QLineEdit, QPushButton,
                             QStackedWidget, QVBoxLayout, QWidget)

from ...constants import ACCENTS, DEFAULT_ACCENT
from ...core.hotkeys import DEFAULT_HOTKEYS
from ...db.repositories import RepositoryHub
from ..theme import theme
from ..theme.icons import IconFactory, paint_emblem
from ..widgets.common import Divider
from .dialogs import DragBar


class AccentPreview(QWidget):
    """Miniature bottom bar that recolours as accents are chosen."""

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.accent = ACCENTS[DEFAULT_ACCENT]
        self.dark = True
        self.setFixedHeight(76)

    def set_accent(self, color: str) -> None:
        self.accent = color
        self.update()

    def set_dark(self, dark: bool) -> None:
        self.dark = dark
        self.update()

    def paintEvent(self, event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        rect = QRectF(self.rect())
        base = "#161616" if self.dark else "#F1F1F1"
        card = "#242424" if self.dark else "#FFFFFF"
        border = "#333333" if self.dark else "#DDDDDD"
        text = "#EDEDED" if self.dark else "#1A1A1A"
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(base))
        p.drawRoundedRect(rect, 6, 6)
        # seek track + accent fill
        track = QRectF(16, 17, rect.width() - 32, 5)
        p.setBrush(QColor("#2C2C2C" if self.dark else "#D8D8D8"))
        p.drawRoundedRect(track, 2.5, 2.5)
        gradient = QLinearGradient(track.topLeft(), track.bottomRight())
        gradient.setColorAt(0, QColor(self.accent))
        gradient.setColorAt(1, QColor(self.accent).lighter(118))
        p.setBrush(gradient)
        p.drawRoundedRect(QRectF(track.x(), track.y(), track.width() * 0.42, track.height()), 2.5, 2.5)
        p.setBrush(QColor(self.accent))
        p.drawRoundedRect(QRectF(track.x() + track.width() * 0.42 - 2, track.y() - 5, 4, 15), 2, 2)
        # transport + cone volume
        cx = 34
        for index, icon in enumerate(("prev", "play", "next")):
            if icon == "play":
                p.setBrush(QColor(self.accent))
                p.drawRoundedRect(QRectF(cx - 11, 39, 22, 22), 4, 4)
                p.setBrush(QColor("#FFFFFF"))
                path = QPainterPath()
                path.moveTo(cx - 3, 44)
                path.lineTo(cx + 5, 50)
                path.lineTo(cx - 3, 56)
                path.closeSubpath()
                p.drawPath(path)
            else:
                p.setPen(QColor(text))
                font = p.font()
                font.setPixelSize(8)
                p.setFont(font)
                p.drawText(QRectF(cx - 20, 42, 12, 16), Qt.AlignmentFlag.AlignCenter,
                           "◀" if index == 0 else "▶")
            cx += 42
        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(QColor(card))
        p.drawRoundedRect(QRectF(rect.width() - 170, 43, 66, 14), 3, 3)
        p.setPen(QColor(text))
        font = p.font()
        font.setPixelSize(8)
        p.setFont(font)
        p.drawText(QRectF(rect.width() - 168, 43, 64, 14), Qt.AlignmentFlag.AlignCenter, "1.0×")
        for index in range(9):
            h = 4 + index
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QColor(self.accent) if index < 6 else QColor(border))
            p.drawRoundedRect(QRectF(rect.width() - 92 + index * 6, 56 - h, 3, h), 1.5, 1.5)
        p.setPen(QColor(border))
        p.drawLine(int(rect.width() - 118), 38, int(rect.width() - 118), 62)
        p.end()


class Onboarding(QDialog):
    """Welcome → theme & accent → shortcuts cheat-sheet."""

    finishedOnboarding = pyqtSignal()

    def __init__(self, hub: RepositoryHub, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.setWindowTitle("Welcome — AR Player")
        self.setWindowFlags(Qt.WindowType.Dialog | Qt.WindowType.FramelessWindowHint)
        self.setModal(True)
        self.resize(760, 560)
        self.setMinimumSize(700, 520)
        self._step = 0
        self._build()
        self._show_step(0)

    # -- construction ----------------------------------------------------
    def _build(self) -> None:
        t = theme()
        self.setObjectName("OnboardingRoot")
        self.setStyleSheet(
            f"QDialog#OnboardingRoot {{ background:{t.canvas}; border:1px solid {t.border}; }}")
        outer = QVBoxLayout(self)
        outer.setContentsMargins(1, 1, 1, 1)
        outer.setSpacing(0)
        header = DragBar()
        head = QHBoxLayout(header)
        head.setContentsMargins(18, 0, 10, 0)
        head.setSpacing(10)
        badge = QLabel()
        badge.setPixmap(IconFactory.pixmap("sparkle", 18, t.accent, t.accent))
        head.addWidget(badge)
        word = QLabel("AR PLAYER  ·  SETUP")
        word.setObjectName("SectionHeader")
        head.addWidget(word)
        head.addStretch(1)
        self.step_label = QLabel("Step 1 of 3")
        self.step_label.setObjectName("Tiny")
        head.addWidget(self.step_label)
        skip = QPushButton("Skip")
        skip.setProperty("variant", "ghost")
        skip.clicked.connect(self._skip)
        head.addWidget(skip)
        outer.addWidget(header)
        outer.addWidget(Divider())

        self.stack = QStackedWidget()
        self.stack.addWidget(self._welcome_page())
        self.stack.addWidget(self._theme_page())
        self.stack.addWidget(self._shortcuts_page())
        outer.addWidget(self.stack, 1)
        outer.addWidget(Divider())

        footer = QWidget()
        foot = QHBoxLayout(footer)
        foot.setContentsMargins(18, 12, 18, 14)
        self.dots = QLabel("● ○ ○")
        self.dots.setStyleSheet(f"color:{t.accent}; letter-spacing:3px;")
        foot.addWidget(self.dots)
        foot.addStretch(1)
        self.back = QPushButton("Back")
        self.back.setProperty("variant", "outline")
        self.back.clicked.connect(lambda: self._show_step(self._step - 1))
        foot.addWidget(self.back)
        self.next = QPushButton("Continue")
        self.next.setProperty("variant", "primary")
        self.next.clicked.connect(self._advance)
        foot.addWidget(self.next)
        outer.addWidget(footer)

    def _welcome_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(52, 30, 52, 18)
        layout.setSpacing(12)

        emblem = QLabel()
        emblem.setFixedSize(92, 92)
        emblem.setPixmap(self._emblem(88))
        emblem.setAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(emblem)
        title = QLabel("Your library. Exactly where you left it.")
        title.setObjectName("H1")
        layout.addWidget(title)
        subtitle = QLabel(
            "AR Player is a PotPlayer-class desktop player for Linux: libmpv playback, "
            "chapter-aware seeking, multi-tab playlists and a Studio sidebar for subtitles, "
            "audio and video. Start by pointing us at your media folders.")
        subtitle.setWordWrap(True)
        subtitle.setObjectName("Muted")
        layout.addWidget(subtitle)
        layout.addSpacing(8)

        label = QLabel("MEDIA FOLDER")
        label.setObjectName("SectionHeader")
        layout.addWidget(label)
        row = QHBoxLayout()
        row.setSpacing(8)
        self.folder = QLineEdit(str(Path.home() / "Videos"))
        self.folder.setPlaceholderText("~/Videos")
        row.addWidget(self.folder, 1)
        browse = QPushButton("  Browse")
        browse.setProperty("variant", "outline")
        browse.setIcon(IconFactory.icon("folder", 13, theme().text, theme().accent))
        browse.clicked.connect(self._browse)
        row.addWidget(browse)
        layout.addLayout(row)
        note = QLabel("You can add as many folders as you like later in Settings › Library. "
                      "Indexing runs in the background with ffprobe and mutagen.")
        note.setObjectName("Tiny")
        note.setWordWrap(True)
        layout.addWidget(note)
        layout.addStretch(1)
        return page

    def _theme_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(52, 26, 52, 18)
        layout.setSpacing(10)
        title = QLabel("Make it yours")
        title.setObjectName("H1")
        layout.addWidget(title)
        subtitle = QLabel("Five base themes, nine curated accents and a custom picker in "
                          "Settings. Pick a starting point — the bar below previews it live.")
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        theme_row = QHBoxLayout()
        theme_row.setSpacing(8)
        self.theme_group = QButtonGroup(self)
        for name in ("Dark", "Light", "System"):
            button = QPushButton(name)
            button.setCheckable(True)
            button.setProperty("variant", "pill")
            button.setCursor(Qt.CursorShape.PointingHandCursor)
            button.setMinimumWidth(104)
            button.clicked.connect(lambda checked=False, n=name: self._choose_theme(n))
            self.theme_group.addButton(button)
            theme_row.addWidget(button)
            if name == "Dark":
                self.dark_button = button
        theme_row.addStretch(1)
        layout.addLayout(theme_row)

        accent_label = QLabel("ACCENT COLOUR")
        accent_label.setObjectName("SectionHeader")
        layout.addWidget(accent_label)
        swatch_row = QHBoxLayout()
        swatch_row.setSpacing(8)
        self.accent_group = QButtonGroup(self)
        self.accent_group.setExclusive(True)
        self.accent_buttons: dict[str, QPushButton] = {}
        for name, color in ACCENTS.items():
            swatch = QPushButton()
            swatch.setObjectName("Swatch")
            swatch.setCheckable(True)
            swatch.setFixedSize(30, 30)
            swatch.setCursor(Qt.CursorShape.PointingHandCursor)
            swatch.setToolTip(name)
            swatch.setStyleSheet(
                f"QPushButton#Swatch {{ background:{color}; border:2px solid transparent;"
                "border-radius:4px; }"
                f"QPushButton#Swatch:hover {{ border-color:{theme().text}; }}"
                f"QPushButton#Swatch:checked {{ border:2px solid {theme().text}; }}")
            swatch.clicked.connect(lambda checked=False, n=name, c=color: self._choose_accent(n, c))
            self.accent_group.addButton(swatch)
            self.accent_buttons[name] = swatch
            swatch_row.addWidget(swatch)
            if name == DEFAULT_ACCENT:
                swatch.setChecked(True)
        swatch_row.addStretch(1)
        layout.addLayout(swatch_row)

        self.preview = AccentPreview()
        layout.addWidget(self.preview)
        caption = QLabel("Live preview · seek bar, transport and tapered volume cone")
        caption.setObjectName("Tiny")
        layout.addWidget(caption)
        self.accent_name = QLabel(DEFAULT_ACCENT)
        self.accent_name.setObjectName("Accent")
        layout.addWidget(self.accent_name)
        layout.addStretch(1)
        self._theme = "Dark"
        return page

    def _shortcuts_page(self) -> QWidget:
        page = QWidget()
        layout = QVBoxLayout(page)
        layout.setContentsMargins(42, 24, 42, 14)
        layout.setSpacing(8)
        title = QLabel("Shortcuts worth knowing")
        title.setObjectName("H1")
        layout.addWidget(title)
        subtitle = QLabel("Every shortcut shows a short OSD confirmation. All of them are "
                          "remappable in Settings › Controls › Keyboard Shortcuts.")
        subtitle.setObjectName("Muted")
        subtitle.setWordWrap(True)
        layout.addWidget(subtitle)

        chosen = [
            ("Space", "Play / Pause"), ("Enter", "Fullscreen"), ("Esc", "Leave fullscreen"),
            ("← / →", "Seek 5 seconds"), ("Shift + ← / →", "Seek 30 seconds"),
            ("↑ / ↓", "Volume ±5%"), ("M", "Mute"), ("C / X", "Speed up / down"),
            ("F6", "Right sidebar"), ("F7", "Subtitle menu"), ("J", "Subtitles"),
            ("P", "Add bookmark"), ("[ / ]", "A-B repeat"), ("Ctrl+E", "Screenshot"),
            ("Alt+C", "Clip recorder"), ("Tab", "Performance OSD"), ("F12", "Library drawer"),
            ("Ctrl+\\", "Hide interface"),
        ]
        grid = QGridLayout()
        grid.setHorizontalSpacing(22)
        grid.setVerticalSpacing(6)
        for index, (key, action) in enumerate(chosen):
            row, column = divmod(index, 3)
            key_label = QLabel(key)
            key_label.setStyleSheet(
                f"background:{theme().elevated}; color:{theme().text};"
                f"border:1px solid {theme().border}; border-radius:3px;"
                "padding:2px 7px; font-weight:700; font-size:10px;")
            key_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
            grid.addWidget(key_label, row, column * 2, Qt.AlignmentFlag.AlignRight)
            action_label = QLabel(action)
            action_label.setObjectName("Meta")
            grid.addWidget(action_label, row, column * 2 + 1)
        layout.addLayout(grid)
        total = QLabel(f"{len(DEFAULT_HOTKEYS)} default bindings, all handmade for AR Player.")
        total.setObjectName("Tiny")
        layout.addWidget(total)
        layout.addStretch(1)
        return page

    # -- behaviour -------------------------------------------------------
    @staticmethod
    def _emblem(size: int):
        from PyQt6.QtGui import QPixmap
        pix = QPixmap(size * 2, size * 2)
        pix.setDevicePixelRatio(2.0)
        pix.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pix)
        paint_emblem(painter, QRectF(0, 0, size, size))
        painter.end()
        return pix

    def _browse(self) -> None:
        folder = QFileDialog.getExistingDirectory(
            self, "Choose a media folder", self.folder.text() or str(Path.home()))
        if folder:
            self.folder.setText(folder)

    def _choose_theme(self, name: str) -> None:
        self._theme = name
        self.preview.set_dark(name != "Light")

    def _choose_accent(self, name: str, color: str) -> None:
        self._accent_name = name
        self.preview.set_accent(color)
        self.accent_name.setText(name)

    def _show_step(self, step: int) -> None:
        step = max(0, min(2, step))
        self._step = step
        self.stack.setCurrentIndex(step)
        self.step_label.setText(f"Step {step + 1} of 3")
        self.dots.setText(" ".join("●" if index <= step else "○" for index in range(3)))
        self.back.setVisible(step > 0)
        self.next.setText("Start listening" if step == 2 else "Continue")
        if step == 1 and not hasattr(self, "_accent_name"):
            self._accent_name = DEFAULT_ACCENT
            self.preview.set_accent(ACCENTS[DEFAULT_ACCENT])
            self.preview.set_dark(self._theme != "Light")

    def _advance(self) -> None:
        if self._step < 2:
            self._show_step(self._step + 1)
            return
        self._finish()

    def _finish(self) -> None:
        folder = self.folder.text().strip()
        if folder:
            try:
                self.hub.library.add_root(str(Path(folder).expanduser()))
            except Exception:
                pass
        accent = getattr(self, "_accent_name", DEFAULT_ACCENT)
        try:
            self.hub.settings.set_many({
                "theme": getattr(self, "_theme", "Dark"),
                "accent": accent,
                "onboarded": 1,
            })
        except Exception:
            pass
        self.finishedOnboarding.emit()
        self.accept()

    def _skip(self) -> None:
        try:
            self.hub.settings.set("onboarded", 1)
        except Exception:
            pass
        self.finishedOnboarding.emit()
        self.reject()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        parent = self.parentWidget()
        if parent is not None:
            centre = parent.window().frameGeometry().center()
            self.move(centre.x() - self.width() // 2, centre.y() - self.height() // 2)
