"""HTTP API and pages. No Node toolchain; the browser talks to these routes directly."""

from __future__ import annotations

import time
from datetime import datetime
from pathlib import Path

from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import HTMLResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles

from airpi import __version__
from airpi.bands import Bands
from airpi.config import ConfigError, public_config
from airpi.historyutil import PRESETS, choose_bucket
from airpi.nav import SCREEN_TITLES
from airpi.netinfo import format_uptime, primary_ipv4
from airpi.night import levels_at
from airpi.runtime import Runtime
from airpi.services import apply_settings, recalibrate, send_test_alert
from airpi.storage import csv_text
from airpi.units import c_to_f
from airpi.view import render_runtime

_ROOT = Path(__file__).resolve().parent
_TEMPLATES = _ROOT / "templates"
_STATIC = _ROOT / "static"


def create_app(runtime: Runtime) -> FastAPI:
    app = FastAPI(title="AirPi", version=__version__, docs_url="/docs")
    app.mount("/static", StaticFiles(directory=_STATIC), name="static")

    @app.get("/", response_class=HTMLResponse)
    def dashboard() -> HTMLResponse:
        return _html("dashboard.html")

    @app.get("/settings", response_class=HTMLResponse)
    def settings_page() -> HTMLResponse:
        return _html("settings.html")

    @app.get("/api/health")
    def health() -> dict:
        return {"ok": True, "version": __version__, "simulate": runtime.simulate}

    @app.get("/api/live")
    def live() -> dict:
        return _live_payload(runtime)

    @app.get("/api/history")
    def history(range: str = "24h", start: float | None = None, end: float | None = None) -> dict:
        start_i, end_i, label = _range(range, start, end)
        bucket = choose_bucket(end_i - start_i)
        points = runtime.store.history(start_i, end_i, bucket)
        return {
            "range": label,
            "start": start_i,
            "end": end_i,
            "bucket_s": bucket,
            "unit": runtime.config.units.temperature,
            "points": [
                {
                    "t": point.timestamp,
                    "co2": round(point.co2_ppm, 1),
                    "temp_c": round(point.temp_c, 2),
                    "temp_f": round(c_to_f(point.temp_c), 2),
                    "humidity": round(point.humidity_pct, 1),
                }
                for point in points
            ],
        }

    @app.get("/api/export.csv")
    def export_csv(start: float, end: float) -> Response:
        start_i, end_i, _label = _range("custom", start, end)
        body = csv_text(runtime.store.export_rows(start_i, end_i))
        stamp = datetime.fromtimestamp(start_i).strftime("%Y%m%d")
        return Response(
            content=body,
            media_type="text/csv; charset=utf-8",
            headers={"Content-Disposition": f'attachment; filename="airpi-{stamp}.csv"'},
        )

    @app.get("/api/settings")
    def get_settings() -> dict:
        return public_config(runtime.config)

    @app.post("/api/settings")
    async def post_settings(request: Request) -> JSONResponse:
        patch = await _json_object(request)
        try:
            payload = apply_settings(runtime, patch)
        except ConfigError as exc:
            return JSONResponse({"ok": False, "errors": exc.errors}, status_code=422)
        return JSONResponse(payload)

    @app.post("/api/alerts/test")
    def test_alert() -> JSONResponse:
        payload = send_test_alert(runtime)
        status = 200 if payload["ok"] else 400
        return JSONResponse(payload, status_code=status)

    @app.post("/api/sensor/recalibrate")
    async def frc(request: Request) -> JSONResponse:
        body = await _json_object(request)
        try:
            target = int(body.get("target_ppm", 0))
        except (TypeError, ValueError):
            return JSONResponse(
                {"ok": False, "errors": [{"field": "target_ppm", "message": "Target must be an integer ppm."}]},
                status_code=422,
            )
        try:
            payload = recalibrate(runtime, target, bool(body.get("confirm")))
        except ConfigError as exc:
            return JSONResponse({"ok": False, "errors": exc.errors}, status_code=422)
        return JSONResponse(payload)

    @app.post("/api/sim/turn")
    async def sim_turn(request: Request) -> JSONResponse:
        if not runtime.simulate:
            raise HTTPException(status_code=404, detail="The on-screen dial is only available in simulate mode.")
        body = await _json_object(request)
        try:
            steps = int(body.get("steps", 0))
        except (TypeError, ValueError):
            raise HTTPException(status_code=400, detail="steps must be an integer.") from None
        if steps == 0 or abs(steps) > 24:
            raise HTTPException(status_code=400, detail="steps must be between -24 and 24, excluding 0.")
        screen = runtime.nav.apply_detents(steps)
        return JSONResponse(
            {
                "ok": True,
                "screen": screen.value,
                "title": SCREEN_TITLES[screen],
                "index": runtime.nav.index,
                "count": runtime.nav.count,
            }
        )

    @app.get("/frame.png")
    def frame() -> Response:
        image = render_runtime(runtime)
        import io

        buffer = io.BytesIO()
        image.save(buffer, format="PNG")
        return Response(content=buffer.getvalue(), media_type="image/png", headers={"Cache-Control": "no-store"})

    return app


def _html(name: str) -> HTMLResponse:
    text = (_TEMPLATES / name).read_text(encoding="utf-8")
    return HTMLResponse(text, headers={"Cache-Control": "no-store"})


async def _json_object(request: Request) -> dict:
    try:
        body = await request.json()
    except Exception as exc:
        raise HTTPException(status_code=400, detail="Expected a JSON object.") from exc
    if not isinstance(body, dict):
        raise HTTPException(status_code=400, detail="Expected a JSON object.")
    return body


def _range(label: str, start: float | None, end: float | None) -> tuple[int, int, str]:
    if label in PRESETS and start is None and end is None:
        end_i = int(time.time()) + 1
        return end_i - PRESETS[label], end_i, label
    if start is None or end is None:
        raise HTTPException(status_code=400, detail="Provide start and end unix timestamps, or range=1h|6h|24h|7d.")
    start_i, end_i = int(start), int(end)
    if end_i <= start_i:
        raise HTTPException(status_code=400, detail="end must be after start.")
    if end_i - start_i > 400 * 86400:
        raise HTTPException(status_code=400, detail="Choose a range of 400 days or fewer.")
    return start_i, end_i, "custom" if label not in PRESETS else label


def _live_payload(runtime: Runtime) -> dict:
    config = runtime.config
    with runtime.lock:
        reading = runtime.latest
        error = runtime.last_error
    bands = Bands(config.bands.good_below_ppm, config.bands.moderate_below_ppm)
    now = time.time()
    age = None if reading is None else max(0.0, now - reading.timestamp)
    stale = bool(age is not None and age > max(20.0, config.sensor.interval_s * 3))
    ppm = None if reading is None else reading.co2_ppm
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
    address = primary_ipv4()
    screen = runtime.nav.screen
    return {
        "co2_ppm": ppm,
        "temp_c": None if reading is None else round(reading.temp_c, 2),
        "temp_f": None if reading is None else round(c_to_f(reading.temp_c), 2),
        "humidity_pct": None if reading is None else round(reading.humidity_pct, 1),
        "status": bands.classify(ppm),
        "status_label": bands.label(ppm),
        "unit": config.units.temperature,
        "timestamp": None if reading is None else reading.timestamp,
        "age_s": None if age is None else round(age, 1),
        "stale": stale,
        "warming_up": reading is None,
        "night": levels.active,
        "nightness": round(levels.nightness, 3),
        "lcd_brightness": round(levels.lcd, 3),
        "led_brightness": round(levels.led, 3),
        "ip": address,
        "url": f"http://{address}:{config.device.web_port}/",
        "uptime_s": round(time.monotonic() - runtime.started_mono, 1),
        "uptime": format_uptime(time.monotonic() - runtime.started_mono),
        "simulate": runtime.simulate,
        "screen": screen.value,
        "screen_title": SCREEN_TITLES[screen],
        "screen_index": runtime.nav.index,
        "screen_count": runtime.nav.count,
        "error": error,
        "bands": {
            "good_below_ppm": config.bands.good_below_ppm,
            "moderate_below_ppm": config.bands.moderate_below_ppm,
        },
        "device_name": config.device.name,
    }
