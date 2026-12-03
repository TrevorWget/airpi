"""SCD41 driver over I2C.

Command codes and conversions follow the Sensirion SCD4x datasheet. The CRC
is the Sensirion CRC-8 (polynomial 0x31, init 0xFF). Settings that live in
volatile memory are applied on every start. ``persist`` is only used when the
user saves calibration or after a successful forced recalibration, because the
EEPROM is rated for a limited number of writes.

Forced recalibration has to run while periodic measurement has already been
going for at least three minutes in steady CO2. The command returns 0xFFFF
when it fails.
"""

from __future__ import annotations

import time
from typing import Callable, Protocol

from airpi.hardware.base import Calibration, CalibrationError, Reading, SensorError

# Periodic measurement is one sample every 5 seconds.
CMD_START = 0x21B1
CMD_READ = 0xEC05
CMD_STOP = 0x3F86
CMD_SET_TEMP_OFFSET = 0x241D
CMD_SET_ALTITUDE = 0x2427
CMD_SET_PRESSURE = 0xE000
CMD_SET_ASC = 0x2416
CMD_FRC = 0x362F
CMD_PERSIST = 0x3615
CMD_DATA_READY = 0xE4B8

FRC_MIN_RUNTIME_S = 180.0


class I2CBus(Protocol):
    def write(self, address: int, data: bytes) -> None: ...

    def read(self, address: int, length: int) -> bytes: ...


def crc8(data: bytes) -> int:
    """Sensirion CRC-8. The well-known check value is ``crc8(b"\\xbe\\xef") == 0x92``."""
    crc = 0xFF
    for byte in data:
        crc ^= byte
        for _ in range(8):
            if crc & 0x80:
                crc = ((crc << 1) ^ 0x31) & 0xFF
            else:
                crc = (crc << 1) & 0xFF
    return crc


def temperature_offset_word(offset_c: float) -> int:
    """Pack a Celsius offset the way the SCD41 expects it."""
    return int(round(float(offset_c) * 65536.0 / 175.0)) & 0xFFFF


def decode_temperature(raw: int) -> float:
    return -45.0 + (175.0 * raw) / 65535.0


def decode_humidity(raw: int) -> float:
    return (100.0 * raw) / 65535.0


class SCD41:
    def __init__(
        self,
        i2c: I2CBus,
        address: int = 0x62,
        *,
        sleep: Callable[[float], None] = time.sleep,
        monotonic: Callable[[], float] = time.monotonic,
        now: Callable[[], float] = time.time,
    ):
        self.i2c = i2c
        self.address = address
        self.label = "SCD41"
        self._sleep = sleep
        self._mono = monotonic
        self._now = now
        self._running = False
        self._started: float | None = None
        self._cal: Calibration | None = None
        self._failures = 0

    def start(self, calibration: Calibration) -> None:
        self._cal = calibration
        try:
            self._stop_periodic()
        except SensorError:
            self._running = False
        self._apply_volatile(calibration)
        self._write_cmd(CMD_START)
        self._running = True
        self._started = self._mono()
        self._failures = 0
        if calibration.pressure_hpa:
            self._set_pressure(calibration.pressure_hpa)

    def stop(self) -> None:
        try:
            self._stop_periodic()
        except SensorError:
            self._running = False

    def read(self) -> Reading | None:
        if not self._running:
            return None
        try:
            reading = self._read_once()
        except SensorError:
            self._failures += 1
            if self._failures >= 3 and self._cal is not None:
                self._failures = 0
                try:
                    self.start(self._cal)
                except SensorError:
                    pass
            raise
        self._failures = 0
        return reading

    def apply_calibration(self, calibration: Calibration, *, persist: bool) -> None:
        was_running = self._running
        self._stop_periodic()
        self._apply_volatile(calibration)
        if persist:
            self._write_cmd(CMD_PERSIST)
            self._sleep(0.8)
        self._cal = calibration
        if was_running:
            self._write_cmd(CMD_START)
            self._running = True
            self._started = self._mono()
            if calibration.pressure_hpa:
                self._set_pressure(calibration.pressure_hpa)

    def forced_recalibrate(self, target_ppm: int) -> int:
        if not self._running or self._started is None:
            raise CalibrationError("The sensor is not measuring yet.")
        elapsed = self._mono() - self._started
        if elapsed < FRC_MIN_RUNTIME_S:
            raise CalibrationError(
                "Leave the SCD41 measuring in steady CO₂ for at least 3 minutes before forced recalibration."
            )
        target = int(target_ppm)
        if not 400 <= target <= 2000:
            raise CalibrationError("Recalibration target must be between 400 and 2000 ppm.")
        self._write_cmd(CMD_FRC, target)
        self._sleep(0.4)
        word = self._read_words(1)[0]
        if word == 0xFFFF:
            raise CalibrationError("Forced recalibration failed. Keep the air steady and try again.")
        correction = int(word) - 0x8000
        # The correction is volatile until persist_settings, and that command
        # is rejected during periodic measurement.
        self._stop_periodic()
        self._write_cmd(CMD_PERSIST)
        self._sleep(0.8)
        self._write_cmd(CMD_START)
        self._running = True
        self._started = self._mono()
        if self._cal is not None and self._cal.pressure_hpa:
            self._set_pressure(self._cal.pressure_hpa)
        return correction

    def _read_once(self) -> Reading | None:
        self._write_cmd(CMD_DATA_READY)
        self._sleep(0.001)
        ready = self._read_words(1)[0]
        if (ready & 0x07FF) == 0:
            return None
        self._write_cmd(CMD_READ)
        self._sleep(0.001)
        co2, temp_raw, humidity_raw = self._read_words(3)
        if co2 <= 0:
            return None
        return Reading(
            timestamp=self._now(),
            co2_ppm=int(co2),
            temp_c=decode_temperature(temp_raw),
            humidity_pct=decode_humidity(humidity_raw),
        )

    def _apply_volatile(self, calibration: Calibration) -> None:
        self._write_cmd(CMD_SET_TEMP_OFFSET, temperature_offset_word(calibration.offset_c))
        self._write_cmd(CMD_SET_ASC, 1 if calibration.asc_enabled else 0)
        if not calibration.pressure_hpa:
            altitude = max(0, int(calibration.altitude_m))
            self._write_cmd(CMD_SET_ALTITUDE, altitude & 0xFFFF)

    def _set_pressure(self, pressure_hpa: int) -> None:
        self._write_cmd(CMD_SET_PRESSURE, int(pressure_hpa) & 0xFFFF)

    def _stop_periodic(self) -> None:
        self._write_cmd(CMD_STOP)
        self._sleep(0.5)
        self._running = False

    def _write_cmd(self, command: int, argument: int | None = None) -> None:
        payload = bytearray(int(command).to_bytes(2, "big"))
        if argument is not None:
            word = int(argument).to_bytes(2, "big")
            payload += word
            payload.append(crc8(word))
        try:
            self.i2c.write(self.address, bytes(payload))
        except OSError as exc:
            raise SensorError(f"SCD41 write failed: {exc}") from exc

    def _read_words(self, count: int) -> list[int]:
        try:
            raw = self.i2c.read(self.address, count * 3)
        except OSError as exc:
            raise SensorError(f"SCD41 read failed: {exc}") from exc
        if len(raw) != count * 3:
            raise SensorError("Short read from SCD41")
        words: list[int] = []
        for index in range(count):
            chunk = raw[index * 3 : index * 3 + 2]
            if crc8(chunk) != raw[index * 3 + 2]:
                raise SensorError("CRC mismatch from SCD41")
            words.append(int.from_bytes(chunk, "big"))
        return words


class Smbus2I2C:
    """smbus2 adapter. Imported only when the process is talking to real hardware."""

    def __init__(self, bus_id: int):
        from smbus2 import SMBus, i2c_msg

        self._bus = SMBus(bus_id)
        self._msg = i2c_msg

    def write(self, address: int, data: bytes) -> None:
        message = self._msg.write(address, list(data))
        self._bus.i2c_rdwr(message)

    def read(self, address: int, length: int) -> bytes:
        message = self._msg.read(address, length)
        self._bus.i2c_rdwr(message)
        return bytes(message)

    def close(self) -> None:
        self._bus.close()
