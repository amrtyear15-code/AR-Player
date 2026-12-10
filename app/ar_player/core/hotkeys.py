"""PotPlayer-inspired default hotkey map and conflict detection."""
from __future__ import annotations

from dataclasses import dataclass

from PyQt6.QtGui import QKeySequence


@dataclass(frozen=True)
class Hotkey:
    action: str
    sequence: str
    description: str
    category: str = "Playback"


DEFAULT_HOTKEYS: list[Hotkey] = [
    Hotkey("play_pause", "Space", "Play / Pause"),
    Hotkey("fullscreen", "Enter", "Toggle fullscreen"),
    Hotkey("exit_fullscreen", "Esc", "Leave fullscreen / close menus", "Window"),
    Hotkey("seek_forward", "Right", "Seek forward 5 seconds"),
    Hotkey("seek_back", "Left", "Seek back 5 seconds"),
    Hotkey("seek_forward_long", "Shift+Right", "Seek forward 30 seconds"),
    Hotkey("seek_back_long", "Shift+Left", "Seek back 30 seconds"),
    Hotkey("next_file", "Ctrl+Right", "Next in queue"),
    Hotkey("prev_file", "Ctrl+Left", "Previous in queue"),
    Hotkey("chapter_next", "PageDown", "Next chapter"),
    Hotkey("chapter_prev", "PageUp", "Previous chapter"),
    Hotkey("volume_up", "Up", "Volume up 5%"),
    Hotkey("volume_down", "Down", "Volume down 5%"),
    Hotkey("mute", "M", "Mute / unmute"),
    Hotkey("speed_down", "X", "Slower"),
    Hotkey("speed_up", "C", "Faster"),
    Hotkey("speed_reset", "Z", "Reset speed"),
    Hotkey("zoom_in", "Shift+Z", "Zoom in"),
    Hotkey("zoom_out", "Shift+Q", "Zoom out"),
    Hotkey("reset", "Backspace", "Reset speed, zoom and rotation"),
    Hotkey("goto_time", "G", "Go to time"),
    Hotkey("frame_next", "F", "Next frame (paused)"),
    Hotkey("frame_prev", "D", "Previous frame (paused)"),
    Hotkey("performance_osd", "Tab", "Detailed performance OSD"),
    Hotkey("rename", "F2", "Rename current file"),
    Hotkey("playlist", "F3", "Show playlist"),
    Hotkey("settings", "F5", "Open settings"),
    Hotkey("settings_alt", "Ctrl+P", "Open settings"),
    Hotkey("sidebar", "F6", "Toggle right sidebar"),
    Hotkey("subtitles", "F7", "Subtitle menu"),
    Hotkey("drawer", "F12", "Toggle compact library drawer"),
    Hotkey("hide_ui", "Ctrl+\\", "Hide all interface"),
    Hotkey("bookmark_add", "P", "Add bookmark"),
    Hotkey("bookmark_add_alt", "Ctrl+B", "Add bookmark"),
    Hotkey("bookmarks_show", "H", "Show bookmarks"),
    Hotkey("ab_start", "[", "Set A-B repeat start"),
    Hotkey("ab_end", "]", "Set A-B repeat end"),
    Hotkey("ab_clear", "\\", "Clear A-B repeat"),
    Hotkey("loop", "L", "Cycle loop mode"),
    Hotkey("audio_menu", "A", "Audio menu"),
    Hotkey("subtitle_menu", "J", "Subtitle menu"),
    Hotkey("speed_inc", ">", "Increase speed"),
    Hotkey("speed_dec", "<", "Decrease speed"),
    Hotkey("pitch_up", "Shift+>", "Increase audio pitch"),
    Hotkey("pitch_down", "Shift+<", "Decrease audio pitch"),
    Hotkey("next_episode", "Shift+N", "Next episode"),
    Hotkey("screenshot", "Ctrl+E", "Save screenshot"),
    Hotkey("copy_frame", "Ctrl+C", "Copy frame to clipboard"),
    Hotkey("record", "Alt+C", "Start / stop recording"),
    Hotkey("undo", "Ctrl+Z", "Undo last seek"),
    Hotkey("paste_url", "Ctrl+V", "Open clipboard URL"),
    Hotkey("scene_explorer", "Shift+S", "Scene explorer"),
    Hotkey("open_file", "Ctrl+O", "Open file(s)", "File"),
    Hotkey("open_folder", "Ctrl+F", "Open folder", "File"),
    Hotkey("open_network", "Ctrl+N", "Open network stream", "File"),
    Hotkey("open_capture", "Ctrl+C", "Open capture device", "File"),
    Hotkey("convert", "Ctrl+R", "Convert media", "File"),
]

ACTION_DESCRIPTIONS = {hk.action: hk.description for hk in DEFAULT_HOTKEYS}
ACTION_CATEGORIES = {hk.action: hk.category for hk in DEFAULT_HOTKEYS}


def default_map() -> dict[str, str]:
    return {hk.action: hk.sequence for hk in DEFAULT_HOTKEYS}


def find_conflicts(mapping: dict[str, str]) -> dict[str, list[str]]:
    """Return sequence -> actions for every sequence bound more than once."""
    seen: dict[str, list[str]] = {}
    for action, sequence in mapping.items():
        if not sequence:
            continue
        key = canonical(sequence)
        seen.setdefault(key, []).append(action)
    return {seq: actions for seq, actions in seen.items() if len(actions) > 1}


def canonical(sequence: str) -> str:
    return QKeySequence(sequence).toString(QKeySequence.SequenceFormat.PortableText)


def pressed_sequence(event) -> str:
    return QKeySequence(event.keyCombination()).toString(QKeySequence.SequenceFormat.PortableText)


def match_action(mapping: dict[str, str], event) -> str | None:
    pressed = pressed_sequence(event)
    for action, sequence in mapping.items():
        if sequence and canonical(sequence) == pressed:
            return action
    return None
