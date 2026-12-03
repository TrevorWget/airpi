"""Fixed frames used by --render-samples and the layout tests."""

from __future__ import annotations

from datetime import datetime
from pathlib import Path

from airpi.bands import Bands
from airpi.hardware.base import Reading
from airpi.nav import SCREEN_ORDER, Screen
from airpi.render.model import FrameModel, InfoLine, SeriesPoint, StatLine
from airpi.render.screens import render

WHEN = datetime(2026, 12, 3, 18, 42)


def _history(start: int, end: int, count: int = 72) -> tuple[SeriesPoint, ...]:
    points = []
    for index in range(count):
        t = index / max(1, count - 1)
        # A workday rise with a meeting spike, so every band appears on the line.
        co2 = 640 + 280 * t + 420 * max(0.0, 1 - abs(t - 0.72) / 0.12)
        points.append(SeriesPoint(co2))
    return tuple(points)


def _stats() -> tuple[StatLine, ...]:
    return (
        StatLine("CO₂", "964", "612", "844", "1410"),
        StatLine("TEMP", "72.4°F", "69.8", "71.6", "74.1"),
        StatLine("HUMIDITY", "41%", "36%", "40%", "48%"),
    )


def _info(sensor: str = "SCD41", accent: bool = False) -> tuple[InfoLine, ...]:
    return (
        InfoLine("LAN", "192.168.1.42"),
        InfoLine("WEB", "192.168.1.42:8741"),
        InfoLine("UP", "2d 4h 18m"),
        InfoLine("NIGHT", "Day · 22:00–07:00"),
        InfoLine("LIGHT", "LCD 90% · LED 45%"),
        InfoLine("SENSOR", sensor, accent=accent),
    )


def _model(
    screen: Screen,
    *,
    co2: int | None = 964,
    temp_c: float = 22.4,
    humidity: float = 41,
    warming: bool = False,
    stale: bool = False,
    history: tuple[SeriesPoint, ...] | None = None,
    sensor: str = "SCD41",
    accent: bool = False,
) -> FrameModel:
    reading = None
    if co2 is not None and not warming:
        reading = Reading(WHEN.timestamp(), co2, temp_c, humidity)
    return FrameModel(
        screen=screen,
        index=SCREEN_ORDER.index(screen),
        total=len(SCREEN_ORDER),
        now=WHEN,
        unit="F",
        reading=reading,
        stale=stale,
        warming=warming,
        bands=Bands(),
        history=history if history is not None else _history(0, 1),
        stats=_stats(),
        info=_info(sensor, accent),
    )


def sample_models() -> list[tuple[str, FrameModel]]:
    return [
        ("live", _model(Screen.LIVE, co2=964)),
        ("live-good", _model(Screen.LIVE, co2=642, humidity=38)),
        ("live-poor", _model(Screen.LIVE, co2=1410, humidity=46)),
        ("live-warming", _model(Screen.LIVE, co2=None, warming=True)),
        ("trend-1h", _model(Screen.TREND_1H, co2=964)),
        ("trend-6h", _model(Screen.TREND_6H, co2=1104)),
        ("trend-24h", _model(Screen.TREND_24H, co2=1410)),
        ("trend-empty", _model(Screen.TREND_6H, history=())),
        ("stats", _model(Screen.STATS, co2=964)),
        ("status", _model(Screen.INFO, co2=964)),
    ]


def write_samples(directory: Path) -> list[Path]:
    directory.mkdir(parents=True, exist_ok=True)
    written: list[Path] = []
    for name, model in sample_models():
        image, _regions = render(model)
        path = directory / f"{name}.png"
        image.save(path)
        written.append(path)
    return written
