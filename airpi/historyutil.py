"""Time-range helpers shared by the panel and the web UI."""

from __future__ import annotations

PRESETS: dict[str, int] = {
    "1h": 3600,
    "6h": 6 * 3600,
    "24h": 24 * 3600,
    "7d": 7 * 86400,
}


def choose_bucket(span_s: int) -> int:
    span = max(1, int(span_s))
    if span <= 2 * 3600:
        return 60
    if span <= 12 * 3600:
        return 5 * 60
    if span <= 2 * 86400:
        return 15 * 60
    return 3600
