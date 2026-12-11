"""Tiny JSON translation layer with RTL awareness.

Strings live in resources/i18n/<language>.json. Missing keys fall back to the
English catalog and then to the literal key, so the UI never shows blanks.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from PyQt6.QtCore import QObject
from PyQt6.QtWidgets import QAbstractButton, QComboBox, QGroupBox, QLabel, QTabWidget

from .constants import I18N_DIR

log = logging.getLogger(__name__)

LANGUAGES = {"en": "English", "ar": "العربية"}
RTL_LANGUAGES = {"ar", "he", "fa", "ur"}


class Translator:
    def __init__(self, language: str = "en") -> None:
        self.language = language if language in LANGUAGES else "en"
        self._en: dict[str, str] = {}
        self._ar: dict[str, str] = {}
        self._current: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        self._en = self._read("en")
        self._ar = self._read("ar")
        self._current = self._read(self.language) if self.language != "en" else dict(self._en)

    @staticmethod
    def _read(language: str) -> dict[str, str]:
        path = Path(I18N_DIR) / f"{language}.json"
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            return {str(k): str(v) for k, v in data.items()}
        except (OSError, json.JSONDecodeError) as exc:
            log.debug("translation catalog %s unavailable: %s", path, exc)
            return {}

    @property
    def is_rtl(self) -> bool:
        return self.language in RTL_LANGUAGES

    def t(self, key: str, default: str = "") -> str:
        return self._current.get(key) or self._en.get(key) or default or key

    def source_key(self, text: str) -> str:
        if text in self._en:
            return text
        return next((key for key, value in self._ar.items() if value == text), text)

    def set_language(self, language: str) -> None:
        if language == self.language:
            return
        self.language = language if language in LANGUAGES else "en"
        self._load()


_translator = Translator()


def translator() -> Translator:
    return _translator


def tr(key: str, default: str = "") -> str:
    return _translator.t(key, default)


def set_language(language: str) -> None:
    _translator.set_language(language)


def translate_widget_tree(root, current: Translator | None = None) -> None:
    """Translate static Qt widget text and actions under a newly built UI root."""
    catalog = current or _translator
    widgets = [root, *root.findChildren(QObject)]

    def translate(widget, field: str, text: str, setter) -> None:
        source_property = f"_ar_player_source_{field}"
        last_property = f"_ar_player_last_{field}"
        source = widget.property(source_property)
        if source is None or text != widget.property(last_property):
            source = catalog.source_key(text)
        translated = catalog.t(str(source), str(source))
        setter(translated)
        widget.setProperty(source_property, str(source))
        widget.setProperty(last_property, translated)

    for widget in widgets:
        if hasattr(widget, "windowTitle") and hasattr(widget, "setWindowTitle"):
            title = widget.windowTitle()
            if title:
                translate(widget, "windowTitle", title, widget.setWindowTitle)
        if isinstance(widget, (QLabel, QAbstractButton)):
            text = widget.text()
            if text:
                translate(widget, "text", text, widget.setText)
        if isinstance(widget, QGroupBox):
            title = widget.title()
            if title:
                translate(widget, "groupTitle", title, widget.setTitle)
        if hasattr(widget, "toolTip") and hasattr(widget, "setToolTip"):
            tip = widget.toolTip()
            if tip:
                translate(widget, "toolTip", tip, widget.setToolTip)
        if hasattr(widget, "placeholderText") and hasattr(widget, "setPlaceholderText"):
            placeholder = widget.placeholderText()
            if placeholder:
                translate(widget, "placeholder", placeholder, widget.setPlaceholderText)
        if isinstance(widget, QComboBox):
            sources = list(widget.property("_ar_player_combo_sources") or [])
            previous = list(widget.property("_ar_player_combo_last") or [])
            while len(sources) < widget.count():
                sources.append(None)
                previous.append(None)
            for index in range(widget.count()):
                item = widget.itemText(index)
                if item:
                    if sources[index] is None or item != previous[index]:
                        sources[index] = catalog.source_key(item)
                    translated = catalog.t(str(sources[index]), str(sources[index]))
                    widget.setItemText(index, translated)
                    previous[index] = translated
            widget.setProperty("_ar_player_combo_sources", sources)
            widget.setProperty("_ar_player_combo_last", previous)
        if hasattr(widget, "actions"):
            for index, action in enumerate(widget.actions()):
                text = action.text()
                if text:
                    translate(action, f"action_{index}", text, action.setText)
        if isinstance(widget, QTabWidget):
            for index in range(widget.count()):
                text = widget.tabText(index)
                if text:
                    field = f"tab_{index}"
                    source = widget.property(f"_ar_player_source_{field}")
                    last = widget.property(f"_ar_player_last_{field}")
                    if source is None or text != last:
                        source = catalog.source_key(text)
                    translated = catalog.t(str(source), str(source))
                    widget.setTabText(index, translated)
                    widget.setProperty(f"_ar_player_source_{field}", str(source))
                    widget.setProperty(f"_ar_player_last_{field}", translated)


__all__ = ["LANGUAGES", "Translator", "translator", "tr", "set_language",
           "translate_widget_tree"]
