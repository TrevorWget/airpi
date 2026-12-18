"""CI and laptops have no SPI, GPIO, or I2C drivers."""

import builtins
import sys

import pytest
from PIL import Image

from airpi.config import default_config
from airpi.hardware import open_peripherals
from airpi.services import calibration_of

_PI_MODULES = frozenset(
    {"st7789", "spidev", "RPi", "RPi.GPIO", "smbus2", "ioexpander", "gpiod", "gpiodevice"}
)


def test_simulate_runs_without_pi_libraries():
    before = set(sys.modules)
    sensor, display, encoder = open_peripherals(default_config(), simulate=True)
    loaded = set(sys.modules) - before
    assert loaded.isdisjoint(_PI_MODULES)

    sensor.start(calibration_of(default_config()))
    reading = sensor.read()
    assert reading is not None
    assert reading.co2_ppm > 0

    display.show(Image.new("RGB", (240, 240), (0, 0, 0)))
    assert display.image is not None
    assert display.image.size == (240, 240)
    display.set_brightness(0.25)
    assert display.brightness == 0.25

    encoder.turn(2)
    assert encoder.poll() == 2
    encoder.set_color(52, 211, 153, 1)
    assert encoder.color == (52, 211, 153)


def test_missing_hardware_libraries_exit_cleanly(monkeypatch):
    real_import = builtins.__import__

    def guarded(name, globals=None, locals=None, fromlist=(), level=0):
        root = name.split(".", 1)[0]
        if root in {"st7789", "smbus2", "ioexpander", "spidev", "RPi"}:
            raise ImportError(f"No module named {name!r}")
        return real_import(name, globals, locals, fromlist, level)

    monkeypatch.setattr(builtins, "__import__", guarded)
    with pytest.raises(SystemExit, match="Hardware libraries are not installed") as caught:
        open_peripherals(default_config(), simulate=False)
    assert "smbus2" in str(caught.value)
