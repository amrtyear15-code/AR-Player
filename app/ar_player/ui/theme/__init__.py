"""Active theme accessor shared by painted widgets."""
from __future__ import annotations

from .tokens import ThemeTokens

_active: ThemeTokens = ThemeTokens()


def set_active_theme(tokens: ThemeTokens) -> None:
    global _active
    _active = tokens


def theme() -> ThemeTokens:
    return _active


__all__ = ["ThemeTokens", "theme", "set_active_theme"]
