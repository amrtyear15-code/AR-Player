"""Tiny JSON translation layer with RTL awareness.

Strings live in resources/i18n/<language>.json. Missing keys fall back to the
English catalog and then to the literal key, so the UI never shows blanks.
"""
from __future__ import annotations

import json
import logging
from pathlib import Path

from .constants import I18N_DIR

log = logging.getLogger(__name__)

LANGUAGES = {"en": "English", "ar": "العربية"}
RTL_LANGUAGES = {"ar", "he", "fa", "ur"}


class Translator:
    def __init__(self, language: str = "en") -> None:
        self.language = language if language in LANGUAGES else "en"
        self._en: dict[str, str] = {}
        self._current: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        self._en = self._read("en")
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


__all__ = ["LANGUAGES", "Translator", "translator", "tr", "set_language"]
