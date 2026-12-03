import io
from dataclasses import replace

from fastapi.testclient import TestClient
from PIL import Image

from airpi.app import build_runtime
from airpi.config import default_config, load_config, save_config
from airpi.hardware.base import Reading
from airpi.services import calibration_of
from airpi.web.api import create_app


def make_client(tmp_path):
    config = replace(default_config(), storage=replace(default_config().storage, path=str(tmp_path / "readings.sqlite")))
    path = tmp_path / "config.toml"
    save_config(path, config)
    runtime = build_runtime(config, simulate=True, config_path=path)
    runtime.sensor.start(calibration_of(config))
    return TestClient(create_app(runtime)), runtime, path


def test_pages_live_history_csv_and_frame(tmp_path):
    client, runtime, _path = make_client(tmp_path)
    page = client.get("/")
    assert page.status_code == 200
    assert "Carbon dioxide" in page.text
    assert "Download CSV" in page.text
    settings = client.get("/settings")
    assert settings.status_code == 200
    assert "Forced recalibration" in settings.text
    assert "Home Assistant" in settings.text

    live = client.get("/api/live")
    assert live.status_code == 200
    body = live.json()
    assert body["warming_up"] is True
    assert body["simulate"] is True
    assert body["unit"] == "F"
    assert body["co2_ppm"] is None

    runtime.store.add_many([(1_700_000_000, 700, 20.0, 40.0), (1_700_000_120, 900, 22.0, 42.0)])
    runtime.latest = Reading(1_700_000_120, 900, 22.0, 42.0)
    live = client.get("/api/live").json()
    assert live["co2_ppm"] == 900
    assert live["status"] == "moderate"
    assert live["temp_f"] == 71.6

    history = client.get("/api/history", params={"start": 1_700_000_000, "end": 1_700_000_200})
    assert history.status_code == 200
    assert len(history.json()["points"]) == 2
    assert client.get("/api/history", params={"range": "7d"}).status_code == 200
    missing = client.get("/api/history", params={"range": "custom"})
    assert missing.status_code == 400

    exported = client.get("/api/export.csv", params={"start": 1_700_000_000, "end": 1_700_000_200})
    assert exported.status_code == 200
    assert "text/csv" in exported.headers["content-type"]
    assert "co2_ppm" in exported.text
    assert "900" in exported.text
    assert exported.headers["content-disposition"].startswith("attachment;")

    frame = client.get("/frame.png")
    assert frame.status_code == 200
    image = Image.open(io.BytesIO(frame.content))
    assert image.size == (240, 240)

    health = client.get("/api/health")
    assert health.json()["ok"] is True


def test_settings_update_calibration_and_validation(tmp_path):
    client, runtime, path = make_client(tmp_path)
    saved = client.post("/api/settings", json={"units": {"temperature": "c"}, "sensor": {"temperature_offset_c": 2.5}})
    assert saved.status_code == 200
    payload = saved.json()
    assert payload["ok"] is True
    assert payload["config"]["units"]["temperature"] == "C"
    assert runtime.sensor._cal.offset_c == 2.5
    assert runtime.sensor.persisted is True
    assert load_config(path).units.temperature == "C"
    assert client.get("/api/settings").json()["sensor"]["temperature_offset_c"] == 2.5

    rejected = client.post(
        "/api/settings",
        json={"bands": {"good_below_ppm": 1500, "moderate_below_ppm": 800}},
    )
    assert rejected.status_code == 422
    assert rejected.json()["errors"]


def test_recalibrate_requires_confirmation_and_test_alert(tmp_path):
    client, runtime, _path = make_client(tmp_path)
    blocked = client.post("/api/sensor/recalibrate", json={"target_ppm": 420, "confirm": False})
    assert blocked.status_code == 422
    allowed = client.post("/api/sensor/recalibrate", json={"target_ppm": 420, "confirm": True})
    assert allowed.status_code == 200
    assert allowed.json()["correction"] == 0
    assert runtime.sensor.frc_targets == [420]

    quiet = client.post("/api/alerts/test")
    assert quiet.status_code == 400

    sent = []

    def post(url, body, headers):
        sent.append((url, body, headers))

    runtime.alerts._post = post
    enabled = client.post(
        "/api/settings",
        json={"alerts": {"webhook": {"enabled": True, "url": "https://hooks.example/airpi"}}},
    )
    assert enabled.status_code == 200
    tested = client.post("/api/alerts/test")
    assert tested.status_code == 200
    assert tested.json()["ok"] is True
    assert sent[0][0] == "https://hooks.example/airpi"
    assert b'"event": "test"' in sent[0][1] or b'"event":"test"' in sent[0][1]


def test_simulator_dial_moves_the_screen(tmp_path):
    client, runtime, _path = make_client(tmp_path)
    turned = client.post("/api/sim/turn", json={"steps": 1})
    assert turned.status_code == 200
    assert turned.json()["screen"] == "trend_1h"
    assert runtime.nav.screen.value == "trend_1h"
    client.post("/api/sim/turn", json={"steps": -1})
    assert runtime.nav.screen.value == "live"
    assert client.post("/api/sim/turn", json={"steps": 0}).status_code == 400
