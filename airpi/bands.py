"""CO2 status bands.

Good is below ``good_below`` (default 800 ppm). Moderate runs from that
threshold through ``moderate_below`` (default 1200 ppm), inclusive. Anything
above that is Poor.
"""

from __future__ import annotations

from dataclasses import dataclass

GOOD = "good"
MODERATE = "moderate"
POOR = "poor"
UNKNOWN = "unknown"

LABELS = {
    GOOD: "Good",
    MODERATE: "Moderate",
    POOR: "Poor",
    UNKNOWN: "—",
}

# Full-brightness LED / UI colours. Night mode scales these.
BAND_RGB: dict[str, tuple[int, int, int]] = {
    GOOD: (52, 211, 153),
    MODERATE: (251, 191, 36),
    POOR: (248, 113, 113),
    UNKNOWN: (148, 156, 171),
}


@dataclass(frozen=True)
class Bands:
    good_below_ppm: int = 800
    moderate_below_ppm: int = 1200

    def classify(self, ppm: float | None) -> str:
        if ppm is None:
            return UNKNOWN
        if ppm < self.good_below_ppm:
            return GOOD
        if ppm <= self.moderate_below_ppm:
            return MODERATE
        return POOR

    def label(self, ppm: float | None) -> str:
        return LABELS[self.classify(ppm)]


def led_rgb(band: str, brightness: float) -> tuple[int, int, int]:
    """Scale a band colour by a 0–1 brightness. Zero is off."""
    red, green, blue = BAND_RGB.get(band, BAND_RGB[UNKNOWN])
    gain = max(0.0, min(1.0, float(brightness)))
    return (
        max(0, min(255, round(red * gain))),
        max(0, min(255, round(green * gain))),
        max(0, min(255, round(blue * gain))),
    )
