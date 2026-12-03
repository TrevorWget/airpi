"""Settings changes and simulator input. Safe to call from the web thread."""

from __future__ import annotations

import time

from airpi.bands import Bands
from airpi.config import Config, ConfigError, ensure_valid, merge_config, public_config, save_config
from airpi.hardware.base import Calibration, CalibrationError
from airpi.runtime import Runtime


def calibration_of(config: Config) -> Calibration:
    sensor = config.sensor
    return Calibration(
        offset_c=sensor.temperature_offset_c,
        altitude_m=sensor.altitude_m,
        pressure_hpa=sensor.pressure_hpa,
        asc_enabled=sensor.asc_enabled,
    )


def apply_settings(runtime: Runtime, patch: dict) -> dict:
    if runtime.config_path is None:
        raise ConfigError([{"field": "config", "message": "Start AirPi with a config file before saving."}])
    updated = ensure_valid(merge_config(runtime.config, patch))
    previous = runtime.config
    save_config(runtime.config_path, updated)
    with runtime.lock:
        runtime.config = updated
    warnings = _side_effects(runtime, previous, updated)
    return {"ok": True, "config": public_config(updated), "warnings": warnings}


def send_test_alert(runtime: Runtime) -> dict:
    with runtime.lock:
        reading = runtime.latest
        config = runtime.config
    bands = Bands(config.bands.good_below_ppm, config.bands.moderate_below_ppm)
    if reading is None:
        status = "unknown"
        co2 = temp = humidity = None
        timestamp = time.time()
    else:
        status = bands.classify(reading.co2_ppm)
        co2, temp, humidity = reading.co2_ppm, reading.temp_c, reading.humidity_pct
        timestamp = reading.timestamp
    results = runtime.alerts.send_test(
        co2_ppm=co2,
        temp_c=temp,
        humidity_pct=humidity,
        status=status,
        timestamp=timestamp,
    )
    return {"ok": any(item.get("ok") for item in results), "results": results}


def recalibrate(runtime: Runtime, target_ppm: int, confirm: bool) -> dict:
    if not confirm:
        raise ConfigError(
            [
                {
                    "field": "confirm",
                    "message": (
                        "Forced recalibration overwrites the sensor's CO₂ offset. "
                        "Do it only after the SCD41 has sat in steady, known air for at least 3 minutes."
                    ),
                }
            ]
        )
    try:
        correction = runtime.sensor.forced_recalibrate(int(target_ppm))  # type: ignore[attr-defined]
    except CalibrationError as exc:
        raise ConfigError([{"field": "target_ppm", "message": str(exc)}]) from exc
    return {"ok": True, "correction": int(correction), "target_ppm": int(target_ppm), "simulated": runtime.simulate}


def _side_effects(runtime: Runtime, previous: Config, updated: Config) -> list[str]:
    warnings: list[str] = []
    runtime.nav.configure(updated.encoder.counts_per_step, updated.encoder.invert)
    runtime.alerts.configure(updated.alerts, updated.units.temperature)
    runtime.mqtt.apply_config(updated)
    if _calibration_changed(previous, updated):
        try:
            runtime.sensor.apply_calibration(calibration_of(updated), persist=True)  # type: ignore[attr-defined]
        except Exception as exc:
            warnings.append(f"Saved, but the sensor rejected the calibration: {exc}")
    if _display_restart(previous, updated):
        warnings.append("Display rotation, offsets, and the web address apply after a restart.")
    return warnings


def _calibration_changed(previous: Config, updated: Config) -> bool:
    return calibration_of(previous) != calibration_of(updated)


def _display_restart(previous: Config, updated: Config) -> bool:
    display_changed = previous.display != updated.display and (
        previous.display.rotation != updated.display.rotation
        or previous.display.offset_left != updated.display.offset_left
        or previous.display.offset_top != updated.display.offset_top
        or previous.display.invert != updated.display.invert
        or previous.display.cs != updated.display.cs
        or previous.display.dc != updated.display.dc
        or previous.display.spi_port != updated.display.spi_port
        or previous.display.backlight_pin != updated.display.backlight_pin
        or previous.display.spi_speed_hz != updated.display.spi_speed_hz
    )
    address_changed = (
        previous.device.web_host != updated.device.web_host or previous.device.web_port != updated.device.web_port
    )
    return display_changed or address_changed

