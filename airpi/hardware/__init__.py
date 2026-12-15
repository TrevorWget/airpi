"""Hardware access. Importing this package does not touch GPIO, I2C, or SPI."""

from airpi.hardware.base import Calibration, CalibrationError, Reading, SensorError

__all__ = ["Calibration", "CalibrationError", "Reading", "SensorError", "open_peripherals"]


def open_peripherals(config, simulate: bool):
    """Open the sensor, display, and encoder.

    ``simulate`` returns in-process fakes and does not import the Pi libraries.
    """
    if simulate:
        from airpi.hardware.simulate import SimulatedDisplay, SimulatedEncoder, SimulatedSensor

        return SimulatedSensor(), SimulatedDisplay(), SimulatedEncoder()

    try:
        from airpi.hardware.display_st7789 import ST7789Display
        from airpi.hardware.encoder_rgb import RGBEncoder
        from airpi.hardware.scd41 import SCD41, Smbus2I2C

        # st7789, smbus2, and ioexpander are imported inside these constructors.
        sensor = SCD41(Smbus2I2C(config.sensor.i2c_bus), address=config.sensor.address)
        display = ST7789Display(
            port=config.display.spi_port,
            cs=config.display.cs,
            dc=config.display.dc,
            backlight_pin=config.display.backlight_pin,
            rotation=config.display.rotation,
            spi_speed_hz=config.display.spi_speed_hz,
            offset_left=config.display.offset_left,
            offset_top=config.display.offset_top,
            invert=config.display.invert,
        )
        encoder = RGBEncoder(bus=config.encoder.i2c_bus, address=config.encoder.address)
    except ImportError as exc:
        raise SystemExit(
            "Hardware libraries are not installed. On the Pi run the installer, "
            "or start with --simulate. Missing import: "
            + exc.__class__.__name__
            + f" ({exc})"
        ) from exc
    return sensor, display, encoder
