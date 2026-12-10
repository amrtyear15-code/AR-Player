"""Parse show/season/episode and track information from filenames."""
from __future__ import annotations

import re
from pathlib import Path

VIDEO_TOKENS = {"1080p", "720p", "2160p", "4k", "webrip", "web-dl", "webdl", "bluray",
                "brrip", "hdtv", "x264", "x265", "hevc", "aac", "dts", "hdr", "dv",
                "remux", "proper", "repack", "amzn", "nf", "dsnp"}
SXXEYY = re.compile(r"[Ss](\d{1,2})[\s._-]*[Ee](\d{1,3})(?:[\s._-]*[Ee](\d{1,3}))?")
NXNN = re.compile(r"\b(\d{1,2})[xX](\d{1,3})\b")
YEAR = re.compile(r"\b(19\d{2}|20\d{2})\b")
EPISODE_ONLY = re.compile(r"\b(?:[Ee]p?|Episode)[\s._-]*(\d{1,3})\b", re.I)


def clean_title(raw: str) -> str:
    text = raw.replace("_", " ").replace(".", " ")
    text = re.sub(r"\[[^\]]*\]", " ", text)
    text = re.sub(r"\([^)]*\)", " ", text)
    text = re.sub(r"\s+", " ", text).strip(" -")
    return text


def parse_filename(path: str | Path) -> dict:
    p = Path(path)
    stem = p.stem
    parent = p.parent.name
    result: dict = {
        "title": clean_title(stem),
        "series": clean_title(parent) if parent not in {"", ".", "/"} else clean_title(stem),
        "season": None,
        "episode": None,
        "year": None,
        "artist": None,
        "album": None,
        "track": None,
        "kind": "video",
    }
    match = SXXEYY.search(stem)
    if not match:
        match = NXNN.search(stem)
    if match:
        result["season"] = int(match.group(1))
        result["episode"] = int(match.group(2))
        before = stem[:match.start()]
        after_start = match.end()
        after = stem[after_start:]
        title = clean_title(before)
        episode_name = clean_title(re.sub(
            r"\b(1080p|720p|2160p|x264|x265|hevc|webrip|web-dl|hdtv|bluray)\b.*$",
            "", after, flags=re.I))
        result["title"] = episode_name or title or clean_title(stem)
        series = title or clean_title(parent)
        result["series"] = series or result["title"]
        result["kind"] = "video"
    else:
        ep_only = EPISODE_ONLY.search(stem)
        if ep_only:
            result["episode"] = int(ep_only.group(1))
            result["series"] = clean_title(parent)
    year = YEAR.search(stem)
    if year:
        result["year"] = int(year.group(1))
    # strip technical tokens from the display title
    words = [w for w in result["title"].split() if w.lower() not in VIDEO_TOKENS]
    if words:
        result["title"] = " ".join(words)
    if p.suffix.lower() in {".mp3", ".flac", ".m4a", ".ogg", ".opus", ".wav", ".wma"}:
        result["kind"] = "audio"
        result["series"] = result["artist"]
    return result


def series_key(meta: dict) -> str:
    series = (meta.get("series") or meta.get("title") or "Unknown").strip()
    season = meta.get("season")
    return f"{series}::S{int(season):02d}" if season is not None else series


def format_episode(meta: dict) -> str:
    season = meta.get("season")
    episode = meta.get("episode")
    if season is None or episode is None:
        return ""
    return f"S{int(season):02d}E{int(episode):02d}"


def group_series(rows) -> dict[str, list]:
    groups: dict[str, list] = {}
    for row in rows:
        series = row["series"] if "series" in row.keys() else None
        if not series:
            continue
        groups.setdefault(series, []).append(row)
    for items in groups.values():
        items.sort(key=lambda r: (r["season"] or 0, r["episode"] or 0))
    return groups


def subtitle_matches(video_stem: str, subtitle_stem: str) -> bool:
    """Loose matching used by the batch pairing table."""
    a = re.sub(r"[^a-z0-9]+", " ", video_stem.lower()).strip()
    b = re.sub(r"[^a-z0-9]+", " ", subtitle_stem.lower()).strip()
    if not b:
        return False
    if b.startswith(a) or a.startswith(b):
        return True
    a_tokens = set(a.split())
    b_tokens = set(b.split())
    meaningful = {t for t in a_tokens if len(t) > 2 and not t.isdigit()}
    return bool(meaningful) and len(meaningful & b_tokens) >= max(1, len(meaningful) // 2)
