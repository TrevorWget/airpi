"""In-process stand-ins for the SCD41, the LCD, and the encoder.

The climate series is deterministic, so a chart drawn today connects to the
sample that was seeded for the previous week. Temperature offset is applied
the way the SCD41 does it: the reported temperature is the true temperature
minus the offset.
"""

from __future__ import annotations

import math
import threading
import time
from pathlib import Path

from PIL import Image

from airpi.hardware.base import Calibration, CalibrationError, Reading


def _bump(position: float, start: float, end: float) -> float:
    if position < start or position > end:
        return 0.0
    phase = (position - start) / (end - start)
    return math.sin(phase * math.pi)


def simulated_climate(timestamp: float) -> tuple[int, float, float]:
    """Plausible desk day: fresh overnight, a workday rise, one meeting spike."""
    day = (timestamp % 86400) / 86400.0
    co2 = 620.0
    co2 += 200.0 * _bump(day, 0.30, 0.78)
    co2 += 560.0 * _bump(day, 0.56, 0.70)
    co2 += 25.0 * math.sin(timestamp / 900.0)
    temp_c = 22.1 + 1.3 * _bump(day, 0.32, 0.82) + 0.15 * math.sin(timestamp / 4000.0)
    humidity = 37.0 + 8.0 * _bump(day, 0.30, 0.80)
    co2_ppm = int(round(min(2000.0, max(420.0, co2))))
    return co2_ppm, temp_c, min(100.0, max(0.0, humidity))


def seed_history(store, now: float, *, days: int = 7, step_s: int = 300) -> int:
    """Fill an empty database so the simulator's charts are not blank."""
    start = int(now) - int(days) * 86400
    end = int(now)
    rows = []
    for timestamp in range(start, end, step_s):
        co2, temp_c, humidity = simulated_climate(timestamp)
        rows.append((timestamp, co2, temp_c, humidity))
    store.add_many(rows)
    return len(rows)


class SimulatedSensor:
    def __init__(self, now=time.time):
        self.label = "Simulated SCD41"
        self._now = now
        self._cal = Calibration(0.0, 0, 0, False)
        self._running = False
        self._override: Reading | None = None
        self.persisted = False
        self.frc_targets: list[int] = []

    def start(self, calibration: Calibration) -> None:
        self._cal = calibration
        self._running = True

    def stop(self) -> None:
        self._running = False

    def set_reading(self, co2_ppm: int, temp_c: float, humidity_pct: float, timestamp: float | None = None) -> None:
        self._override = Reading(
            timestamp if timestamp is not None else self._now(),
            int(co2_ppm),
            float(temp_c),
            float(humidity_pct),
        )

    def clear_override(self) -> None:
        self._override = None

    def read(self) -> Reading | None:
        if not self._running:
            return None
        if self._override is not None:
            return self._override
        co2, temp_c, humidity = simulated_climate(self._now())
        return Reading(self._now(), co2, temp_c - self._cal.offset_c, humidity)

    def apply_calibration(self, calibration: Calibration, *, persist: bool) -> None:
        self._cal = calibration
        self.persisted = bool(persist)

    def forced_recalibrate(self, target_ppm: int) -> int:
        target = int(target_ppm)
        if not 400 <= target <= 2000:
            raise CalibrationError("Recalibration target must be between 400 and 2000 ppm.")
        self.frc_targets.append(target)
        return 0


class SimulatedDisplay:
    def __init__(self, snapshot_dir: Path | None = None):
        self.image: Image.Image | None = None
        self.brightness = 1.0
        self.snapshot_dir = snapshot_dir
        self.frames = 0

    def show(self, image: Image.Image) -> None:
        self.image = image.copy()
        self.frames += 1
        if self.snapshot_dir is not None:
            self.snapshot_dir.mkdir(parents=True, exist_ok=True)
            self.image.save(self.snapshot_dir / "latest.png")

    def set_brightness(self, level: float) -> None:
        self.brightness = max(0.0, min(1.0, float(level)))

    def close(self) -> None:
        self.set_brightness(0.0)


class SimulatedEncoder:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._pending = 0
        self.color = (0, 0, 0)
        self.brightness = 0.0

    def turn(self, counts: int) -> None:
        with self._lock:
            self._pending += int(counts)

    def poll(self) -> int:
        with self._lock:
            delta = self._pending
            self._pending = 0
            return delta

    def set_color(self, red: int, green: int, blue: int, brightness: float) -> None:
        gain = max(0.0, min(1.0, float(brightness)))
        self.color = (
            max(0, min(255, round(red * gain))),
            max(0, min(255, round(green * gain))),
            max(0, min(255, round(blue * gain))),
        )
        self.brightness = gain

    def close(self) -> None:
        self.set_color(0, 0, 0, 0)
