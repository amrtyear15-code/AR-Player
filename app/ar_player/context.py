"""Application context: the small object every window shares.

It owns the database hub, the playback controller, the event bus, the
background indexer, the translator and the optional MPRIS service. Theme and
language changes go through here so every widget sees the same tokens.
"""
from __future__ import annotations

import logging

from PyQt6.QtGui import QFont
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import QObject, pyqtSignal

from .constants import DEFAULT_ACCENT, ffmpeg_available, libmpv_available
from .core.events import EventBus
from .core.player import PlayerController
from .db.repositories import RepositoryHub
from .db.schema import Database
from .i18n import Translator, set_language as set_global_language
from .services.library_indexer import LibraryIndexer
from .services.mpris import MprisService
from .ui.theme import ThemeTokens, set_active_theme

log = logging.getLogger(__name__)


class AppContext(QObject):
    """Wires services together and applies the visual theme globally."""

    themeChanged = pyqtSignal()
    languageChanged = pyqtSignal(str)

    def __init__(self, hub: RepositoryHub, controller: PlayerController,
                 events: EventBus, indexer: LibraryIndexer,
                 translator: Translator, mpris: MprisService | None = None,
                 parent: QObject | None = None) -> None:
        super().__init__(parent)
        self.hub = hub
        self.controller = controller
        self.events = events
        self.indexer = indexer
        self.translator = translator
        self.mpris = mpris
        self.tokens: ThemeTokens = ThemeTokens()
        self.apply_theme()

    # -- construction ----------------------------------------------------
    @classmethod
    def create(cls, db_path=None, with_mpris: bool = True,
               parent: QObject | None = None) -> "AppContext":
        db = Database(db_path)
        hub = RepositoryHub(db)
        hub.seed()
        events = EventBus()
        controller = PlayerController()
        controller.error.connect(events.fail)
        indexer = LibraryIndexer(hub)
        indexer.progress.connect(lambda text: events.status.emit(text, ""))
        language = hub.settings.get("language", "en") or "en"
        translator = Translator(language)
        set_global_language(language)
        mpris = MprisService(controller) if with_mpris else None
        return cls(hub, controller, events, indexer, translator, mpris, parent)

    # -- theme -----------------------------------------------------------
    def apply_theme(self) -> ThemeTokens:
        settings = self.hub.settings
        custom = (settings.get("custom_accent", "") or "").strip() or None
        accent_name = settings.get("accent", DEFAULT_ACCENT) or DEFAULT_ACCENT
        tokens = ThemeTokens.make(
            theme=settings.get("theme", "Dark") or "Dark",
            accent_name=accent_name,
            custom_accent=custom,
            language=self.translator.language,
            font_px=settings.get_int("font_px", 13) or 13,
        )
        self.tokens = tokens
        set_active_theme(tokens)
        app = QApplication.instance()
        if app is not None:
            app.setPalette(tokens.palette())
            app.setStyleSheet(tokens.qss())
            font = QFont()
            font.setPixelSize(max(10, settings.get_int("font_px", 13) or 13))
            app.setFont(font)
        self.themeChanged.emit()
        return tokens

    # -- language --------------------------------------------------------
    def set_language(self, code: str) -> None:
        code = code if code in ("en", "ar") else "en"
        self.hub.settings.set("language", code)
        self.translator.set_language(code)
        set_global_language(code)
        self.apply_theme()
        self.languageChanged.emit(code)

    # -- runtime facts ---------------------------------------------------
    def dependencies(self) -> dict[str, bool]:
        return {"libmpv": libmpv_available(), "ffmpeg": ffmpeg_available()}

    def start_services(self, scan_library: bool = True) -> None:
        if self.mpris is not None:
            try:
                self.mpris.start()
            except Exception as exc:  # pragma: no cover - depends on session bus
                log.info("MPRIS unavailable: %s", exc)
        if scan_library and self.hub.library.roots():
            self.indexer.scan()

    def shutdown(self) -> None:
        try:
            self.controller.shutdown()
        except Exception:
            pass
        if self.mpris is not None:
            try:
                self.mpris.stop()
            except Exception:
                pass
        try:
            self.hub.db.close()
        except Exception:
            pass


__all__ = ["AppContext"]
