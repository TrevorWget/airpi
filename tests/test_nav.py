from airpi.bands import BAND_RGB, GOOD, MODERATE, POOR, Bands, led_rgb
from airpi.nav import SCREEN_ORDER, Screen, Navigator


def test_detents_wrap_both_ways():
    nav = Navigator()
    assert nav.screen is Screen.LIVE
    assert nav.apply_detents(1) is Screen.TREND_1H
    assert nav.apply_detents(-1) is Screen.LIVE
    assert nav.apply_detents(-1) is Screen.INFO
    assert nav.apply_detents(1) is Screen.LIVE
    assert nav.index == 0
    assert nav.count == len(SCREEN_ORDER)


def test_partial_counts_need_a_full_detent():
    nav = Navigator(counts_per_step=4)
    assert nav.apply_counts(3) is Screen.LIVE
    assert nav.apply_counts(1) is Screen.TREND_1H
    assert nav.apply_counts(9) is Screen.TREND_24H


def test_invert_reverses_direction():
    nav = Navigator(invert=True)
    assert nav.apply_detents(1) is Screen.INFO
    nav.configure(1, False)
    assert nav.apply_detents(1) is Screen.LIVE


def test_band_edges_match_the_desk_scale():
    bands = Bands()
    assert bands.classify(799) == GOOD
    assert bands.classify(800) == MODERATE
    assert bands.classify(1200) == MODERATE
    assert bands.classify(1201) == POOR
    assert bands.label(None) == "—"


def test_led_colour_follows_the_band_and_brightness():
    assert led_rgb(GOOD, 0) == (0, 0, 0)
    assert led_rgb(POOR, 1) == BAND_RGB[POOR]
    red, green, blue = led_rgb(MODERATE, 0.5)
    assert (red, green, blue) == tuple(round(channel * 0.5) for channel in BAND_RGB[MODERATE])
    assert led_rgb("missing", 1) == BAND_RGB["unknown"]
