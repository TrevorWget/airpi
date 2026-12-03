"""ST7789 backlight.

BCM 19 is PWM1 on the Pi Zero 2 W. The installer enables
``dtoverlay=pwm,pin=19,func=2`` so brightness is a hardware duty cycle and
does not cost CPU. If that overlay is not active yet, the pin is switched
fully on or off instead: night mode still turns the panel off when the
requested level is near zero.
"""

from __future__ import annotations

import time
from pathlib import Path


def duty_ns(level: float, period_ns: int) -> int:
    level = max(0.0, min(1.0, float(level)))
    return int(round(level * int(period_ns)))


class SysfsBacklight:
    def __init__(self, chip: Path, channel: int = 0, period_ns: int = 1_000_000):
        self.chip = Path(chip)
        self.channel = channel
        self.period_ns = int(period_ns)
        self.pwm = self.chip / f"pwm{channel}"
        if not self.pwm.exists():
            (self.chip / "export").write_text(str(channel))
            for _ in range(20):
                if self.pwm.exists():
                    break
                time.sleep(0.05)
        if not (self.pwm / "period").exists():
            raise OSError(f"PWM channel {channel} did not appear in {self.chip}")
        duty_path = self.pwm / "duty_cycle"
        period_path = self.pwm / "period"
        try:
            current = int(duty_path.read_text().strip() or "0")
        except (OSError, ValueError):
            current = 0
        if current > self.period_ns:
            duty_path.write_text("0")
        period_path.write_text(str(self.period_ns))
        duty_path.write_text("0")
        (self.pwm / "enable").write_text("1")

    def set(self, level: float) -> None:
        (self.pwm / "duty_cycle").write_text(str(duty_ns(level, self.period_ns)))

    def close(self) -> None:
        try:
            self.set(0.0)
        except OSError:
            pass


class GpioSwitchBacklight:
    """On/off fallback using the same gpiod helper the ST7789 driver uses."""

    def __init__(self, pin: int):
        import gpiodevice
        from gpiod.line import Direction, LineSettings, Value

        settings = LineSettings(direction=Direction.OUTPUT, output_value=Value.INACTIVE)
        self._pin = gpiodevice.get_pin(pin, "airpi-backlight", settings)
        self._value = Value
        self._on: bool | None = None

    def set(self, level: float) -> None:
        on = float(level) >= 0.05
        if on == self._on:
            return
        lines, offset = self._pin
        lines.set_value(offset, self._value.ACTIVE if on else self._value.INACTIVE)
        self._on = on

    def close(self) -> None:
        try:
            self.set(0.0)
        except OSError:
            pass


class NullBacklight:
    def __init__(self) -> None:
        self.level = 1.0

    def set(self, level: float) -> None:
        self.level = max(0.0, min(1.0, float(level)))

    def close(self) -> None:
        self.set(0.0)


def open_sysfs_backlight(root: Path | None = None) -> SysfsBacklight | None:
    base = Path(root) if root is not None else Path("/sys/class/pwm")
    if not base.exists():
        return None
    for chip in sorted(path for path in base.glob("pwmchip*") if path.is_dir()):
        try:
            return SysfsBacklight(chip)
        except OSError:
            continue
    return None


class Backlight:
    """Quantised brightness. Repeated calls with the same level do not touch the pin."""

    def __init__(self, pin: int):
        self._level: float | None = None
        try:
            impl = open_sysfs_backlight()
        except OSError:
            impl = None
        if impl is None:
            try:
                impl = GpioSwitchBacklight(pin)
            except Exception:
                impl = NullBacklight()
        self._impl = impl

    @property
    def smooth(self) -> bool:
        return isinstance(self._impl, SysfsBacklight)

    def set(self, level: float) -> None:
        level = max(0.0, min(1.0, float(level)))
        if self._level is not None and abs(self._level - level) < 0.01:
            return
        self._impl.set(level)
        self._level = level

    def close(self) -> None:
        self._impl.close()
        self._level = None
