"""Shared sensor types. No hardware imports."""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Reading:
    timestamp: float
    co2_ppm: int
    temp_c: float
    humidity_pct: float


@dataclass(frozen=True)
class Calibration:
    offset_c: float
    altitude_m: int
    pressure_hpa: int
    asc_enabled: bool


class SensorError(Exception):
    """The sensor could not be read or a bus transaction failed."""


class CalibrationError(SensorError):
    """A calibration command was rejected or is not allowed yet."""
