from datetime import datetime, time

import pytest

from airpi.night import is_night, levels_at, nightness, parse_hhmm


def at(hour: int, minute: int, second: int = 0) -> datetime:
    return datetime(2026, 6, 1, hour, minute, second)


def test_same_day_window_boundaries():
    start, end = time(9, 0), time(17, 0)
    assert is_night(at(8, 59), start, end) is False
    assert is_night(at(9, 0), start, end) is True
    assert is_night(at(16, 59), start, end) is True
    assert is_night(at(17, 0), start, end) is False


def test_overnight_window_boundaries():
    start, end = time(22, 0), time(7, 0)
    assert is_night(at(21, 59), start, end) is False
    assert is_night(at(22, 0), start, end) is True
    assert is_night(at(23, 30), start, end) is True
    assert is_night(at(0, 0), start, end) is True
    assert is_night(at(6, 59), start, end) is True
    assert is_night(at(7, 0), start, end) is False
    assert is_night(at(12, 0), start, end) is False


def test_fade_ramps_inside_an_overnight_window():
    start, end = time(22, 0), time(7, 0)
    assert nightness(at(22, 0), start, end, 15) == 0
    assert nightness(at(22, 7, 30), start, end, 15) == pytest.approx(0.5)
    assert nightness(at(22, 15), start, end, 15) == pytest.approx(1)
    assert nightness(at(3, 0), start, end, 15) == 1
    assert nightness(at(6, 45), start, end, 15) == pytest.approx(1)
    assert nightness(at(6, 52, 30), start, end, 15) == pytest.approx(0.5)
    assert nightness(at(7, 0), start, end, 15) == 0
    assert nightness(at(12, 0), start, end, 15) == 0
    assert nightness(at(23, 0), start, end, 0) == 1


def test_short_window_caps_the_fade():
    start, end = time(10, 0), time(10, 10)
    assert nightness(at(10, 2, 30), start, end, 15) == pytest.approx(0.5)
    assert nightness(at(10, 5), start, end, 15) == pytest.approx(1)
    assert nightness(at(10, 10), start, end, 15) == 0


def test_levels_mix_day_and_night_brightness():
    night = levels_at(
        at(3, 0),
        enabled=True,
        start="22:00",
        end="07:00",
        fade_minutes=15,
        day_lcd=1.0,
        day_led=0.4,
        night_lcd=0.0,
        night_led=0.0,
    )
    assert night.active is True
    assert night.lcd == 0
    assert night.led == 0
    day = levels_at(
        at(12, 0),
        enabled=False,
        start="22:00",
        end="07:00",
        fade_minutes=15,
        day_lcd=0.9,
        day_led=0.4,
        night_lcd=0.0,
        night_led=0.0,
    )
    assert day.active is False
    assert day.lcd == pytest.approx(0.9)
    assert day.led == pytest.approx(0.4)


def test_parse_accepts_html_time_with_seconds():
    assert parse_hhmm("22:00") == time(22, 0)
    assert parse_hhmm("07:05:09") == time(7, 5, 9)
    with pytest.raises(ValueError):
        parse_hhmm("24:00")
    with pytest.raises(ValueError):
        parse_hhmm("noon")
