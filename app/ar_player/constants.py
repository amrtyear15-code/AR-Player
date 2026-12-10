"""Single source of truth for names, paths, palettes and limits."""
from __future__ import annotations

import os
import shutil
from pathlib import Path

APP_NAME = "AR Player"
APP_ID = "ar-player"
APP_VERSION = "1.0.0"
ORG_NAME = "AR Player"

VIDEO_EXTENSIONS = {
    ".mp4", ".mkv", ".webm", ".avi", ".mov", ".m4v", ".wmv", ".flv",
    ".mpg", ".mpeg", ".ts", ".m2ts", ".ogv", ".vob", ".3gp", ".divx",
}
AUDIO_EXTENSIONS = {
    ".mp3", ".flac", ".ogg", ".opus", ".m4a", ".aac", ".wav", ".wma",
    ".alac", ".aiff", ".ape", ".mka",
}
SUBTITLE_EXTENSIONS = {".srt", ".ass", ".ssa", ".vtt", ".sub", ".smi"}

# Nine curated accents from the Figma system.
ACCENTS: dict[str, str] = {
    "Amber Orange": "#E88318",
    "Coral Red": "#E84D38",
    "Warm Gold": "#D4A82A",
    "Emerald Green": "#22B136",
    "Cyan Blue": "#1AA8D8",
    "Royal Blue": "#1D5CE6",
    "Electric Purple": "#8A3FFC",
    "Magenta Pink": "#E63E9C",
    "Neutral Silver": "#9E9E9E",
}
DEFAULT_ACCENT = "Amber Orange"

THEMES = ["Dark", "Light", "System", "PotPlayer Gold", "PotPlayer Blue"]

AUDIO_TOOLBAR_WIDGETS = [
    "Spacer", "Divider", "Playback Speed", "Forward/Backward 10s & 15s",
    "Stop", "Repeat", "Shuffle", "Record", "Snapshot", "Picture in Picture",
    "HDR", "Zoom", "Right Sidebar", "Go Home", "Thumbnail",
    "File/Artist/Folder/Playlist Name", "Properties", "Replay", "Chapters",
    "Favorite", "Bookmark", "Bookmarks", "Playlists",
]

SORT_OPTIONS = [
    "Unwatched First", "Watched First", "Newest First", "Oldest First",
    "Title A-Z", "Title Z-A", "Artist A-Z", "Artist Z-A", "Album A-Z",
    "Album Z-A", "Track Number", "URI", "Disc Number", "Duration",
    "Progress", "Date Added",
]

HDR_MODES = ["Auto", "Off", "HDR10", "HDR10+", "Dolby Vision", "HLG"]
EQ_FREQUENCIES = ["60", "170", "310", "600", "1K", "3K", "6K", "12K", "14K", "16K"]
EQ_PRESETS = {
    "None": [0] * 10,
    "Flat": [0] * 10,
    "Classical": [0, 0, 0, 0, 0, 0, -2, -3, -4, -5],
    "Club": [0, 0, 3, 5, 5, 4, 2, 0, 0, 0],
    "Dance": [5, 4, 1, 0, 0, -2, -3, -3, 0, 0],
    "Full Bass": [7, 7, 7, 4, 1, -2, -4, -5, -5, -5],
    "Full Bass & Treble": [6, 6, 3, 3, 0, 0, 1, 4, 6, 7],
    "Full Treble": [-5, -5, -5, -3, 1, 4, 6, 7, 8, 8],
}
VIZ_MODES = ["Disabled", "Spectrometer", "Scope", "Spectrum", "Waveform"]


def _xdg(env: str, default: str) -> Path:
    value = os.environ.get(env)
    base = Path(value) if value else Path.home() / default
    return base / APP_ID


DATA_DIR = _xdg("XDG_DATA_HOME", ".local/share")
CONFIG_DIR = _xdg("XDG_CONFIG_HOME", ".config")
CACHE_DIR = _xdg("XDG_CACHE_HOME", ".cache")
STATE_DIR = _xdg("XDG_STATE_HOME", ".local/state")

DB_PATH = DATA_DIR / "media_state.db"
THUMB_CACHE_DIR = CACHE_DIR / "thumbs"
WAVEFORM_CACHE_DIR = CACHE_DIR / "waveforms"
LOG_PATH = STATE_DIR / "app.log"
SETTINGS_PATH = CONFIG_DIR / "settings.json"
ICON_DIR = Path(__file__).resolve().parent.parent / "resources" / "icons"
THEME_DIR = Path(__file__).resolve().parent.parent / "resources" / "themes"
I18N_DIR = Path(__file__).resolve().parent.parent / "resources" / "i18n"
DEMO_THUMB = "demo://artwork"

THUMB_CACHE_LIMIT_BYTES = 500 * 1024 * 1024


def ensure_dirs() -> None:
    for directory in (DATA_DIR, CONFIG_DIR, CACHE_DIR, STATE_DIR, THUMB_CACHE_DIR,
                      WAVEFORM_CACHE_DIR, LOG_PATH.parent):
        directory.mkdir(parents=True, exist_ok=True)


def install_hint() -> str:
    if shutil.which("apt-get"):
        return "sudo apt install libmpv2 ffmpeg"
    if shutil.which("dnf"):
        return "sudo dnf install mpv-libs ffmpeg"
    if shutil.which("pacman"):
        return "sudo pacman -S mpv ffmpeg"
    return "Install libmpv and ffmpeg with your distribution's package manager"


def libmpv_available() -> bool:
    try:
        import ctypes.util
        return ctypes.util.find_library("mpv") is not None
    except Exception:
        return False


def ffmpeg_available() -> bool:
    return shutil.which("ffmpeg") is not None and shutil.which("ffprobe") is not None
