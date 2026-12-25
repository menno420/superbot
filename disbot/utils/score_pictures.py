"""The pictures with a scene behind them: ranking, quiz banner, quiz result.

Pure drawing: names, numbers and avatar bytes come in, a JPEG goes out, or
``None`` without Pillow. Who may be shown is decided by the caller.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from utils.card_render import RGB, CardCanvas, initials
from utils.scenes import Scene, open_canvas, shade

WIDTH = 760
BANNER_HEIGHT = 190
_MEDALS: tuple[RGB, RGB, RGB] = ((245, 190, 60), (200, 206, 216), (208, 136, 84))
_RIGHT: RGB = (86, 204, 120)
_WRONG: RGB = (226, 84, 84)
_TODO: RGB = (92, 97, 116)
_NOW: RGB = (255, 255, 255)  # not the accent: that can look like "right"
_ROW = 54
_PODIUM_FLOOR = 318
# (middle, height of the block, size of the avatar) for places 1, 2 and 3
_BLOCKS = ((380, 128, 40), (170, 92, 34), (590, 66, 34))


@dataclass(frozen=True)
class PictureRow:
    """One member on a ranking."""

    place: int
    name: str
    value: str
    avatar: bytes | None = None
    own: bool = False  # the member who opened it


def _disc(
    canvas: CardCanvas,
    middle: tuple[int, int],
    radius: int,
    name: str,
    avatar: bytes | None,
    ring: RGB,
) -> None:
    if avatar is None or not canvas.avatar_disc(middle, radius, avatar, ring=ring):
        canvas.initials_disc(middle, radius, initials(name), ring=ring)


def render_ranking(
    title: str,
    rows: Sequence[PictureRow],
    scene: str | Scene,
) -> bytes | None:
    """The first three on a podium, the others in a list below it."""
    if not rows:
        return None
    others = rows[3:]
    height = _PODIUM_FLOOR + 22 + _ROW * len(others)
    canvas = open_canvas(scene, WIDTH, height)
    if canvas is None:
        return None
    theme = canvas.theme
    shade(canvas, (0, 0, WIDTH, height), strength=0.3, radius=0)
    # A strip as wide as the title: white on a light picture cannot be read.
    half = min(350, int(canvas.draw.textlength(title, canvas.font(31, bold=True))) // 2)
    middle = WIDTH // 2
    shade(canvas, (middle - half - 24, 12, middle + half + 24, 64), strength=0.6)
    canvas.text((WIDTH // 2, 38), title, size=31, bold=True, anchor="mm", max_width=700)
    for row, (x, tall, radius) in zip(rows[:3], _BLOCKS, strict=False):
        top = _PODIUM_FLOOR - tall
        color = _MEDALS[min(row.place, 3) - 1]
        shade(canvas, (x - 98, top, x + 98, _PODIUM_FLOOR), strength=0.8, radius=10)
        canvas.draw.rectangle((x - 98, top, x + 98, top + 6), fill=color)
        _disc(canvas, (x, top - radius - 10), radius, row.name, row.avatar, color)
        canvas.text(
            (x, top + 26),
            row.name,
            size=20,
            bold=True,
            anchor="mm",
            max_width=184,
            color=theme.accent if row.own else theme.text,
        )
        canvas.text(
            (x, top + 50), row.value, size=18, anchor="mm", max_width=184, color=color
        )
    for number, row in enumerate(others):
        top = _PODIUM_FLOOR + 14 + number * _ROW
        box = (40, top, WIDTH - 40, top + _ROW - 8)
        shade(canvas, box, strength=0.8, radius=10)
        if row.own:
            canvas.draw.rounded_rectangle(box, 10, outline=theme.accent, width=3)
        middle = (box[1] + box[3]) // 2
        canvas.text(
            (62, middle),
            f"{row.place:,}",
            size=21,
            bold=True,
            anchor="lm",
            color=theme.subtle,
        )
        canvas.text((130, middle), row.name, size=21, anchor="lm", max_width=290)
        canvas.text(
            (WIDTH - 62, middle),
            row.value,
            size=20,
            bold=True,
            anchor="rm",
            max_width=265,
        )
    return canvas.to_jpeg(quality=85)


def _marks(
    canvas: CardCanvas,
    x: int,
    y: int,
    width: int,
    marks: Sequence[bool | None],
    total: int,
) -> None:
    """One small bar per question: right, wrong, now, or still to come."""
    step = width / total
    for number in range(total):
        color = _TODO
        if number < len(marks):
            mark = marks[number]
            color = _NOW if mark is None else _RIGHT if mark else _WRONG
        left = x + int(number * step)
        right = max(left + 4, x + int((number + 1) * step) - 7)
        canvas.draw.rounded_rectangle((left, y, right, y + 10), 5, fill=color)


def render_quiz_banner(
    topic: str,
    progress: str,
    score: str,
    scene: str | Scene,
    *,
    marks: Sequence[bool | None] = (),
    total: int = 0,
) -> bytes | None:
    """Above a question: the topic, how far the quiz is, and the score.

    ``total`` is 0 when nobody knows how many questions there will be; then
    there is no row of bars.
    """
    canvas = open_canvas(scene, WIDTH, BANNER_HEIGHT)
    if canvas is None:
        return None
    theme = canvas.theme
    shade(canvas, (22, 22, 456, 168))
    canvas.text((44, 34), topic, size=29, bold=True, max_width=390)
    canvas.text((44, 76), progress, size=20, color=theme.subtle, max_width=390)
    if total:
        _marks(canvas, 44, 109, 397, marks, total)
    canvas.text(
        (44, 129 if total else 112),
        score,
        size=20,
        bold=True,
        color=theme.accent,
        max_width=390,
    )
    return canvas.to_jpeg(quality=85)


def render_quiz_result(
    name: str,
    headline: str,
    details: str,
    scene: str | Scene,
    *,
    avatar: bytes | None = None,
    marks: Sequence[bool | None] = (),
    note: str = "",
) -> bytes | None:
    """The end of a quiz somebody played alone."""
    height = 270
    canvas = open_canvas(scene, WIDTH, height)
    if canvas is None:
        return None
    theme = canvas.theme
    shade(canvas, (22, 22, WIDTH - 22, height - 22))
    _disc(canvas, (112, 112), 52, name, avatar, theme.accent)
    canvas.text((192, 42), name, size=24, bold=True, max_width=510)
    canvas.text(
        (192, 74), headline, size=42, bold=True, color=theme.accent, max_width=510
    )
    canvas.text((192, 132), details, size=20, color=theme.subtle, max_width=510)
    if marks:
        _marks(canvas, 50, 192, 660, marks, len(marks))
    if note:
        canvas.text((50, 213), note, size=19, max_width=650)
    return canvas.to_jpeg(quality=85)


__all__ = [
    "PictureRow",
    "render_quiz_banner",
    "render_quiz_result",
    "render_ranking",
]
