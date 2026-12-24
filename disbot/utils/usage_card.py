"""Illustrated usage card. The view supplies anonymous, already formatted readings."""

from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
from typing import Any

from utils.card_render import RGB, CardCanvas, get_theme, mix, new_canvas

MINT = (96, 223, 189)
PURPLE = (170, 139, 255)
BLUE = (117, 189, 255)
GOLD = (255, 203, 100)
RED = (255, 129, 137)
MUTED = (183, 185, 209)
WHITE = (250, 250, 255)
_TRACK = (59, 61, 85)
_WIDTH, _HEIGHT = 916, 546
_SCALE = 2


@dataclass(frozen=True)
class Reading:
    label: str
    value: str
    color: RGB
    fraction: float = 0


@dataclass(frozen=True)
class Dial:
    value: str
    caption: str
    title: str
    legend: tuple[Reading, ...]


@dataclass(frozen=True)
class Trend:
    points: tuple[int | None, ...]
    start: str
    end: str
    color: RGB


@dataclass(frozen=True)
class Section:
    title: str
    rows: tuple[Reading, ...] = ()
    hint: str = ""
    trend: Trend | None = None
    empty: str = ""


@dataclass(frozen=True)
class Card:
    title: str
    subtitle: str
    dial: Dial
    top: Section
    bottom: Section
    note: str


def _px(*coords: float) -> tuple[int, ...]:
    return tuple(round(z * _SCALE) for z in coords)


@lru_cache(maxsize=1)
def _backdrop() -> Any:
    """Cache only the static artwork. No report or member data is cached."""
    from PIL import Image, ImageDraw, ImageFilter

    img = Image.new("RGB", (_WIDTH * _SCALE, _HEIGHT * _SCALE))
    draw = ImageDraw.Draw(img)
    for y in range(img.height):
        draw.line(
            (0, y, img.width, y), fill=mix((36, 34, 57), (21, 22, 37), y / img.height)
        )
    for x, y, radius, color in (
        (178, 157, 174, "#6352ab"),
        (855, 506, 160, "#3d3273"),
        (0, 480, 100, "#253d54"),
    ):
        mask = Image.new("L", img.size)
        ImageDraw.Draw(mask).ellipse(
            _px(x - radius, y - radius, x + radius, y + radius), fill=160
        )
        img.paste(
            color,
            (0, 0, *img.size),
            mask.filter(ImageFilter.GaussianBlur(_SCALE * radius * 0.6)),
        )
    draw.rounded_rectangle(
        _px(350, 18, 897, 528),
        radius=24 * _SCALE,
        fill="#151622",
        outline="#3f3c59",
        width=2,
    )
    draw.ellipse(_px(41, 29, 311, 299), fill="#171727")
    draw.ellipse(_px(47, 35, 305, 293), fill=_TRACK)
    draw.ellipse(_px(64, 52, 288, 276), fill="#1d1d32")
    draw.ellipse(_px(73, 61, 279, 267), outline="#383851", width=_SCALE)
    for x, y, size, tint in (
        (40, 58, 9, GOLD),
        (303, 45, 5, MINT),
        (310, 278, 9, PURPLE),
        (34, 264, 6, BLUE),
        (24, 246, 3, GOLD),
        (319, 69, 3, PURPLE),
        (283, 23, 3, WHITE),
        (847, 57, 12, PURPLE),
        (862, 42, 4, BLUE),
        (106, 122, 6, GOLD),
        (244, 103, 5, BLUE),
    ):
        draw.polygon(
            [
                _px(x + dx * size, y + dy * size)
                for dx, dy in (
                    (0, -1),
                    (0.25, -0.24),
                    (0.78, 0),
                    (0.25, 0.23),
                    (0, 1),
                    (-0.24, 0.23),
                    (-0.78, 0),
                    (-0.24, -0.24),
                )
            ],
            fill=tint,
        )

    # SuperBot's face lives inside the ring, independent of the graph values.
    def box(x: float, y: float, w: int, h: int, r: int, fill: str) -> None:
        draw.rounded_rectangle(_px(x, y, x + w, y + h), radius=_SCALE * r, fill=fill)

    box(174, 79, 5, 16, 2, "#b9a2ff")
    draw.ellipse(_px(169, 71, 183, 85), fill=PURPLE)
    draw.ellipse(_px(172, 74, 176, 78), fill=WHITE)
    for side in (-1, 1):
        box(167 + 54 * side, 119, 18, 32, 8, "#7660cb")
        box(172 + 57 * side, 123, 8, 21, 4, "#bfabff")
    box(122, 95, 108, 76, 27, "#7262be")
    box(122, 93, 108, 73, 27, "#d8d1ff")
    box(127, 94, 98, 65, 23, "#f9f8ff")
    box(130, 103, 92, 55, 18, "#393453")
    box(131, 106, 90, 52, 17, "#1b1930")
    for offset in (-21, 21):
        box(171 + offset, 118, 10, 19, 5, "#79f5e0")
        box(173 + offset, 119, 6, 6, 3, "#ccfffd")
        box(171 + offset * 1.35, 139, 10, 4, 2, "#f3a5bd")
    draw.arc(_px(167, 124, 185, 142), 16, 164, fill="#85ebde", width=3 * _SCALE)
    for y in (133, 321):
        draw.line(_px(378, y, 870, y), fill="#323346", width=_SCALE)
    return img


def _text(
    c: CardCanvas,
    x: int,
    y: int,
    value: str,
    width: int,
    size: int = 22,
    color: RGB = WHITE,
    *,
    bold: bool = True,
    anchor: str = "lm",
) -> None:
    c.text(
        (x * _SCALE, y * _SCALE),
        value,
        size=size * _SCALE,
        bold=bold,
        color=color,
        max_width=width * _SCALE,
        anchor=anchor,
    )


def _dial(c: CardCanvas, dial: Dial) -> None:
    parts = [row for row in dial.legend if row.fraction > 0]
    gap = 1.6 if len(parts) > 1 else 0
    start = -90.0
    for part in parts:
        end = start + part.fraction * (360 - gap * len(parts))
        c.draw.arc(
            _px(47, 35, 305, 293), start, end, fill=part.color, width=17 * _SCALE
        )
        start = end + gap
    _text(c, 176, 202, dial.value, 184, 39 if len(dial.value) <= 5 else 28, anchor="mm")
    _text(c, 176, 239, dial.caption, 144, 20, MUTED, bold=False, anchor="mm")
    _text(c, 176, 334, dial.title, 329, 26 if len(dial.title) < 20 else 22, anchor="mm")
    for i, row in enumerate(dial.legend):
        y = 389 + i * 46
        c.draw.ellipse(_px(40, y - 6, 54, y + 8), fill=row.color)
        _text(c, 66, y, row.label, 157, 22, bold=False)
        _text(
            c,
            312,
            y,
            row.value,
            88,
            23 if len(row.value) < 7 else 17,
            row.color,
            anchor="rm",
        )


def _plot(c: CardCanvas, t: Trend, y: int) -> None:
    """Draw only observed intervals. No interpolation across missing samples."""
    maximum = max((v for v in t.points if v is not None), default=0)
    left, right = 432, 860
    for level in (0, 1):
        c.draw.line(
            _px(left, y + level * 74, right, y + level * 74), fill=_TRACK, width=_SCALE
        )
        if not level and not maximum:
            continue
        _text(
            c,
            left - 9,
            y + level * 74,
            "0" if level else f"{maximum:,}",
            50,
            16,
            MUTED,
            bold=False,
            anchor="rm",
        )
    last = None
    for index, value in enumerate(t.points):
        if value is None:
            last = None
            continue
        x = left + (right - left) * (
            index / (len(t.points) - 1) if len(t.points) > 1 else 0.5
        )
        height = y + 74 - value / max(maximum, 1) * 74
        if last is not None:
            c.draw.line(_px(*last, x, height), fill=t.color, width=3 * _SCALE)
        radius = 4 if len(t.points) < 32 or last is None else 2
        c.draw.ellipse(
            _px(x - radius, height - radius, x + radius, height + radius), fill=t.color
        )
        last = (x, height)
    if len(t.points) == 1:
        _text(
            c,
            (left + right) // 2,
            y + 97,
            t.start,
            420,
            17,
            MUTED,
            bold=False,
            anchor="mm",
        )
    else:
        _text(c, left, y + 97, t.start, 201, 17, MUTED, bold=False)
        _text(c, right, y + 97, t.end, 201, 17, MUTED, bold=False, anchor="rm")


def _section(c: CardCanvas, s: Section, *, top: bool) -> None:
    # A plot needs an extra line for the time axis below its baseline.
    y = 167 if top else (345 if s.trend else 357)
    _text(c, 378, y, s.title, 315 if s.hint else 490, 25)
    _text(c, 870, y, s.hint, 170, 19, MUTED, bold=False, anchor="rm")
    if s.trend:
        _plot(c, s.trend, y + 31)
    elif not s.rows:
        _text(c, 378, y + 55, s.empty, 490, 20, MUTED, bold=False)
    for i, row in enumerate(s.rows):
        mid = y + (44 + i * 40 if top else 37 + i * 32)
        _text(c, 378, mid, row.label, 214, 21)
        end = 793 if len(row.value) <= 4 else 754
        c.progress_bar(
            (600 * _SCALE, (mid - 8) * _SCALE, end * _SCALE, (mid + 9) * _SCALE),
            row.fraction,
            track=_TRACK,
            fill=row.color,
            radius=min(
                8 * _SCALE, int(max(0, row.fraction) * (end - 600) * _SCALE / 2)
            ),
        )
        _text(
            c,
            870,
            mid,
            row.value,
            865 - end,
            21 if len(row.value) <= 7 else 17,
            anchor="rm",
        )


def render_usage(card: Card) -> bytes | None:
    canvas = new_canvas(_WIDTH * _SCALE, _HEIGHT * _SCALE, get_theme("midnight"))
    if canvas is None:
        return None
    canvas.paste(_backdrop(), (0, 0), None)
    _dial(canvas, card.dial)
    _text(canvas, 378, 62, card.title, 443, 37 if len(card.title) < 20 else 30)
    _text(canvas, 378, 105, card.subtitle, 493, 20, MUTED, bold=False)
    _section(canvas, card.top, top=True)
    _section(canvas, card.bottom, top=False)
    footer_y = 503 if card.bottom.trend else 490
    _text(
        canvas, 378, footer_y, card.note, 493, 21 if len(card.note) <= 36 else 18, GOLD
    )
    return canvas.to_png()
