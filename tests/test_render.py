import warnings

from PIL import Image

from airpi.bands import BAND_RGB, GOOD, POOR
from airpi.render.samples import sample_models, write_samples
from airpi.render.screens import outside, overlapping, render


def _pixels(image: Image.Image) -> list[tuple[int, int, int]]:
    with warnings.catch_warnings():
        warnings.simplefilter("ignore", DeprecationWarning)
        return list(image.getdata())


def _near(image: Image.Image, color: tuple[int, int, int], tolerance: int = 36) -> int:
    count = 0
    for pixel in _pixels(image):
        if all(abs(int(pixel[channel]) - color[channel]) <= tolerance for channel in range(3)):
            count += 1
    return count


def test_every_sample_screen_is_240_and_does_not_overlap(tmp_path):
    paths = write_samples(tmp_path)
    assert len(paths) == len(sample_models())
    for name, model in sample_models():
        image, regions = render(model)
        assert image.size == (240, 240)
        assert image.mode == "RGB"
        assert outside(regions) == [], name
        assert overlapping(regions) == [], name
        saved = Image.open(tmp_path / f"{name}.png")
        assert saved.size == (240, 240)


def test_band_colour_is_visible_on_the_hero():
    frames = dict(sample_models())
    good, _ = render(frames["live-good"])
    poor, _ = render(frames["live-poor"])
    assert _near(good, BAND_RGB[GOOD]) > _near(poor, BAND_RGB[GOOD])
    assert _near(poor, BAND_RGB[POOR]) > _near(good, BAND_RGB[POOR])
    assert _pixels(good) != _pixels(poor)
