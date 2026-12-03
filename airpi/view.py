"""Build a panel frame from the running monitor."""

from __future__ import annotations

import time
from datetime import datetime

from PIL import Image

from airpi.bands import Bands
from airpi.historyutil import choose_bucket
from airpi.nav import TREND_WINDOWS, Screen
from airpi.netinfo import format_uptime, primary_ipv4
from airpi.night import levels_at
from airpi.render.model import FrameModel, InfoLine, SeriesPoint, StatLine
from airpi.render.screens import render
from airpi.runtime import Runtime
from airpi.units import c_to_f, format_temperature


def render_runtime(runtime: Runtime) -> Image.Image:
    image, _regions = render(build_model(runtime))
    return image


def build_model(runtime: Runtime) -> FrameModel:
    config = runtime.config
    now = datetime.now()
    with runtime.lock:
        reading = runtime.latest
        error = runtime.last_error
    bands = Bands(config.bands.good_below_ppm, config.bands.moderate_below_ppm)
    screen = runtime.nav.screen
    warming = reading is None
    stale = False
    if reading is not None:
        stale = (time.time() - reading.timestamp) > max(20.0, config.sensor.interval_s * 3)
    history: tuple[SeriesPoint, ...] = ()
    if screen in TREND_WINDOWS:
        window = TREND_WINDOWS[screen]
        end = int(time.time()) + 1
        points = runtime.store.history(end - window, end, choose_bucket(window))
        history = tuple(SeriesPoint(point.co2_ppm) for point in points)
    stats = _stats(runtime, reading) if screen is Screen.STATS else ()
    info = _info(runtime, error) if screen is Screen.INFO else ()
    return FrameModel(
        screen=screen,
        index=runtime.nav.index,
        total=runtime.nav.count,
        now=now,
        unit=config.units.temperature,
        reading=reading,
        stale=stale,
        warming=warming,
        bands=bands,
        history=history,
        stats=stats,
        info=info,
        error=error,
    )


def _stats(runtime: Runtime, reading) -> tuple[StatLine, ...]:
    config = runtime.config
    end = int(time.time()) + 1
    stats = runtime.store.stats(end - 86400, end)
    unit = config.units.temperature

    def ppm(value: float | None) -> str:
        return "—" if value is None else str(int(round(value)))

    def temp_number(value: float | None) -> str:
        if value is None:
            return "—"
        number = c_to_f(value) if unit == "F" else value
        return f"{number:.1f}"

    def hum(value: float | None) -> str:
        return "—" if value is None else f"{value:.0f}%"

    current_co2 = "—" if reading is None else str(reading.co2_ppm)
    current_temp = "—" if reading is None else format_temperature(reading.temp_c, unit)
    current_hum = "—" if reading is None else f"{reading.humidity_pct:.0f}%"
    return (
        StatLine("CO₂", current_co2, ppm(stats.co2_min), ppm(stats.co2_avg), ppm(stats.co2_max)),
        StatLine("TEMP", current_temp, temp_number(stats.temp_min), temp_number(stats.temp_avg), temp_number(stats.temp_max)),
        StatLine("HUMIDITY", current_hum, hum(stats.humidity_min), hum(stats.humidity_avg), hum(stats.humidity_max)),
    )


def _info(runtime: Runtime, error: str | None) -> tuple[InfoLine, ...]:
    config = runtime.config
    address = _ip(runtime)
    levels = _levels(runtime)
    window = f"{config.night.start}–{config.night.end}"
    if not config.night.enabled:
        night = "Off"
    elif levels.active:
        night = f"On · {window}"
    else:
        night = f"Day · {window}"
    sensor = getattr(runtime.sensor, "label", "SCD41")
    if error:
        sensor = error
    return (
        InfoLine("LAN", "localhost" if address == "127.0.0.1" else address),
        InfoLine("WEB", f"{'localhost' if address == '127.0.0.1' else address}:{config.device.web_port}"),
        InfoLine("UP", format_uptime(time.monotonic() - runtime.started_mono)),
        InfoLine("NIGHT", night),
        InfoLine("LIGHT", f"LCD {round(levels.lcd * 100)}% · LED {round(levels.led * 100)}%"),
        InfoLine("SENSOR", sensor, accent=bool(error)),
    )


def _levels(runtime: Runtime):
    config = runtime.config
    return levels_at(
        datetime.now(),
        enabled=config.night.enabled,
        start=config.night.start,
        end=config.night.end,
        fade_minutes=config.night.fade_minutes,
        day_lcd=config.display.brightness,
        day_led=config.encoder.led_brightness,
        night_lcd=config.night.lcd_brightness,
        night_led=config.night.led_brightness,
    )


def _ip(runtime: Runtime) -> str:
    cached_at, address = runtime.ip_cache
    now = time.monotonic()
    if address and now - cached_at < 30:
        return address
    address = primary_ipv4()
    runtime.ip_cache = (now, address)
    return address
