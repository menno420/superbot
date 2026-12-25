"""The pictures with a scene behind them: ranking, quiz banner, quiz result.

Pure drawing: names, numbers and avatar bytes come in, a JPEG goes out, or
``None`` without Pillow. Who may be shown is decided by the caller.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from utils.card_render import RGB, CardCanvas, image_safe, initials
from utils.scenes import Scene, open_canvas, shade

WIDTH = 760
BANNER_HEIGHT = 190
_MEDALS: tuple[RGB, RGB, RGB] = ((245, 190, 60), (200, 206, 216), (208, 136, 84))
_RIGHT: RGB = (86, 204, 120)
_WRONG: RGB = (226, 84, 84)
_TODO: RGB = (92, 97, 116)
_NOW: RGB = (255, 255, 255)  # not the accent: that can look like "right"
_ROW = 72
_PODIUM_FLOOR = 318
# (middle, height of the block, size of the avatar) for places 1, 2 and 3
_BLOCKS = ((380, 142, 40), (170, 122, 36), (590, 104, 36))


@dataclass(frozen=True)
class PictureRow:
    """One member on a ranking."""

    place: int
    name: str
    value: str
    avatar: bytes | None = None
    own: bool = False  # the member who opened it
    level: int | None = None  # in this server, when it may be shown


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


def _that_fits(
    canvas: CardCanvas,
    text: str,
    room: int,
    sizes: Sequence[int],
) -> int:
    """The largest of ``sizes`` at which a name or score is not cut off."""
    for size in sizes:
        if canvas.draw.textlength(text, canvas.font(size, bold=True)) <= room:
            return size
    return sizes[-1]


def _small_card(
    canvas: CardCanvas,
    box: tuple[int, int, int, int],
    row: PictureRow,
) -> None:
    """The member card made small: place, picture, name, level and the score."""
    theme = canvas.theme
    shade(canvas, box, strength=0.8, radius=14)
    if row.own:
        canvas.draw.rounded_rectangle(box, 14, outline=theme.accent, width=3)
    left, right = box[0], box[2]
    middle = (box[1] + box[3]) // 2
    canvas.text(
        (left + 18, middle),
        f"{row.place:,}",
        size=26,
        bold=True,
        anchor="lm",
        color=theme.subtle,
        max_width=62,
    )
    _disc(canvas, (left + 104, middle), 21, row.name, row.avatar, theme.accent)
    levelled = row.level is not None
    room = 170 if levelled else 195
    name_room = 235 if levelled else 330
    canvas.text(
        (left + 142, middle),
        row.name,
        size=_that_fits(canvas, row.name, name_room, (26, 23, 20)),
        bold=row.own,
        anchor="lm",
        max_width=name_room,
    )
    if levelled:
        canvas.text(
            (left + 392, middle),
            f"Level {row.level:,}",
            size=22,
            anchor="lm",
            color=theme.subtle,
            max_width=110,
        )
    canvas.text(
        (right - 20, middle),
        row.value,
        size=_that_fits(canvas, row.value, room, (24, 21, 18, 16)),
        bold=True,
        anchor="rm",
        max_width=room,
    )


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
            (x, top + 28),
            row.name,
            size=_that_fits(canvas, row.name, 184, (24, 21, 18)),
            bold=True,
            anchor="mm",
            max_width=184,
            color=theme.accent if row.own else theme.text,
        )
        canvas.text(
            (x, top + 57),
            row.value,
            size=_that_fits(canvas, row.value, 184, (22, 20, 18, 16, 14)),
            anchor="mm",
            max_width=184,
            color=color,
        )
        if row.level is not None:
            canvas.text(
                (x, top + 84),
                f"Level {row.level:,}",
                size=20,
                anchor="mm",
                color=theme.subtle,
            )
    for number, row in enumerate(others):
        top = _PODIUM_FLOOR + 14 + number * _ROW
        _small_card(canvas, (30, top, WIDTH - 30, top + _ROW - 10), row)
    return canvas.to_jpeg(quality=85)


def render_menu_banner(
    title: str,
    line: str,
    scene: str | Scene,
) -> bytes | None:
    """The picture above a menu: a name and one line under it."""
    canvas = open_canvas(scene, 860, 220)
    if canvas is None:
        return None
    name = image_safe(title).strip() or "Welcome"
    size = next(
        (
            size
            for size in (56, 48, 40)
            if canvas.draw.textlength(name, canvas.font(size, bold=True)) <= 700
        ),
        34,
    )
    wide = min(700, int(canvas.draw.textlength(name, canvas.font(size, bold=True))))
    under = int(canvas.draw.textlength(line, canvas.font(28)))
    half = min(400, max(wide, under) // 2 + 40)
    shade(canvas, (430 - half, 48, 430 + half, 172), strength=0.62, radius=24)
    canvas.text((430, 94), name, size=size, bold=True, anchor="mm", max_width=700)
    canvas.text(
        (430, 144),
        line,
        size=28,
        anchor="mm",
        color=canvas.theme.accent,
        max_width=720,
    )
    return canvas.to_jpeg(quality=88)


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
    "render_menu_banner",
    "render_ranking",
]
