"""Draw the four families of 240×240 screens.

Every major block is recorded as a region. Tests check those regions stay
inside the panel and do not overlap. Text that sits inside a card is not its
own region.
"""

from __future__ import annotations

from PIL import Image, ImageDraw

from airpi.bands import BAND_RGB, GOOD, MODERATE, UNKNOWN
from airpi.nav import SCREEN_TITLES, Screen
from airpi.render.model import FrameModel, SeriesPoint
from airpi.render.theme import BG, CARD, DIM, LINE, MUTED, TEXT, font, mix
from airpi.units import format_temperature

WIDTH = 240
HEIGHT = 240


class Canvas:
    def __init__(self) -> None:
        self.image = Image.new("RGB", (WIDTH, HEIGHT), BG)
        self.draw = ImageDraw.Draw(self.image)
        self.regions: list[tuple[str, tuple[int, int, int, int]]] = []

    def region(self, name: str, box: tuple[float, float, float, float]) -> None:
        x0, y0, x1, y1 = box
        self.regions.append((name, (int(round(x0)), int(round(y0)), int(round(x1)), int(round(y1)))))

    def text(self, xy, text: str, face, fill, anchor: str = "lt") -> tuple[int, int, int, int]:
        bbox = self.draw.textbbox(xy, text, font=face, anchor=anchor)
        self.draw.text(xy, text, font=face, fill=fill, anchor=anchor)
        return tuple(int(round(v)) for v in bbox)  # type: ignore[return-value]

    def rounded(
        self,
        box: tuple[float, float, float, float],
        radius: int,
        fill,
        outline=None,
    ) -> None:
        x0, y0, x1, y1 = box
        limit = min((x1 - x0) / 2, (y1 - y0) / 2)
        self.draw.rounded_rectangle(
            [x0, y0, x1, y1],
            radius=min(radius, limit),
            fill=fill,
            outline=outline,
            width=1,
        )

    def track_text(self, name: str, xy, text: str, face, fill, anchor: str = "lt") -> None:
        bbox = self.text(xy, text, face, fill, anchor)
        self.region(name, bbox)


def render(model: FrameModel) -> tuple[Image.Image, list[tuple[str, tuple[int, int, int, int]]]]:
    canvas = Canvas()
    accent = _accent(model)
    _chrome(canvas, model, accent)
    if model.screen is Screen.LIVE:
        _live(canvas, model, accent)
    elif model.screen in (Screen.TREND_1H, Screen.TREND_6H, Screen.TREND_24H):
        _trend(canvas, model, accent)
    elif model.screen is Screen.STATS:
        _stats(canvas, model)
    else:
        _info(canvas, model)
    return canvas.image, canvas.regions


def overlapping(regions: list[tuple[str, tuple[int, int, int, int]]]) -> list[tuple[str, str]]:
    hits: list[tuple[str, str]] = []
    for index, (left_name, left) in enumerate(regions):
        for right_name, right in regions[index + 1 :]:
            if left[0] < right[2] and right[0] < left[2] and left[1] < right[3] and right[1] < left[3]:
                hits.append((left_name, right_name))
    return hits


def outside(regions: list[tuple[str, tuple[int, int, int, int]]]) -> list[str]:
    names = []
    for name, (x0, y0, x1, y1) in regions:
        if x0 < 0 or y0 < 0 or x1 > WIDTH or y1 > HEIGHT or x1 <= x0 or y1 <= y0:
            names.append(name)
    return names


def _accent(model: FrameModel) -> tuple[int, int, int]:
    ppm = None if model.reading is None or model.warming else model.reading.co2_ppm
    return BAND_RGB[model.bands.classify(ppm)]


def _chrome(canvas: Canvas, model: FrameModel, accent: tuple[int, int, int]) -> None:
    canvas.draw.rectangle([0, 0, WIDTH, 6], fill=accent)
    canvas.region("bar", (0, 0, WIDTH, 6))
    title = SCREEN_TITLES[model.screen]
    canvas.track_text("title", (14, 16), title, font(14, True), TEXT, "lt")
    clock = model.now.strftime("%H:%M")
    canvas.track_text("clock", (226, 16), clock, font(14), MUTED, "rt")
    _dots(canvas, model.index, model.total, accent)


def _dots(canvas: Canvas, index: int, total: int, accent: tuple[int, int, int]) -> None:
    widths = [16 if slot == index else 6 for slot in range(total)]
    gap = 6
    total_w = sum(widths) + gap * (total - 1)
    x = (WIDTH - total_w) / 2
    y = 40
    canvas.region("dots", (x, y, x + total_w, y + 6))
    for slot, width in enumerate(widths):
        color = accent if slot == index else (52, 58, 70)
        canvas.rounded((x, y, x + width, y + 6), 3, color)
        x += width + gap


def _live(canvas: Canvas, model: FrameModel, accent: tuple[int, int, int]) -> None:
    if model.reading is None or model.warming:
        number = "—"
        unit_line = "warming up" if model.warming or model.reading is None else "ppm"
        pill = "WARMING UP"
        temp = "—"
        humidity = "—"
    else:
        number = str(model.reading.co2_ppm)
        unit_line = "ppm · stale" if model.stale else "ppm"
        pill = model.bands.label(model.reading.co2_ppm).upper()
        temp = format_temperature(model.reading.temp_c, model.unit)
        humidity = f"{model.reading.humidity_pct:.0f}%"

    face = _fit(canvas, number, 200, 62, bold=True)
    canvas.track_text("hero", (120, 96), number, face, accent, "mm")
    canvas.track_text("ppm", (120, 142), unit_line, font(15), MUTED, "mm")

    pill_face = font(13, True)
    text_w = canvas.draw.textlength(pill, font=pill_face)
    width = max(108, int(text_w) + 28)
    height = 28
    x0 = (WIDTH - width) // 2
    y0 = 158
    canvas.rounded((x0, y0, x0 + width, y0 + height), 14, mix(BG, accent, 0.20), outline=accent)
    canvas.region("pill", (x0, y0, x0 + width, y0 + height))
    canvas.text((120, y0 + height / 2), pill, pill_face, accent, "mm")

    _metric(canvas, (12, 196, 114, 230), "TEMP", temp, "temp")
    _metric(canvas, (126, 196, 228, 230), "HUMIDITY", humidity, "humidity")


def _metric(canvas: Canvas, box: tuple[int, int, int, int], label: str, value: str, name: str) -> None:
    canvas.rounded(box, 10, CARD)
    canvas.region(name, box)
    x0, y0, x1, _y1 = box
    center = (x0 + x1) / 2
    canvas.text((center, y0 + 7), label, font(11, True), MUTED, "mt")
    canvas.text((center, y0 + 20), value, font(16, True), TEXT, "mt")


def _trend(canvas: Canvas, model: FrameModel, accent: tuple[int, int, int]) -> None:
    plot = (12, 54, 228, 168)
    canvas.rounded(plot, 12, CARD)
    canvas.region("plot", plot)
    points = model.history
    if len(points) < 2:
        canvas.text((120, 112), "Collecting history", font(15), MUTED, "mm")
    else:
        _spark(canvas, points, plot, model)

    footer = (12, 178, 228, 230)
    canvas.region("trend_footer", footer)
    values = [point.co2 for point in points]
    if values:
        minimum = int(round(min(values)))
        maximum = int(round(max(values)))
        average = int(round(sum(values) / len(values)))
        current = int(round(values[-1]))
    else:
        minimum = maximum = average = current = None
    _trio(
        canvas,
        188,
        [("MIN", _ppm(minimum)), ("AVG", _ppm(average)), ("MAX", _ppm(maximum))],
    )
    now_face = font(20, True)
    now_text = "—" if current is None else str(current)
    canvas.text((18, 214), now_text, now_face, accent, "lt")
    canvas.text((228, 218), model.bands.label(current), font(13, True), accent, "rt")


def _spark(canvas: Canvas, points: tuple[SeriesPoint, ...], plot: tuple[int, int, int, int], model: FrameModel) -> None:
    x0, y0, x1, y1 = plot
    left, right = x0 + 36, x1 - 10
    top, bottom = y0 + 12, y1 - 12
    values = [point.co2 for point in points]
    low = min(values)
    high = max(values)
    pad = max(30.0, (high - low) * 0.12)
    low -= pad
    high += pad
    if high <= low:
        high = low + 1

    def x_at(index: int) -> float:
        if len(values) == 1:
            return (left + right) / 2
        return left + (right - left) * index / (len(values) - 1)

    def y_at(value: float) -> float:
        return bottom - (value - low) / (high - low) * (bottom - top)

    for fraction in (0.0, 0.5, 1.0):
        y = top + (bottom - top) * (1 - fraction)
        _dashed(canvas, left, right, y, LINE, 3, 4)
    for limit, key in ((model.bands.good_below_ppm, GOOD), (model.bands.moderate_below_ppm, MODERATE)):
        if low <= limit <= high:
            _dashed(canvas, left, right, y_at(limit), mix(BAND_RGB[key], LINE, 0.35), 5, 4)

    label_face = font(11)
    for value in (high, (high + low) / 2, low):
        canvas.text((x0 + 8, y_at(value)), str(int(round(value))), label_face, DIM, "lm")

    coords = [(x_at(index), y_at(value)) for index, value in enumerate(values)]
    for index in range(1, len(coords)):
        color = BAND_RGB[model.bands.classify(values[index])]
        canvas.draw.line([coords[index - 1], coords[index]], fill=color, width=2)
    end_x, end_y = coords[-1]
    canvas.draw.ellipse([end_x - 3, end_y - 3, end_x + 3, end_y + 3], fill=BAND_RGB[model.bands.classify(values[-1])])


def _stats(canvas: Canvas, model: FrameModel) -> None:
    boxes = (
        (12, 54, 228, 110),
        (12, 118, 228, 174),
        (12, 182, 228, 230),
    )
    lines = list(model.stats)
    while len(lines) < 3:
        from airpi.render.model import StatLine

        lines.append(StatLine("—", "—", "—", "—", "—"))
    accents = (BAND_RGB[MODERATE], (251, 146, 60), (96, 165, 250))
    for box, line, accent in zip(boxes, lines, accents, strict=True):
        _stat_card(canvas, box, line, accent)


def _stat_card(canvas: Canvas, box: tuple[int, int, int, int], line, accent: tuple[int, int, int]) -> None:
    canvas.rounded(box, 12, CARD)
    canvas.region(f"stat_{line.label}", box)
    x0, y0, x1, y1 = box
    canvas.text((x0 + 12, y0 + 10), line.label, font(12, True), accent, "lt")
    canvas.text((x1 - 12, y0 + 8), line.current, font(18, True), TEXT, "rt")
    _summary_line(
        canvas,
        x0 + 12,
        x1 - 12,
        y1 - 14,
        [("MIN", line.minimum), ("AVG", line.average), ("MAX", line.maximum)],
    )


def _info(canvas: Canvas, model: FrameModel) -> None:
    for index, line in enumerate(model.info):
        y0 = 54 + index * 30
        box = (12, y0, 228, y0 + 28)
        canvas.region(f"info_{line.label}", box)
        if index:
            canvas.draw.line([(24, y0), (216, y0)], fill=LINE)
        cy = y0 + 14
        canvas.text((22, cy), line.label, font(12, True), MUTED, "lm")
        value_face = font(13)
        value = _ellipsize(canvas, line.value, value_face, 140)
        fill = (251, 191, 36) if line.accent else TEXT
        canvas.text((218, cy), value, value_face, fill, "rm")


def _trio(canvas: Canvas, y: float, items: list[tuple[str, str]]) -> None:
    _summary_line(canvas, 16, 224, y, items)


def _summary_line(canvas: Canvas, x0: float, x1: float, y: float, items: list[tuple[str, str]]) -> None:
    """One measured line, so min/avg/max cannot run into each other."""
    summary = "   ".join(f"{label} {value}" for label, value in items)
    limit = x1 - x0
    size = 12
    face = font(size)
    while size > 9 and canvas.draw.textlength(summary, font=face) > limit:
        size -= 1
        face = font(size)
    canvas.text(((x0 + x1) / 2, y), summary, face, MUTED, "mm")


def _dashed(canvas: Canvas, x0: float, x1: float, y: float, color, dash: int = 4, gap: int = 3) -> None:
    x = x0
    while x < x1:
        canvas.draw.line([(x, y), (min(x + dash, x1), y)], fill=color)
        x += dash + gap


def _fit(canvas: Canvas, text: str, max_width: int, start: int, bold: bool) -> object:
    size = start
    while size > 28:
        face = font(size, bold)
        if canvas.draw.textlength(text, font=face) <= max_width:
            return face
        size -= 2
    return font(28, bold)


def _ellipsize(canvas: Canvas, text: str, face, max_width: int) -> str:
    if canvas.draw.textlength(text, font=face) <= max_width:
        return text
    ellipsis = "…"
    trimmed = text
    while trimmed and canvas.draw.textlength(trimmed + ellipsis, font=face) > max_width:
        trimmed = trimmed[:-1]
    return (trimmed + ellipsis) if trimmed else ellipsis


def _ppm(value: int | None) -> str:
    if value is None:
        return "—"
    return str(value)
