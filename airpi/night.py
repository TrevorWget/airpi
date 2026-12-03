"""Night schedule.

``start`` is inclusive and ``end`` is exclusive, in local time. A window that
crosses midnight (22:00–07:00) is the usual desk case. Brightness eases from
the daytime level to the night level over the first ``fade_minutes`` of the
window, and back over the last ``fade_minutes``. The ramp stays inside the
window, so the panel is still at the day brightness at the scheduled start
and reaches full night only after the fade.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, time

_DAY = 24 * 60 * 60


@dataclass(frozen=True)
class NightLevels:
    active: bool
    nightness: float
    lcd: float
    led: float

    @property
    def label(self) -> str:
        if self.nightness >= 0.999:
            return "Night"
        if self.nightness <= 0.001:
            return "Day"
        return "Fading"


def parse_hhmm(value: str) -> time:
    """Accept ``HH:MM`` or ``HH:MM:SS`` from the config file or an HTML time input."""
    text = value.strip()
    parts = text.split(":")
    if len(parts) not in (2, 3) or not all(part.isdigit() for part in parts):
        raise ValueError(f"Invalid time {value!r}")
    if len(parts[1]) != 2 or (len(parts) == 3 and len(parts[2]) != 2):
        raise ValueError(f"Invalid time {value!r}")
    hour = int(parts[0])
    minute = int(parts[1])
    second = int(parts[2]) if len(parts) == 3 else 0
    if hour > 23 or minute > 59 or second > 59:
        raise ValueError(f"Invalid time {value!r}")
    return time(hour, minute, second)


def _seconds(value: time) -> int:
    return value.hour * 3600 + value.minute * 60 + value.second


def _now_seconds(now: datetime) -> int:
    return now.hour * 3600 + now.minute * 60 + now.second


def window_position(now: datetime, start: time, end: time) -> tuple[bool, int, int]:
    """Return (inside, elapsed_seconds, length_seconds).

    ``inside`` uses a half-open interval: start inclusive, end exclusive.
    """
    now_s = _now_seconds(now)
    start_s = _seconds(start)
    end_s = _seconds(end)
    if start_s == end_s:
        return False, 0, 0
    if start_s < end_s:
        length = end_s - start_s
        if start_s <= now_s < end_s:
            return True, now_s - start_s, length
        return False, 0, length
    length = _DAY - start_s + end_s
    if now_s >= start_s:
        return True, now_s - start_s, length
    if now_s < end_s:
        return True, _DAY - start_s + now_s, length
    return False, 0, length


def is_night(now: datetime, start: time, end: time) -> bool:
    inside, _, _ = window_position(now, start, end)
    return inside


def nightness(now: datetime, start: time, end: time, fade_minutes: float) -> float:
    """0 is full day, 1 is full night."""
    inside, elapsed, length = window_position(now, start, end)
    if not inside or length <= 0:
        return 0.0
    fade = max(0.0, float(fade_minutes)) * 60.0
    if fade <= 0:
        return 1.0
    if fade * 2 > length:
        fade = length / 2.0
    if elapsed < fade:
        return elapsed / fade
    if elapsed > length - fade:
        return max(0.0, (length - elapsed) / fade)
    return 1.0


def mix(day: float, night_level: float, amount: float) -> float:
    amount = max(0.0, min(1.0, amount))
    return day + (night_level - day) * amount


def levels_at(
    now: datetime,
    *,
    enabled: bool,
    start: str,
    end: str,
    fade_minutes: float,
    day_lcd: float,
    day_led: float,
    night_lcd: float,
    night_led: float,
) -> NightLevels:
    if not enabled:
        return NightLevels(active=False, nightness=0.0, lcd=_clamp(day_lcd), led=_clamp(day_led))
    start_t = parse_hhmm(start)
    end_t = parse_hhmm(end)
    amount = nightness(now, start_t, end_t, fade_minutes)
    active, _, _ = window_position(now, start_t, end_t)
    return NightLevels(
        active=active,
        nightness=amount,
        lcd=_clamp(mix(day_lcd, night_lcd, amount)),
        led=_clamp(mix(day_led, night_led, amount)),
    )


def _clamp(value: float) -> float:
    return max(0.0, min(1.0, float(value)))
