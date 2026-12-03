from dataclasses import replace
from pathlib import Path

import pytest

from airpi.config import ConfigError, default_config, load_config, merge_config, save_config, validate


def test_round_trip(tmp_path: Path):
    path = tmp_path / "config.toml"
    save_config(path, default_config())
    assert load_config(path) == default_config()


def test_partial_merge_keeps_the_rest():
    merged = merge_config(default_config(), {"units": {"temperature": "C"}})
    assert merged.units.temperature == "C"
    assert merged.device.name == "AirPi"
    assert merged.bands.good_below_ppm == 800


def test_bad_type_is_rejected():
    with pytest.raises(ConfigError) as caught:
        merge_config(default_config(), {"bands": {"good_below_ppm": "high"}})
    assert caught.value.errors[0]["field"] == "bands.good_below_ppm"


def test_band_order_and_equal_night_window_fail():
    base = default_config()
    swapped = replace(base, bands=replace(base.bands, good_below_ppm=1200, moderate_below_ppm=800))
    same_night = replace(base, night=replace(base.night, start="08:00", end="08:00"))
    assert any(item["field"].startswith("bands") for item in validate(swapped))
    assert any(item["field"] == "night.end" for item in validate(same_night))


def test_device_id_is_sanitised(tmp_path: Path):
    path = tmp_path / "config.toml"
    messy = replace(default_config(), device=replace(default_config().device, id="Desk Monitor"))
    save_config(path, messy)
    loaded = load_config(path)
    assert loaded.device.id == "desk_monitor"
