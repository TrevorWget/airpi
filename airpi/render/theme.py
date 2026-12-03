"""Colours and fonts for the 240×240 panel.

DejaVu is installed by ``install.sh`` and is the face the layout was measured
against. ``AIRPI_FONT`` / ``AIRPI_FONT_BOLD`` override it.
"""

from __future__ import annotations

import os
from functools import lru_cache
from pathlib import Path

from PIL import ImageFont

BG = (12, 14, 18)
CARD = (22, 26, 34)
LINE = (46, 52, 64)
TEXT = (236, 239, 244)
MUTED = (154, 163, 178)
DIM = (104, 112, 128)

_REGULAR = (
    os.environ.get("AIRPI_FONT", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Regular.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Regular.ttf",
)
_BOLD = (
    os.environ.get("AIRPI_FONT_BOLD", ""),
    "/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
    "/usr/share/fonts/truetype/liberation2/LiberationSans-Bold.ttf",
)


def _first(paths: tuple[str, ...]) -> str | None:
    for path in paths:
        if path and Path(path).is_file():
            return path
    return None


REGULAR_PATH = _first(_REGULAR)
BOLD_PATH = _first(_BOLD)


@lru_cache(maxsize=64)
def font(size: int, bold: bool = False):
    path = BOLD_PATH if bold and BOLD_PATH else REGULAR_PATH
    if path is None:
        return ImageFont.load_default()
    return ImageFont.truetype(path, size=size)


def mix(a: tuple[int, int, int], b: tuple[int, int, int], t: float) -> tuple[int, int, int]:
    t = max(0.0, min(1.0, t))
    return tuple(int(a[i] * (1.0 - t) + b[i] * t) for i in range(3))  # type: ignore[return-value]
