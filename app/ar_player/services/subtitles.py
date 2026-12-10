"""Subtitle parsing, encoding detection and non-destructive shifting.

Uses pysubs2 when available, with a complete built-in SRT/ASS parser fallback
so the app keeps working on a minimal install.
"""
from __future__ import annotations

import re
from dataclasses import dataclass, replace
from pathlib import Path

try:
    import pysubs2  # type: ignore
    HAS_PYSUBS2 = True
except Exception:  # pragma: no cover - optional dependency
    pysubs2 = None
    HAS_PYSUBS2 = False

TIMECODE = re.compile(r"(?:(\d+):)?(\d{1,2}):(\d{2})[,.](\d{1,3})")
ASS_TAG = re.compile(r"\{[^}]*\}")


@dataclass(frozen=True)
class Cue:
    start_ms: int
    end_ms: int
    text: str

    @property
    def duration_ms(self) -> int:
        return max(0, self.end_ms - self.start_ms)


def parse_timecode(value: str) -> int:
    match = TIMECODE.search(value.strip())
    if not match:
        return 0
    hours = int(match.group(1) or 0)
    minutes = int(match.group(2))
    seconds = int(match.group(3))
    millis = int(match.group(4).ljust(3, "0")[:3])
    return ((hours * 3600 + minutes * 60 + seconds) * 1000) + millis


def format_timecode(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, millis = divmod(rem, 1000)
    return f"{hours:02d}:{minutes:02d}:{seconds:02d},{millis:03d}"


def format_ass_time(ms: int) -> str:
    ms = max(0, int(ms))
    hours, rem = divmod(ms, 3_600_000)
    minutes, rem = divmod(rem, 60_000)
    seconds, centis = divmod(rem, 10)
    return f"{hours}:{minutes:02d}:{seconds:02d}.{centis:02d}"


def parse_srt(text: str) -> list[Cue]:
    cues: list[Cue] = []
    blocks = re.split(r"\n\s*\n", text.replace("\r\n", "\n").replace("\r", "\n").strip())
    for block in blocks:
        lines = block.split("\n")
        if not lines:
            continue
        time_index = next((i for i, line in enumerate(lines) if "-->" in line), None)
        if time_index is None:
            continue
        left, _, right = lines[time_index].partition("-->")
        start = parse_timecode(left)
        end = parse_timecode(right)
        body = "\n".join(lines[time_index + 1:]).strip()
        if body:
            cues.append(Cue(start, max(start, end), body))
    return cues


def parse_ass(text: str) -> list[Cue]:
    cues: list[Cue] = []
    in_events = False
    for raw in text.replace("\r\n", "\n").split("\n"):
        line = raw.strip()
        if line.lower().startswith("[events]"):
            in_events = True
            continue
        if line.startswith("[") and in_events:
            in_events = False
        if not in_events or not line.lower().startswith("dialogue:"):
            continue
        payload = line.split(":", 1)[1]
        parts = payload.split(",", 9)
        if len(parts) < 10:
            continue
        start = parse_timecode(parts[1])
        end = parse_timecode(parts[2])
        body = ASS_TAG.sub("", parts[9]).replace(r"\N", "\n").strip()
        if body:
            cues.append(Cue(start, max(start, end), body))
    return cues


def detect_encoding(data: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "cp1256", "cp1252", "iso-8859-1"):
        try:
            data.decode(encoding)
            return encoding
        except UnicodeDecodeError:
            continue
    return "cp1256"


def load_subtitle(path: str | Path, encoding: str = "auto") -> list[Cue]:
    raw = Path(path).read_bytes()
    chosen = detect_encoding(raw) if encoding in {"", "auto"} else encoding
    try:
        text = raw.decode(chosen, errors="replace")
    except LookupError:
        text = raw.decode("utf-8", errors="replace")
    lower = str(path).lower()
    if lower.endswith((".ass", ".ssa")):
        if HAS_PYSUBS2:
            try:
                subs = pysubs2.SSAFile.from_string(text)
                cues = [Cue(int(s.start), int(s.end), s.plaintext)
                        for s in subs if s.plaintext.strip()]
                if cues:
                    return cues
            except Exception:
                pass
        return parse_ass(text)
    if lower.endswith((".vtt", ".srt", ".sub")):
        return parse_srt(text)
    cues = parse_srt(text)
    return cues or parse_ass(text)


def shift_cues(cues: list[Cue], delta_ms: int, clamp_at_zero: bool = True) -> list[Cue]:
    """Move every cue by delta_ms. Pure math, covered by tests."""
    shifted: list[Cue] = []
    for cue in cues:
        start = cue.start_ms + int(delta_ms)
        end = cue.end_ms + int(delta_ms)
        if clamp_at_zero:
            start = max(0, start)
            end = max(start + 1, end)
        shifted.append(Cue(start, end, cue.text))
    return shifted


def shift_cue(cue: Cue, delta_ms: int) -> Cue:
    return shift_cues([cue], delta_ms)[0]


def find_cue_at(cues: list[Cue], position_ms: int) -> Cue | None:
    for cue in cues:
        if cue.start_ms <= position_ms <= cue.end_ms:
            return cue
    return None


def save_srt(cues: list[Cue], destination: Path) -> Path:
    lines = []
    for index, cue in enumerate(sorted(cues, key=lambda c: c.start_ms), start=1):
        lines.extend([str(index),
                      f"{format_timecode(cue.start_ms)} --> {format_timecode(cue.end_ms)}",
                      cue.text, ""])
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text("\n".join(lines), encoding="utf-8")
    return destination


def auto_match_score(video_title: str, subtitle_name: str, mode: str) -> float:
    if mode == "Off":
        return 0.0
    a = re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", video_title.lower()).strip()
    b = re.sub(r"[^a-z0-9\u0600-\u06FF]+", " ", subtitle_name.lower()).strip()
    if not a or not b:
        return 0.0
    if mode == "Exact title match":
        return 1.0 if a == b else 0.0
    if mode == "Any title":
        return 0.55 if (a in b or b in a) else 0.2
    if mode == "Contains title":
        return 0.85 if a in b else 0.0
    if mode == "Title with extra characters":
        return 0.8 if b.startswith(a) or a.startswith(b) else 0.0
    return 0.0
