"""Default CO2 bands: under 800 green, 800–1200 yellow, above 1200 red."""

from airpi.bands import BAND_RGB, GOOD, MODERATE, POOR, UNKNOWN, Bands, led_rgb


def _colour(rgb: tuple[int, int, int]) -> str:
    red, green, blue = rgb
    if green > red and green > blue:
        return "green"
    if red > 200 and green > 150 and blue < 100:
        return "yellow"
    if red > green and red > blue:
        return "red"
    return "other"


def test_co2_bands_are_green_yellow_and_red():
    bands = Bands()
    samples = [
        (0, GOOD, "green"),
        (799, GOOD, "green"),
        (799.9, GOOD, "green"),
        (800, MODERATE, "yellow"),
        (1000, MODERATE, "yellow"),
        (1200, MODERATE, "yellow"),
        (1200.1, POOR, "red"),
        (2000, POOR, "red"),
    ]
    for ppm, band, colour in samples:
        assert bands.classify(ppm) == band
        assert _colour(led_rgb(band, 1)) == colour
        assert led_rgb(band, 1) == BAND_RGB[band]

    assert bands.classify(None) == UNKNOWN
    assert bands.label(650) == "Good"
    assert bands.label(900) == "Moderate"
    assert bands.label(1500) == "Poor"
