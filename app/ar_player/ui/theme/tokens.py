"""ThemeTokens: one dataclass that produces the whole visual language."""
from __future__ import annotations

from dataclasses import dataclass, field

from PyQt6.QtGui import QColor, QPalette
from PyQt6.QtWidgets import QApplication

from ...constants import ACCENTS, DEFAULT_ACCENT


def _mix(color: str, other: str, amount: float) -> str:
    a, b = QColor(color), QColor(other)
    r = round(a.red() + (b.red() - a.red()) * amount)
    g = round(a.green() + (b.green() - a.green()) * amount)
    bl = round(a.blue() + (b.blue() - a.blue()) * amount)
    return QColor(r, g, bl).name()


def _soft(color: str, alpha: int) -> str:
    c = QColor(color)
    return f"rgba({c.red()},{c.green()},{c.blue()},{alpha})"


@dataclass
class ThemeTokens:
    name: str = "Dark"
    accent_name: str = DEFAULT_ACCENT
    accent: str = ACCENTS[DEFAULT_ACCENT]
    canvas: str = "#0C0C0C"
    sidebar: str = "#181818"
    card: str = "#181818"
    elevated: str = "#262626"
    border: str = "#282828"
    text: str = "#F2F2F2"
    muted: str = "#9A9A9A"
    track: str = "#2E2E2E"
    is_dark: bool = True
    radius: int = 5
    family: str = '"Inter", "Noto Sans", "DejaVu Sans", "Segoe UI", sans-serif'
    arabic_family: str = '"Noto Sans Arabic", "Inter", "Noto Sans", sans-serif'
    language: str = "en"
    font_px: int = 13
    extra: dict = field(default_factory=dict)

    # -- derived ---------------------------------------------------------
    @property
    def accent_hover(self) -> str:
        return _mix(self.accent, "#FFFFFF" if self.is_dark else "#000000", 0.14)

    @property
    def accent_pressed(self) -> str:
        return _mix(self.accent, "#000000", 0.16)

    @property
    def accent_soft(self) -> str:
        return _soft(self.accent, 38)

    @property
    def accent_ghost(self) -> str:
        return _soft(self.accent, 22)

    @property
    def on_accent(self) -> str:
        c = QColor(self.accent)
        lum = 0.2126 * c.redF() + 0.7152 * c.greenF() + 0.0722 * c.blueF()
        return "#141414" if lum > 0.55 else "#FFFFFF"

    @property
    def hover(self) -> str:
        return "#1F1F1F" if self.is_dark else "#EAEAEA"

    @property
    def active_bg(self) -> str:
        return "#262626" if self.is_dark else "#EFEFEF"

    @property
    def success(self) -> str:
        return "#4CAF50"

    @property
    def warning(self) -> str:
        return "#FF8C00"

    @property
    def danger(self) -> str:
        return "#E84D38"

    @property
    def family_ui(self) -> str:
        return self.arabic_family if self.language == "ar" else self.family

    def color(self, key: str) -> str:
        return str(getattr(self, key, self.text))

    # -- factories -------------------------------------------------------
    @classmethod
    def make(cls, theme: str = "Dark", accent_name: str = DEFAULT_ACCENT,
             custom_accent: str | None = None, language: str = "en",
             font_px: int = 13) -> "ThemeTokens":
        theme = theme or "Dark"
        if theme == "System":
            theme = "Dark" if system_is_dark() else "Light"
        accent = custom_accent or ACCENTS.get(accent_name, ACCENTS[DEFAULT_ACCENT])
        base = dict(name=theme, accent_name=accent_name, accent=accent,
                    language=language, radius=5)
        if theme == "Light":
            base.update(canvas="#F5F5F5", sidebar="#FFFFFF", card="#FFFFFF",
                        elevated="#F0F0F0", border="#E3E3E3", text="#191919",
                        muted="#6E6E6E", track="#DDDDDD", is_dark=False)
        elif theme == "PotPlayer Gold":
            base.update(canvas="#17140F", sidebar="#1A160F", card="#241F16",
                        elevated="#2F281C", border="#3C3223", text="#F4ECDC",
                        muted="#A4937A", track="#3A3122", is_dark=True)
        elif theme == "PotPlayer Blue":
            base.update(canvas="#0D121C", sidebar="#101725", card="#161F31",
                        elevated="#1E2A40", border="#293753", text="#E9EFF9",
                        muted="#8A98B0", track="#27354D", is_dark=True)
        else:
            base.update(canvas="#0C0C0C", sidebar="#181818", card="#181818",
                        elevated="#262626", border="#282828", text="#F2F2F2",
                        muted="#9A9A9A", track="#2E2E2E", is_dark=True)
        base["font_px"] = font_px
        return cls(**base)

    def palette(self) -> QPalette:
        pal = QPalette()
        from PyQt6.QtGui import QColor as C
        pal.setColor(QPalette.ColorRole.Window, C(self.canvas))
        pal.setColor(QPalette.ColorRole.WindowText, C(self.text))
        pal.setColor(QPalette.ColorRole.Base, C(self.card))
        pal.setColor(QPalette.ColorRole.AlternateBase, C(self.elevated))
        pal.setColor(QPalette.ColorRole.Text, C(self.text))
        pal.setColor(QPalette.ColorRole.Button, C(self.card))
        pal.setColor(QPalette.ColorRole.ButtonText, C(self.text))
        pal.setColor(QPalette.ColorRole.Highlight, C(self.accent))
        pal.setColor(QPalette.ColorRole.HighlightedText, C(self.on_accent))
        pal.setColor(QPalette.ColorRole.ToolTipBase, C(self.elevated))
        pal.setColor(QPalette.ColorRole.ToolTipText, C(self.text))
        return pal

    # -- stylesheet ------------------------------------------------------
    def qss(self) -> str:
        t = self
        px = getattr(self, "font_px", 13)
        hairline = "rgba(255, 255, 255, 0.08)" if t.is_dark else "rgba(0, 0, 0, 0.08)"
        return f"""
* {{ outline: 0; }}
QWidget {{
    background: transparent; color: {t.text};
    font-family: {t.family_ui}; font-size: {px}px;
    selection-background-color: {t.accent}; selection-color: {t.on_accent};
}}
QWidget#Root, QMainWindow, QDialog {{ background: {t.canvas}; }}
QWidget#TopBar {{ background: {t.sidebar}; border-bottom: 1px solid {hairline}; }}
QWidget#BottomBar {{ background: {t.sidebar}; border-top: 1px solid {hairline}; }}
QWidget#NavRail {{ background: {t.sidebar}; border-right: 1px solid {hairline}; }}
QWidget#Sidebar, QWidget#Drawer {{ background: {t.sidebar}; border-left: 1px solid {hairline}; }}
QWidget#Panel {{ background: {t.card}; border: 1px solid {hairline}; border-radius: {t.radius}px; }}
QWidget#Card {{ background: {t.card}; border: 1px solid {hairline}; border-radius: {t.radius}px; }}
QWidget#Elevated {{ background: {t.elevated}; border: 1px solid {hairline}; border-radius: {t.radius}px; }}
QWidget#MiniPlayer {{ background: {t.elevated}; border: 1px solid {t.border}; border-radius: 6px; }}
QWidget#Toast {{ background: {t.elevated}; border: 1px solid {t.border}; border-radius: 6px; }}
QWidget#ResumePill {{ background: {t.elevated}; border: 1px solid {t.border}; border-radius: 6px; }}
QFrame#Divider {{ background: {t.border}; border: none; }}
QFrame#VSep {{ background: {t.border}; border: none; }}
QFrame#HSep {{ background: {t.border}; border: none; }}
QLabel {{ background: transparent; }}
QLabel#H1 {{ font-size: {px + 15}px; font-weight: 700; color: {t.text}; }}
QLabel#H2 {{ font-size: {px + 7}px; font-weight: 700; color: {t.text}; }}
QLabel#H3 {{ font-size: {px + 2}px; font-weight: 600; color: {t.text}; }}
QLabel#Muted {{ color: {t.muted}; }}
QLabel#Meta {{ color: {t.muted}; font-size: {px - 1}px; }}
QLabel#Tiny {{ color: {t.muted}; font-size: {px - 2}px; }}
QLabel#Accent {{ color: {t.accent}; font-weight: 600; }}
QLabel#SectionHeader {{ color: {t.muted}; font-size: {px - 1}px; font-weight: 700;
    letter-spacing: 1px; text-transform: uppercase; }}
QLabel#Wordmark {{ font-size: {px + 3}px; font-weight: 700; letter-spacing: 0.3px; }}
QLabel#Title {{ font-weight: 600; color: {t.text}; }}
QLabel#Timecode, QLabel#SeekTime {{ color: {t.text}; font-family: "Inter", "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: {px - 1}px; font-weight: 500; }}
QLabel#SeekTimeDim {{ color: {t.muted}; font-family: "JetBrains Mono", "DejaVu Sans Mono", monospace;
    font-size: {px - 1}px; }}
QLabel#Pill {{ background: {t.elevated}; color: {t.text}; border: 1px solid {t.border};
    border-radius: 4px; padding: 2px 8px; font-size: {px - 2}px; font-weight: 600; }}
QLabel#Badge {{ background: {t.accent}; color: {t.on_accent}; border-radius: 3px;
    padding: 1px 5px; font-size: {px - 3}px; font-weight: 700; }}
QLabel#Chip {{ background: {t.elevated}; color: {t.text}; border: 1px solid {t.border};
    border-radius: 4px; padding: 4px 9px; }}
QPushButton, QToolButton {{
    background: transparent; color: {t.text}; border: 1px solid transparent;
    border-radius: 4px; padding: 6px 10px;
}}
QPushButton:hover, QToolButton:hover {{ background: {t.hover}; }}
QPushButton:pressed, QToolButton:pressed {{ background: {t.active_bg}; }}
QPushButton:disabled, QToolButton:disabled {{ color: {t.muted}; }}
QPushButton[variant="primary"] {{
    background: {t.accent}; color: {t.on_accent}; font-weight: 700;
    border: 1px solid {t.accent}; padding: 6px 14px;
}}
QPushButton[variant="primary"]:hover {{ background: {t.accent_hover}; border-color: {t.accent_hover}; }}
QPushButton[variant="outline"] {{
    background: transparent; color: {t.text}; border: 1px solid {t.border}; padding: 6px 12px;
}}
QPushButton[variant="outline"]:hover {{ border-color: {t.accent}; color: {t.accent}; }}
QPushButton[variant="ghost"] {{ background: transparent; color: {t.muted}; border: none; }}
QPushButton[variant="ghost"]:hover {{ color: {t.text}; background: {t.hover}; }}
QPushButton[variant="danger"] {{ background: {t.danger}; color: white; border: none; }}
QPushButton[variant="pill"] {{
    background: {t.elevated}; border: 1px solid {t.border}; border-radius: 4px;
    padding: 3px 9px; font-size: {px - 2}px; font-weight: 600;
}}
QPushButton[variant="pill"]:hover {{ border-color: {t.accent}; color: {t.accent}; }}
QPushButton#IconButton {{ background: transparent; border: none; border-radius: 4px; padding: 4px; }}
QPushButton#IconButton:hover {{ background: {t.hover}; }}
QPushButton#IconButton:checked {{ background: {t.accent_ghost}; }}
QPushButton#PlayButton {{ background: {t.accent}; border: none; border-radius: 4px; }}
QPushButton#PlayButton:hover {{ background: {t.accent_hover}; }}
QPushButton#PlayButton:pressed {{ background: {t.accent_pressed}; }}
QPushButton#PlayPill {{
    background: {t.accent}; color: {t.on_accent}; border: none; border-radius: 4px;
    font-weight: 700; padding: 7px 16px;
}}
QPushButton#PlayPill:hover {{ background: {t.accent_hover}; }}
QPushButton#Swatch {{ border-radius: 4px; border: 2px solid {t.border}; padding: 0; }}
QPushButton#Swatch:hover {{ border-color: {t.text}; }}
QPushButton#Swatch:checked {{ border: 2px solid {t.text}; }}
QPushButton#NavButton {{
    background: transparent; border: none; border-radius: 5px;
    color: {t.muted}; padding: 5px;
}}
QPushButton#NavButton:hover {{ background: {t.hover}; color: {t.text}; }}
QPushButton#NavButton:checked {{ background: {t.accent_ghost}; color: {t.accent}; }}
QLineEdit, QSpinBox, QDoubleSpinBox, QComboBox {{
    background: {t.card}; border: 1px solid {t.border}; border-radius: 4px;
    padding: 6px 9px; color: {t.text}; min-height: 18px;
}}
QLineEdit:focus, QSpinBox:focus, QComboBox:focus {{ border-color: {t.accent}; }}
QLineEdit#SearchBar {{ background: {t.elevated}; border: 1px solid {t.border}; padding-left: 10px; }}
QComboBox::drop-down {{ border: none; width: 20px; }}
QComboBox QAbstractItemView {{
    background: {t.elevated}; border: 1px solid {t.border};
    selection-background-color: {t.accent_ghost}; selection-color: {t.accent};
    outline: 0; padding: 4px;
}}
QCheckBox, QRadioButton {{ color: {t.text}; spacing: 8px; }}
QCheckBox::indicator, QRadioButton::indicator {{
    width: 15px; height: 15px; border: 1px solid {t.border};
    border-radius: 3px; background: {t.card};
}}
QRadioButton::indicator {{ border-radius: 8px; }}
QCheckBox::indicator:hover, QRadioButton::indicator:hover {{ border-color: {t.accent}; }}
QCheckBox::indicator:checked {{ background: {t.accent}; border-color: {t.accent}; }}
QRadioButton::indicator:checked {{ background: {t.accent}; border: 4px solid {t.card}; outline: 1px solid {t.accent}; }}
QSlider::groove:horizontal {{ height: 4px; background: {t.track}; border-radius: 2px; }}
QSlider::sub-page:horizontal {{ background: {t.accent}; border-radius: 2px; }}
QSlider::add-page:horizontal {{ background: {t.track}; border-radius: 2px; }}
QSlider::handle:horizontal {{
    background: {t.text}; width: 10px; height: 14px; margin: -5px 0;
    border-radius: 3px;
}}
QSlider::handle:horizontal:hover {{ background: {t.accent}; }}
QSlider::groove:vertical {{ width: 4px; background: {t.track}; border-radius: 2px; }}
QSlider::sub-page:vertical {{ background: {t.track}; border-radius: 2px; }}
QSlider::add-page:vertical {{ background: {t.accent}; border-radius: 2px; }}
QSlider::handle:vertical {{ background: {t.text}; height: 8px; width: 14px; margin: 0 -5px; border-radius: 2px; }}
QScrollArea {{ border: none; background: transparent; }}
QScrollArea > QWidget > QWidget {{ background: transparent; }}
QScrollBar:vertical {{ background: transparent; width: 9px; margin: 2px; }}
QScrollBar::handle:vertical {{ background: {t.border}; min-height: 28px; border-radius: 4px; }}
QScrollBar::handle:vertical:hover {{ background: {t.muted}; }}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: transparent; }}
QScrollBar:horizontal {{ background: transparent; height: 9px; margin: 2px; }}
QScrollBar::handle:horizontal {{ background: {t.border}; min-width: 28px; border-radius: 4px; }}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0; }}
QMenu {{
    background: {t.elevated}; color: {t.text}; border: 1px solid {t.border};
    border-radius: 5px; padding: 5px;
}}
QMenu::item {{ padding: 6px 26px 6px 12px; border-radius: 4px; min-width: 200px; }}
QMenu::item:selected {{ background: {t.accent_ghost}; color: {t.accent}; }}
QMenu::item:disabled {{ color: {t.muted}; }}
QMenu::separator {{ height: 1px; background: {t.border}; margin: 5px 8px; }}
QMenu::indicator {{ width: 12px; height: 12px; margin-left: 8px; }}
QMenu::right-arrow {{ width: 10px; height: 10px; margin-right: 8px; }}
QToolTip {{
    background: {t.elevated}; color: {t.text}; border: 1px solid {t.border};
    padding: 5px 8px; border-radius: 4px;
}}
QListWidget, QTreeWidget, QTableWidget {{
    background: transparent; border: none; color: {t.text};
    outline: 0; alternate-background-color: {t.card};
}}
QListWidget::item {{ padding: 6px; border-radius: 4px; }}
QListWidget::item:selected {{ background: {t.accent_ghost}; color: {t.accent}; }}
QListWidget::item:hover {{ background: {t.hover}; }}
QHeaderView::section {{
    background: {t.elevated}; color: {t.muted}; border: none;
    border-bottom: 1px solid {t.border}; padding: 6px;
}}
QTabWidget::pane {{ border: 1px solid {t.border}; border-radius: 5px; top: -1px; }}
QTabBar::tab {{
    background: transparent; color: {t.muted}; padding: 7px 12px;
    border: none; border-bottom: 2px solid transparent; margin-right: 4px;
}}
QTabBar::tab:selected {{ color: {t.accent}; border-bottom: 2px solid {t.accent}; }}
QTabBar::tab:hover {{ color: {t.text}; }}
QProgressBar {{ background: {t.track}; border: none; border-radius: 2px; height: 4px; text-align: center; }}
QProgressBar::chunk {{ background: {t.accent}; border-radius: 2px; }}
QGroupBox {{ border: 1px solid {t.border}; border-radius: 5px; margin-top: 14px; padding-top: 8px; }}
QGroupBox::title {{ subcontrol-origin: margin; left: 10px; padding: 0 4px; color: {t.muted}; }}
QSplitter::handle {{ background: {t.border}; width: 1px; }}
QDialog {{ background: {t.canvas}; }}
QMenuBar {{ background: {t.sidebar}; color: {t.text}; }}
QStatusBar {{ background: {t.sidebar}; color: {t.muted}; }}
"""


def system_is_dark() -> bool:
    app = QApplication.instance()
    if app is not None:
        try:
            pal = app.palette()
            return pal.color(QPalette.ColorRole.Window).lightness() < 128
        except Exception:
            pass
    return True
