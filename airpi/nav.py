"""Rotate-only screen carousel.

The RGB Encoder Breakout's dial is the only control. Clockwise moves to the
next screen, counter-clockwise to the previous, and the list wraps. Trend
windows are their own screens so a detent always does one obvious thing.
There is no push-button action.
"""

from __future__ import annotations

from enum import Enum
from threading import Lock


class Screen(str, Enum):
    LIVE = "live"
    TREND_1H = "trend_1h"
    TREND_6H = "trend_6h"
    TREND_24H = "trend_24h"
    STATS = "stats"
    INFO = "info"


SCREEN_ORDER: tuple[Screen, ...] = (
    Screen.LIVE,
    Screen.TREND_1H,
    Screen.TREND_6H,
    Screen.TREND_24H,
    Screen.STATS,
    Screen.INFO,
)

SCREEN_TITLES: dict[Screen, str] = {
    Screen.LIVE: "Live",
    Screen.TREND_1H: "CO₂ · 1H",
    Screen.TREND_6H: "CO₂ · 6H",
    Screen.TREND_24H: "CO₂ · 24H",
    Screen.STATS: "24H stats",
    Screen.INFO: "Status",
}

TREND_WINDOWS: dict[Screen, int] = {
    Screen.TREND_1H: 3600,
    Screen.TREND_6H: 6 * 3600,
    Screen.TREND_24H: 24 * 3600,
}


class Navigator:
    def __init__(self, counts_per_step: int = 1, invert: bool = False, index: int = 0):
        self.counts_per_step = max(1, int(counts_per_step))
        self.invert = bool(invert)
        self._index = index % len(SCREEN_ORDER)
        self._acc = 0
        self._lock = Lock()

    def apply_counts(self, delta: int) -> Screen:
        """Apply a raw encoder count change. Several counts can make one detent."""
        with self._lock:
            if delta:
                if self.invert:
                    delta = -delta
                self._acc += int(delta)
                step = self.counts_per_step
                if abs(self._acc) >= step:
                    moves = int(self._acc / step)
                    self._acc -= moves * step
                    self._index = (self._index + moves) % len(SCREEN_ORDER)
            return SCREEN_ORDER[self._index]

    def apply_detents(self, detents: int) -> Screen:
        """Move by whole detents. Used by the simulator dial."""
        return self.apply_counts(int(detents) * self.counts_per_step)

    @property
    def screen(self) -> Screen:
        with self._lock:
            return SCREEN_ORDER[self._index]

    @property
    def index(self) -> int:
        with self._lock:
            return self._index

    @property
    def count(self) -> int:
        return len(SCREEN_ORDER)

    def configure(self, counts_per_step: int, invert: bool) -> None:
        with self._lock:
            self.counts_per_step = max(1, int(counts_per_step))
            self.invert = bool(invert)
            self._acc = 0
