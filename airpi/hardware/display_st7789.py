"""Pimoroni ST7789 panel on the Breakout Garden Mini SPI slot.

The library owns chip-select, clock, MOSI, and D/C. The backlight pin is left
unclaimed there so AirPi can PWM it. Default wiring matches the 1.54\" square
breakout in the Mini's only SPI slot: SPI port 0, chip-select 1 (BCM 7),
D/C BCM 9, backlight BCM 19.
"""

from __future__ import annotations

from PIL import Image

from airpi.hardware.backlight import Backlight


class ST7789Display:
    def __init__(
        self,
        *,
        port: int,
        cs: int,
        dc: int,
        backlight_pin: int,
        rotation: int,
        spi_speed_hz: int,
        offset_left: int,
        offset_top: int,
        invert: bool,
    ):
        import st7789

        self._display = st7789.ST7789(
            port=port,
            cs=cs,
            dc=dc,
            backlight=None,
            width=240,
            height=240,
            rotation=rotation,
            invert=invert,
            spi_speed_hz=spi_speed_hz,
            offset_left=offset_left,
            offset_top=offset_top,
        )
        self._backlight = Backlight(backlight_pin)
        self.image: Image.Image | None = None

    def show(self, image: Image.Image) -> None:
        frame = image.convert("RGB") if image.mode != "RGB" else image
        self._display.display(frame)
        self.image = frame

    def set_brightness(self, level: float) -> None:
        self._backlight.set(level)

    def close(self) -> None:
        self._backlight.close()
