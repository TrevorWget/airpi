"""Run the sensor, the panel, and the web UI in one process."""

from __future__ import annotations

import logging
import signal
import threading
import time
from datetime import datetime
from pathlib import Path

from airpi.alerts import AlertCenter
from airpi.bands import BAND_RGB, Bands
from airpi.config import Config, storage_file
from airpi.hardware import open_peripherals
from airpi.hardware.simulate import seed_history
from airpi.mqtt_ha import MqttBridge
from airpi.nav import Navigator
from airpi.netinfo import primary_ipv4
from airpi.night import levels_at
from airpi.runtime import Runtime
from airpi.services import calibration_of
from airpi.storage import Store
from airpi.view import render_runtime

log = logging.getLogger(__name__)


def build_runtime(config: Config, *, simulate: bool, config_path: Path | None) -> Runtime:
    store = Store(storage_file(config))
    sensor, display, encoder = open_peripherals(config, simulate)
    alerts = AlertCenter(config.alerts)
    alerts.configure(config.alerts, config.units.temperature)
    return Runtime(
        config=config,
        config_path=config_path,
        store=store,
        sensor=sensor,
        display=display,
        encoder=encoder,
        nav=Navigator(config.encoder.counts_per_step, config.encoder.invert),
        alerts=alerts,
        mqtt=MqttBridge(config),
        simulate=simulate,
        started_mono=time.monotonic(),
    )


def run(runtime: Runtime, *, seed_demo: bool = False) -> None:
    if seed_demo and runtime.store.count() == 0:
        count = seed_history(runtime.store, time.time())
        log.info("Seeded %s simulated readings", count)
    runtime.sensor.start(calibration_of(runtime.config))  # type: ignore[attr-defined]
    runtime.mqtt.start()
    server = _start_web(runtime)
    _install_signals(runtime)
    try:
        runtime.store.maintain(
            now=time.time(),
            raw_retention_days=runtime.config.storage.raw_retention_days,
            rollup_retention_days=runtime.config.storage.rollup_retention_days,
        )
    except Exception:
        log.exception("History maintenance failed")
    worker = threading.Thread(target=_sensor_loop, args=(runtime,), name="airpi-sensor")
    worker.start()
    try:
        _display_loop(runtime)
    finally:
        runtime.stop.set()
        worker.join(timeout=6)
        runtime.mqtt.stop()
        try:
            runtime.sensor.stop()  # type: ignore[attr-defined]
        except Exception:
            log.exception("Sensor stop failed")
        _blank(runtime)
        runtime.store.close()
        if server is not None:
            server.should_exit = True


def _sensor_loop(runtime: Runtime) -> None:
    next_maintain = time.monotonic() + 3600
    while not runtime.stop.is_set():
        started = time.monotonic()
        config = runtime.config
        reading = None
        try:
            reading = runtime.sensor.read()  # type: ignore[attr-defined]
        except Exception as exc:
            log.warning("Sensor read failed: %s", exc)
            with runtime.lock:
                runtime.last_error = str(exc)
        if reading is not None:
            try:
                runtime.store.add(reading.timestamp, reading.co2_ppm, reading.temp_c, reading.humidity_pct)
            except Exception:
                log.exception("Could not store reading")
            with runtime.lock:
                runtime.latest = reading
                runtime.last_error = None
            bands = Bands(config.bands.good_below_ppm, config.bands.moderate_below_ppm)
            status = bands.classify(reading.co2_ppm)
            runtime.alerts.on_reading(
                co2_ppm=reading.co2_ppm,
                temp_c=reading.temp_c,
                humidity_pct=reading.humidity_pct,
                status=status,
                timestamp=reading.timestamp,
            )
            runtime.mqtt.publish_reading(
                co2_ppm=reading.co2_ppm,
                temp_c=reading.temp_c,
                humidity_pct=reading.humidity_pct,
                status=status,
            )
        if time.monotonic() >= next_maintain:
            try:
                runtime.store.maintain(
                    now=time.time(),
                    raw_retention_days=runtime.config.storage.raw_retention_days,
                    rollup_retention_days=runtime.config.storage.rollup_retention_days,
                )
            except Exception:
                log.exception("History maintenance failed")
            next_maintain = time.monotonic() + 3600
        pause = max(0.2, config.sensor.interval_s - (time.monotonic() - started))
        if runtime.stop.wait(pause):
            return


def _display_loop(runtime: Runtime) -> None:
    last_draw = 0.0
    while not runtime.stop.is_set():
        try:
            delta = runtime.encoder.poll()  # type: ignore[attr-defined]
        except Exception:
            log.exception("Encoder read failed")
            delta = 0
        if delta:
            runtime.nav.apply_counts(delta)
        _apply_lights(runtime)
        if delta or time.monotonic() - last_draw >= 1.0:
            try:
                runtime.display.show(render_runtime(runtime))  # type: ignore[attr-defined]
            except Exception:
                log.exception("Display update failed")
            last_draw = time.monotonic()
        if runtime.stop.wait(0.05):
            return


def _apply_lights(runtime: Runtime) -> None:
    config = runtime.config
    levels = levels_at(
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
    with runtime.lock:
        reading = runtime.latest
    ppm = None if reading is None else reading.co2_ppm
    band = Bands(config.bands.good_below_ppm, config.bands.moderate_below_ppm).classify(ppm)
    red, green, blue = BAND_RGB[band]
    try:
        runtime.display.set_brightness(levels.lcd)  # type: ignore[attr-defined]
        runtime.encoder.set_color(red, green, blue, levels.led)  # type: ignore[attr-defined]
    except Exception:
        log.exception("Could not update brightness")


def _blank(runtime: Runtime) -> None:
    try:
        runtime.display.set_brightness(0)  # type: ignore[attr-defined]
        runtime.encoder.set_color(0, 0, 0, 0)  # type: ignore[attr-defined]
        runtime.display.close()  # type: ignore[attr-defined]
        runtime.encoder.close()  # type: ignore[attr-defined]
    except Exception:
        log.exception("Shutdown of the panel failed")


def _install_signals(runtime: Runtime) -> None:
    def handle(signum, _frame) -> None:
        log.info("Signal %s, shutting down", signum)
        runtime.stop.set()

    signal.signal(signal.SIGTERM, handle)
    signal.signal(signal.SIGINT, handle)


def _start_web(runtime: Runtime):
    import uvicorn

    from airpi.web.api import create_app

    host = runtime.config.device.web_host
    port = runtime.config.device.web_port
    config = uvicorn.Config(
        create_app(runtime),
        host=host,
        port=port,
        log_level="info",
        access_log=False,
    )
    server = uvicorn.Server(config)
    # The panel loop owns SIGINT/SIGTERM. Uvicorn must not replace them.
    server.install_signal_handlers = lambda: None  # type: ignore[method-assign]
    threading.Thread(target=server.run, name="airpi-web", daemon=True).start()
    shown = primary_ipv4() if host in {"0.0.0.0", "::"} else host
    log.info("Web UI at http://%s:%s/", shown, port)
    return server
