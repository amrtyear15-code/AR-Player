"""Audio waveform peaks, cached to disk, plus procedural demo peaks."""
from __future__ import annotations

import hashlib
import json
import math
from pathlib import Path

from ..constants import WAVEFORM_CACHE_DIR
from . import ffmpeg


def peaks_for(path: str | Path, buckets: int = 320) -> list[float]:
    key = hashlib.sha1(str(path).encode("utf-8", "replace")).hexdigest()[:18]
    cache = WAVEFORM_CACHE_DIR / f"{key}-{buckets}.json"
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            if isinstance(data, list) and data:
                return [float(v) for v in data]
        except Exception:
            pass
    peaks = ffmpeg.waveform_peaks(path, buckets)
    if not peaks:
        peaks = demo_peaks(buckets)
    try:
        cache.parent.mkdir(parents=True, exist_ok=True)
        cache.write_text(json.dumps(peaks), encoding="utf-8")
    except OSError:
        pass
    return peaks


def demo_peaks(buckets: int = 320, seed: int = 7) -> list[float]:
    """Deterministic, musical-looking peaks for demo content."""
    values = []
    for i in range(buckets):
        envelope = 0.32 + 0.25 * math.sin(i / 23.0 + seed) + 0.18 * math.sin(i / 7.0)
        beat = 1.0 if (i % 12) in (0, 1, 6, 11) else 0.55
        jitter = 0.12 * math.sin(i * 1.7 + seed * 2)
        values.append(max(0.06, min(1.0, abs(envelope * beat + jitter))))
    return values
