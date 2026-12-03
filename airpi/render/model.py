"""Plain data for one panel frame. The renderer does not touch the database."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from airpi.bands import Bands
from airpi.hardware.base import Reading
from airpi.nav import Screen


@dataclass(frozen=True)
class SeriesPoint:
    co2: float


@dataclass(frozen=True)
class StatLine:
    label: str
    current: str
    minimum: str
    average: str
    maximum: str


@dataclass(frozen=True)
class InfoLine:
    label: str
    value: str
    accent: bool = False


@dataclass(frozen=True)
class FrameModel:
    screen: Screen
    index: int
    total: int
    now: datetime
    unit: str
    reading: Reading | None
    stale: bool
    warming: bool
    bands: Bands
    history: tuple[SeriesPoint, ...]
    stats: tuple[StatLine, ...]
    info: tuple[InfoLine, ...]
    error: str | None = None
