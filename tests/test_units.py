import pytest

from airpi.units import c_to_f, f_to_c, format_temperature, temperature_in_unit


def test_celsius_to_fahrenheit():
    assert c_to_f(0) == 32
    assert c_to_f(100) == 212
    assert c_to_f(-40) == -40
    assert c_to_f(22) == pytest.approx(71.6)
    assert f_to_c(32) == 0
    assert f_to_c(212) == 100
    assert f_to_c(c_to_f(21.5)) == pytest.approx(21.5)


def test_format_temperature_follows_the_selected_unit():
    assert format_temperature(0, "F") == "32.0°F"
    assert format_temperature(0, "f", decimals=0) == "32°F"
    assert format_temperature(20, "C") == "20.0°C"
    assert format_temperature(20, "c") == "20.0°C"
    assert temperature_in_unit(0, "F") == 32
    assert temperature_in_unit(22, "C") == 22
    assert temperature_in_unit(22, "F") == pytest.approx(71.6)
