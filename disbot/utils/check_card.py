"""The server check as a card, in the style of the character and member card.

Pure drawing: finished rows in, a JPEG out, or ``None`` without Pillow. The same
numbers are always in the text beside it. A blocked part is hollow, so the card
also reads without colour.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from utils.card_render import RGB, CardCanvas
from utils.scenes import open_canvas, shade
from utils.ux_patterns.states import State

WIDTH = 860
_LEFT, _RIGHT = 56, WIDTH - 56
_TRACK: RGB = (70, 74, 92)
_INSIDE: RGB = (18, 20, 30)
_MOST_PLACES = 9
_HOLLOW = frozenset({State.BLOCKED, State.UNKNOWN, State.OFF})


@dataclass(frozen=True)
class Row:
    label: str
    value: str
    #: ``(how many, state)`` from left to right.
    parts: tuple[tuple[int, State], ...]


def _color(state: State) -> RGB:
    # A little lighter than in an embed: this sits on a dark panel.
    red, green, blue = state.color.to_rgb()
    return tuple(min(255, c + 30) for c in (red, green, blue))  # type: ignore[return-value]


def _piece(
    canvas: CardCanvas, box: tuple[int, int, int, int], state: State, radius: int
) -> None:
    color = _color(state)
    canvas.panel(
        box,
        radius=radius,
        fill=_INSIDE if state in _HOLLOW else color,
        outline=color,
        width=4,
    )


def _bar(canvas: CardCanvas, y: int, parts: Sequence[tuple[int, State]]) -> None:
    parts = [part for part in parts if part[0] > 0]
    total = sum(count for count, _ in parts)
    if not total:
        canvas.panel((_LEFT, y, _RIGHT, y + 26), radius=13, fill=_TRACK)
        return
    gap, smallest = 6, 26
    room = _RIGHT - _LEFT - gap * (len(parts) - 1)
    widths = [max(smallest, round(room * count / total)) for count, _ in parts]
    widths[widths.index(max(widths))] += room - sum(widths)
    x = _LEFT
    for width, (_, state) in zip(widths, parts, strict=True):
        _piece(canvas, (x, y, x + width, y + 26), state, 13)
        x += width + gap


def _legend(canvas: CardCanvas, y: int, states: Sequence[State]) -> None:
    x = _LEFT
    for state in states:
        _piece(canvas, (x, y - 12, x + 24, y + 12), state, 7)
        canvas.text((x + 36, y), state.word, size=28, anchor="lm")
        x += 72 + int(canvas.draw.textlength(state.word, font=canvas.font(28)))


def render_check_card(title: str, rows: Sequence[Row], scene: str) -> bytes | None:
    """A bar for each row, with its two numbers."""
    height = 196 + 92 * len(rows)
    canvas = open_canvas(scene, WIDTH, height)
    if canvas is None:
        return None
    shade(canvas, (24, 24, WIDTH - 24, height - 24), strength=0.78, radius=28)
    canvas.text(
        (_LEFT, 72), title, size=42, bold=True, anchor="lm", max_width=_RIGHT - _LEFT
    )
    for number, row in enumerate(rows):
        y = 132 + number * 92
        canvas.text((_LEFT, y), row.label, size=30, anchor="lm", max_width=520)
        canvas.text((_RIGHT, y), row.value, size=34, bold=True, anchor="rm")
        _bar(canvas, y + 26, row.parts)
    used = {state for row in rows for count, state in row.parts if count}
    _legend(canvas, height - 58, [state for state in State if state in used])
    return canvas.to_jpeg(quality=90)


def render_places_card(
    title: str, places: Sequence[tuple[str, int, int]], scene: str
) -> bytes | None:
    """``(name, works, blocked)`` per category, a block for each channel."""
    if len(places) > _MOST_PLACES:
        # Never drop a row in silence: the last one adds up the rest.
        rest = places[_MOST_PLACES - 1 :]
        more = (
            f"{len(rest)} more",
            sum(works for _, works, _ in rest),
            sum(blocked for _, _, blocked in rest),
        )
        places = [*places[: _MOST_PLACES - 1], more]
    height = 196 + 58 * len(places)
    canvas = open_canvas(scene, WIDTH, height)
    if canvas is None:
        return None
    shade(canvas, (24, 24, WIDTH - 24, height - 24), strength=0.78, radius=28)
    canvas.text(
        (_LEFT, 72), title, size=42, bold=True, anchor="lm", max_width=_RIGHT - _LEFT
    )
    start, end = 330, _RIGHT - 120
    most = max((works + blocked for _, works, blocked in places), default=1)
    step = min(52, (end - start) // max(most, 1))
    for number, (name, works, blocked) in enumerate(places):
        y = 142 + number * 58
        canvas.text((_LEFT, y), name, size=30, anchor="lm", max_width=start - 80)
        for block in range(works + blocked):
            x = start + block * step
            state = State.WORKING if block < works else State.BLOCKED
            wide = max(3, step - 7)
            _piece(canvas, (x, y - 15, x + wide, y + 15), state, min(8, wide // 2))
        canvas.text(
            (_RIGHT, y),
            f"{works} of {works + blocked}",
            size=30,
            bold=True,
            anchor="rm",
        )
    used = [State.WORKING] if any(works for _, works, _ in places) else []
    if any(blocked for _, _, blocked in places):
        used.append(State.BLOCKED)
    _legend(canvas, height - 58, used)
    return canvas.to_jpeg(quality=90)


__all__ = ["WIDTH", "Row", "render_check_card", "render_places_card"]
