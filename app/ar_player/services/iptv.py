"""M3U/M3U8 and XMLTV parsing for IPTV without external dependencies."""
from __future__ import annotations

import re
import urllib.request
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path

ATTR_RE = re.compile(r'([\w-]+)="([^"]*)"')


@dataclass
class Channel:
    name: str = ""
    url: str = ""
    group: str = ""
    logo: str = ""
    tvg_id: str = ""
    extras: dict = field(default_factory=dict)


def _attrs(line: str) -> dict[str, str]:
    return {k.lower(): v for k, v in ATTR_RE.findall(line)}


def parse_m3u(text: str) -> list[Channel]:
    """Parse an extended M3U playlist. Tolerates CRLF, BOM and comments."""
    channels: list[Channel] = []
    pending: dict | None = None
    group_override = ""
    for raw in text.replace("\ufeff", "").splitlines():
        line = raw.strip()
        if not line:
            continue
        if line.startswith("#EXTINF"):
            attrs = _attrs(line)
            _, _, display = line.partition(",")
            name = display.strip() or attrs.get("tvg-name", "") or attrs.get("tvg-id", "")
            pending = {
                "name": name,
                "group": attrs.get("group-title", group_override),
                "logo": attrs.get("tvg-logo", ""),
                "tvg_id": attrs.get("tvg-id", ""),
                "extras": attrs,
            }
            group_override = ""
        elif line.startswith("#EXTGRP"):
            group_override = line.partition(":")[2].strip()
            if pending is not None:
                pending["group"] = group_override
        elif line.startswith("#"):
            continue
        elif pending is not None:
            pending["url"] = line
            channels.append(Channel(**pending))
            pending = None
    # dedupe by url, keep the richer first occurrence
    seen = set()
    unique = []
    for channel in channels:
        if not channel.url or channel.url in seen:
            continue
        seen.add(channel.url)
        unique.append(channel)
    return unique


def load_m3u(source: str, timeout: int = 8) -> list[Channel]:
    if source.startswith(("http://", "https://")):
        request = urllib.request.Request(source, headers={"User-Agent": "AR-Player/1.0"})
        with urllib.request.urlopen(request, timeout=timeout) as response:
            text = response.read().decode("utf-8", errors="replace")
    else:
        text = Path(source).expanduser().read_text(encoding="utf-8", errors="replace")
    return parse_m3u(text)


def parse_xmltv(text: str) -> dict[str, dict[str, str]]:
    """Return channel id -> {now, next} programme titles."""
    schedule: dict[str, dict[str, str]] = {}
    try:
        root = ET.fromstring(text)
    except ET.ParseError:
        return schedule
    for programme in root.findall("programme"):
        channel = programme.attrib.get("channel", "")
        title_el = programme.find("title")
        title = (title_el.text or "") if title_el is not None else ""
        slot = schedule.setdefault(channel, {})
        if "now" not in slot:
            slot["now"] = title
        elif "next" not in slot:
            slot["next"] = title
    return schedule


def to_m3u(channels: list[Channel]) -> str:
    lines = ["#EXTM3U"]
    for c in channels:
        lines.append(
            f'#EXTINF:-1 tvg-id="{c.tvg_id}" tvg-name="{c.name}" '
            f'tvg-logo="{c.logo}" group-title="{c.group}",{c.name}')
        lines.append(c.url)
    return "\n".join(lines) + "\n"
