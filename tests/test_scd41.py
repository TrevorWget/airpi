import pytest

from airpi.hardware.base import Calibration, CalibrationError, SensorError
from airpi.hardware.scd41 import (
    CMD_FRC,
    CMD_PERSIST,
    CMD_SET_ALTITUDE,
    CMD_SET_ASC,
    CMD_SET_PRESSURE,
    CMD_SET_TEMP_OFFSET,
    CMD_START,
    CMD_STOP,
    SCD41,
    crc8,
    decode_humidity,
    decode_temperature,
    temperature_offset_word,
)


class FakeI2C:
    def __init__(self):
        self.writes: list[tuple[int, bytes]] = []
        self.reads: list[bytes] = []

    def write(self, address: int, data: bytes) -> None:
        self.writes.append((address, bytes(data)))

    def read(self, address: int, length: int) -> bytes:
        data = self.reads.pop(0)
        assert len(data) == length
        return data


def word(value: int) -> bytes:
    raw = int(value).to_bytes(2, "big")
    return raw + bytes([crc8(raw)])


def commands(bus: FakeI2C) -> list[int]:
    return [int.from_bytes(payload[:2], "big") for _addr, payload in bus.writes]


def test_crc_known_vector_and_offset_word():
    assert crc8(b"\xbe\xef") == 0x92
    assert temperature_offset_word(0) == 0
    assert temperature_offset_word(1) == round(65536 / 175)


def test_start_sends_stop_then_volatile_settings_without_persisting():
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None, monotonic=lambda: 0, now=lambda: 0)
    sensor.start(Calibration(offset_c=3.5, altitude_m=120, pressure_hpa=0, asc_enabled=False))
    order = commands(bus)
    assert order[0] == CMD_STOP
    assert CMD_SET_TEMP_OFFSET in order
    assert CMD_SET_ASC in order
    assert CMD_SET_ALTITUDE in order
    assert order[-1] == CMD_START
    assert CMD_PERSIST not in order
    offset = next(payload for _addr, payload in bus.writes if payload[:2] == CMD_SET_TEMP_OFFSET.to_bytes(2, "big"))
    assert offset[2:5] == word(temperature_offset_word(3.5))


def test_pressure_overrides_altitude_and_is_sent_after_start():
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None, monotonic=lambda: 0, now=lambda: 50)
    sensor.start(Calibration(0, 120, 1013, False))
    order = commands(bus)
    assert CMD_SET_ALTITUDE not in order
    assert order[-1] == CMD_SET_PRESSURE
    assert CMD_START in order


def test_read_decodes_a_ready_sample():
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None, monotonic=lambda: 0, now=lambda: 80)
    sensor._running = True
    temp_raw = int(round((25 + 45) * 65535 / 175))
    hum_raw = int(round(0.5 * 65535))
    bus.reads.append(word(0x0001))
    bus.reads.append(word(842) + word(temp_raw) + word(hum_raw))
    reading = sensor.read()
    assert reading is not None
    assert reading.co2_ppm == 842
    assert reading.temp_c == pytest.approx(decode_temperature(temp_raw))
    assert reading.temp_c == pytest.approx(25, abs=0.02)
    assert reading.humidity_pct == pytest.approx(decode_humidity(hum_raw))
    assert reading.humidity_pct == pytest.approx(50, abs=0.02)


def test_crc_mismatch_raises():
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None)
    sensor._running = True
    bus.reads.append(b"\x00\x01\x00")
    with pytest.raises(SensorError, match="CRC"):
        sensor.read()


def test_forced_recalibration_waits_three_minutes_then_persists():
    clock = {"now": 0.0}
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None, monotonic=lambda: clock["now"], now=lambda: 0)
    sensor._running = True
    sensor._started = 0.0
    clock["now"] = 10
    with pytest.raises(CalibrationError, match="3 minutes"):
        sensor.forced_recalibrate(420)
    clock["now"] = 200
    bus.reads.append(word(0x8000 + 7))
    correction = sensor.forced_recalibrate(420)
    assert correction == 7
    order = commands(bus)
    assert CMD_FRC in order
    assert order[-2:] == [CMD_PERSIST, CMD_START] or CMD_PERSIST in order and order[-1] == CMD_START


def test_data_not_ready_returns_none():
    bus = FakeI2C()
    sensor = SCD41(bus, sleep=lambda _seconds: None)
    sensor._running = True
    bus.reads.append(word(0))
    assert sensor.read() is None
