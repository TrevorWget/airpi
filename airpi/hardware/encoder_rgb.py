"""Pimoroni RGB Encoder Breakout.

The part is an incremental encoder (24 detents per turn) plus a PWM RGB LED,
both behind the Nuvoton MS51 IO expander at I2C 0x0F. Pins match Pimoroni's
rotary example: A=12, B=3, common=11, LED red=1, green=7, blue=2.

The breakout can report a press on some boards. AirPi does not use it. Every
on-device action is a detent. The hardware counter latches steps, so polling
``delta()`` a few times a second does not drop turns and does not need the
interrupt pin (which Breakout Garden Mini does not wire to a fixed GPIO).
"""

from __future__ import annotations

PIN_RED = 1
PIN_GREEN = 7
PIN_BLUE = 2
PIN_A = 12
PIN_B = 3
PIN_C = 11


class RGBEncoder:
    def __init__(self, bus: int, address: int = 0x0F):
        import ioexpander
        from ioexpander.encoder import Encoder

        self._io = ioexpander.IOE(i2c_addr=address, interrupt_pin=None, smbus_id=bus)
        self._encoder = Encoder(
            self._io,
            1,
            (PIN_A, PIN_B),
            common_pin=PIN_C,
            counts_per_rev=24,
            count_microsteps=False,
        )
        self._period = 255
        self._io.set_pwm_period(self._period)
        self._io.set_pwm_control(divider=2)
        # Common-cathode LED: invert so a higher duty is brighter.
        self._io.set_mode(PIN_RED, ioexpander.PWM, invert=True)
        self._io.set_mode(PIN_GREEN, ioexpander.PWM, invert=True)
        self._io.set_mode(PIN_BLUE, ioexpander.PWM, invert=True)
        self._last: tuple[int, int, int, int] | None = None
        self.color = (0, 0, 0)
        self.brightness = 0.0

    def poll(self) -> int:
        """Encoder counts since the previous poll. One detent is usually ±1."""
        return int(self._encoder.delta())

    def set_color(self, red: int, green: int, blue: int, brightness: float) -> None:
        """Set the LED.

        ``red/green/blue`` are the full-scale band colour (0–255). ``brightness``
        is 0–1 and changes the PWM period so the colour stays the same mix while
        the peak duty falls. That keeps a usable ramp at night instead of a
        handful of steps at the bottom of a 0–255 range.
        """
        brightness = max(0.0, min(1.0, float(brightness)))
        red = max(0, min(255, int(red)))
        green = max(0, min(255, int(green)))
        blue = max(0, min(255, int(blue)))
        if brightness <= 0 or (red, green, blue) == (0, 0, 0):
            period = 255
            values = (0, 0, 0)
        else:
            period = max(255, int(round(255 / brightness)))
            period = min(period, 65535)
            values = (red, green, blue)
        key = (values[0], values[1], values[2], period)
        if key == self._last:
            return
        if period != self._period:
            if period < self._period:
                self._write(0, 0, 0)
            self._io.set_pwm_period(period)
            self._period = period
        self._write(*values)
        self._last = key
        self.color = values
        self.brightness = 0.0 if values == (0, 0, 0) else brightness

    def _write(self, red: int, green: int, blue: int) -> None:
        # Load PWM registers once, on the last channel.
        self._io.output(PIN_RED, int(red), load=False)
        self._io.output(PIN_GREEN, int(green), load=False)
        self._io.output(PIN_BLUE, int(blue), load=True)

    def close(self) -> None:
        try:
            self.set_color(0, 0, 0, 0)
        except Exception:
            pass
        try:
            self._io._i2c_dev.close()
        except Exception:
            pass
