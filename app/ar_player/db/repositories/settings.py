"""Settings, hotkeys, workspace profiles and library roots."""
from __future__ import annotations

import json
import time
from typing import Any

from ..schema import Database

DEFAULT_SETTINGS: dict[str, str] = {
    "theme": "Dark",
    "accent": "Amber Orange",
    "custom_accent": "",
    "language": "en",
    "font_px": "13",
    "volume": "82",
    "muted": "0",
    "autohide_delay": "2000",
    "autohide_paused": "0",
    "native_decorations": "0",
    "single_click_play": "1",
    "wheel_action": "volume",
    "start_fullscreen": "0",
    "resume_enabled": "1",
    "resume_autodismiss": "8",
    "hwdec": "auto",
    "performance_preset": "High Quality (gpu-hq)",
    "hdr_mode": "Auto",
    "deband": "1",
    "interpolation": "0",
    "audio_output": "auto",
    "audio_exclusive": "0",
    "volume_max": "200",
    "night_mode": "0",
    "loudness": "0",
    "noise_reduction": "0",
    "spatial": "0",
    "subtitle_font": "Inter",
    "subtitle_size_mode": "Relative",
    "subtitle_size": "100",
    "subtitle_color": "#EFEFEF",
    "subtitle_opacity": "100",
    "subtitle_outline": "2",
    "subtitle_outline_color": "#000000",
    "subtitle_shadow": "1",
    "subtitle_position": "94",
    "subtitle_override_ass": "0",
    "subtitle_autoload": "Any title",
    "subtitle_encoding": "auto",
    "skip_intro": "0",
    "skip_outro": "0",
    "repeat_mode": "off",
    "shuffle": "0",
    "after_playback": "Nothing",
    "sleep_timer": "0",
    "visualizer": "Spectrometer",
    "seek_step": "5",
    "pip_on_top": "1",
    "window_opacity": "100",
    "always_on_top": "0",
    "last_tab": "home",
    "onboarded": "0",
    "thumbnail_cache_mb": "500",
    "recording_dir": "",
    "screenshot_dir": "",
    "default_profile": "Movies",
    "library_view": "grid",
    "toolbar_widgets": "drawer,folder,title,spacer,prev,back10,play,forward10,next,stop,spacer,speed,volume,subtitles,audio,sidebar,fullscreen",
    "iptv_reconnect": "1",
    "epg_url": "",
}

BUILTIN_PROFILES = {
    "Movies": {"theme": "Dark", "accent": "Amber Orange", "audio": "Stereo",
               "subtitle": "Off", "toolbar": "cinema"},
    "Shows": {"theme": "Dark", "accent": "Cyan Blue", "audio": "Dialogue",
              "subtitle": "Auto", "toolbar": "episode"},
    "Music": {"theme": "PotPlayer Blue", "accent": "Electric Purple",
              "audio": "Spatial", "subtitle": "Off", "toolbar": "music"},
    "Work": {"theme": "Light", "accent": "Neutral Silver", "audio": "Mono",
             "subtitle": "On", "toolbar": "minimal"},
}


class SettingsRepository:
    def __init__(self, db: Database) -> None:
        self.db = db
        self.cache: dict[str, str] = {}
        self._load()

    def _load(self) -> None:
        rows = self.db.query("SELECT key, value FROM settings")
        self.cache = {r["key"]: r["value"] for r in rows}

    def seed(self) -> None:
        existing = {r["key"] for r in self.db.query("SELECT key FROM settings")}
        rows = [(k, v) for k, v in DEFAULT_SETTINGS.items() if k not in existing]
        if rows:
            self.db.executemany("INSERT INTO settings (key, value) VALUES (?,?)", rows)
        self._load()
        if not self.db.query("SELECT id FROM profiles LIMIT 1"):
            self.db.executemany(
                "INSERT INTO profiles (name, builtin, payload, updated_at) VALUES (?,?,?,?)",
                [(name, 1, json.dumps(payload), time.time())
                 for name, payload in BUILTIN_PROFILES.items()])
        self.db.commit() if hasattr(self.db, "commit") else None

    # -- values ----------------------------------------------------------
    def get(self, key: str, default: str = "") -> str:
        return self.cache.get(key, DEFAULT_SETTINGS.get(key, default))

    def get_int(self, key: str, default: int = 0) -> int:
        try:
            return int(float(self.get(key, str(default))))
        except (TypeError, ValueError):
            return default

    def get_float(self, key: str, default: float = 0.0) -> float:
        try:
            return float(self.get(key, str(default)))
        except (TypeError, ValueError):
            return default

    def get_bool(self, key: str, default: bool = False) -> bool:
        value = self.get(key, "1" if default else "0")
        return value.lower() in {"1", "true", "yes", "on"}

    def set(self, key: str, value: Any) -> None:
        text = str(value)
        self.cache[key] = text
        self.db.execute(
            "INSERT INTO settings (key, value) VALUES (?,?) "
            "ON CONFLICT(key) DO UPDATE SET value=excluded.value", (key, text))

    def set_many(self, values: dict[str, Any]) -> None:
        for key, value in values.items():
            self.set(key, value)

    def all(self) -> dict[str, str]:
        return dict(self.cache)

    # -- profiles --------------------------------------------------------
    def profiles(self):
        return self.db.query("SELECT * FROM profiles ORDER BY builtin DESC, name")

    def create_profile(self, name: str, payload: dict | None = None) -> int:
        cur = self.db.execute(
            "INSERT INTO profiles (name, builtin, payload, updated_at) VALUES (?,0,?,?)",
            (name, json.dumps(payload or {}), time.time()))
        return int(cur.lastrowid)

    def profile_payload(self, name: str) -> dict:
        row = self.db.one("SELECT payload FROM profiles WHERE name=?", (name,))
        if not row:
            return {}
        try:
            return json.loads(row["payload"])
        except Exception:
            return {}

    def apply_profile(self, name: str) -> dict:
        payload = self.profile_payload(name)
        for key in ("theme", "accent", "volume"):
            if key in payload:
                self.set(key, payload[key])
        self.set("default_profile", name)
        manager = payload.get("toolbar")
        toolbars = {
            "cinema": "drawer,folder,title,prev,play,next,stop,speed,spacer,volume,subtitles,audio,sidebar,fullscreen",
            "episode": "drawer,folder,title,prev,play,next,stop,bookmark,chapters,spacer,volume,subtitles,audio,sidebar,fullscreen",
            "music": "drawer,title,prev,play,next,stop,shuffle,repeat,spacer,volume,visualizer,fullscreen",
            "minimal": "drawer,title,prev,play,next,spacer,volume,fullscreen",
        }
        if manager in toolbars:
            self.set("toolbar_widgets", toolbars[manager])
        return payload

    # -- hotkeys ---------------------------------------------------------
    def hotkeys(self) -> dict[str, str]:
        return {r["action"]: r["sequence"] for r in self.db.query("SELECT * FROM hotkeys")}

    def set_hotkey(self, action: str, sequence: str) -> None:
        self.db.execute(
            "INSERT INTO hotkeys (action, sequence) VALUES (?,?) "
            "ON CONFLICT(action) DO UPDATE SET sequence=excluded.sequence",
            (action, sequence))


class LibraryRepository:
    DEFAULT_ROOTS = ["~/Videos", "~/Movies", "~/Music"]

    def __init__(self, db: Database) -> None:
        self.db = db

    def seed(self) -> None:
        if not self.db.query("SELECT path FROM library_roots LIMIT 1"):
            for path in self.DEFAULT_ROOTS:
                self.db.execute(
                    "INSERT OR IGNORE INTO library_roots (path, added_at) VALUES (?,?)",
                    (path, time.time()))

    def roots(self):
        return self.db.query("SELECT * FROM library_roots ORDER BY added_at")

    def add_root(self, path: str, kind: str = "video") -> None:
        self.db.execute(
            "INSERT OR IGNORE INTO library_roots (path, added_at, kind) VALUES (?,?,?)",
            (path, time.time(), kind))

    def remove_root(self, path: str) -> None:
        self.db.execute("DELETE FROM library_roots WHERE path=?", (path,))
