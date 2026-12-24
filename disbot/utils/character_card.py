"""The character card: who you are on the left, what you are good at on the right.

Used by ``!character`` and ``!gear``. Text is large on purpose: on a phone the
picture is less than half as wide. A player's name is not painted (the font lacks
many scripts); the message around it says whose card it is.
"""

from __future__ import annotations

import io
from dataclasses import dataclass
from functools import lru_cache

from utils.character_render import (
    _BG,
    CharacterSpec,
    _open,
    build_character_spec,
    paint_doll,
)
from utils.characters import CHARACTERS, STATS

_W, _H = 860, 500
_DOLL_H = 470
_LEFT = 330  # where the panel begins
_WHITE = (255, 255, 255)
_GREY = (172, 176, 194)
_GOLD = (255, 214, 90)


@dataclass(frozen=True)
class StatRow:
    label: str
    level: int
    progress: float  # to the next level, 0 to 1
    color: tuple[int, int, int]


@dataclass(frozen=True)
class CardText:
    title: str
    subtitle: str
    stats: tuple[StatRow, ...]
    lines: tuple[str, ...] = ()
    alert: str = ""


@lru_cache(maxsize=64)
def render_card(spec: CharacterSpec, text: CardText) -> bytes | None:
    """The card as PNG, or ``None`` without Pillow: then the words must do."""
    try:
        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001 — any import failure → graceful no-op
        return None
    from utils.card_render import dejavu_fonts

    scene = _open(spec.scene_path)
    if scene is None:
        card = Image.new("RGBA", (_W, _H), spec.backdrop or _BG)
    else:
        size = (_W, scene.height * _W // scene.width)
        card = scene.resize(size, Image.Resampling.LANCZOS).crop(
            (0, size[1] - _H, _W, size[1]),
        )
    shade = Image.new("RGBA", card.size, (10, 10, 20, 70))
    draw = ImageDraw.Draw(shade)
    middle = _LEFT // 2 + 4
    draw.ellipse((middle - 80, 426, middle + 80, 450), fill=(0, 0, 0, 110))
    draw.rounded_rectangle((_LEFT, 18, _W - 18, _H - 18), 22, fill=(18, 19, 28, 222))
    card.alpha_composite(shade)
    doll = paint_doll(spec).resize(
        (_DOLL_H * spec.width // spec.height, _DOLL_H),
        Image.Resampling.LANCZOS,
    )
    placed = Image.new("RGBA", card.size, (0, 0, 0, 0))
    placed.paste(doll, (middle - doll.width // 2, 20))
    card.alpha_composite(placed)

    draw = ImageDraw.Draw(card)
    big, _ = dejavu_fonts(38, 20)
    bold, small = dejavu_fonts(24, 21)
    x, right = _LEFT + 24, _W - 42
    draw.text((x, 32), text.title, font=big, fill=_WHITE)
    draw.text((x, 80), text.subtitle, font=small, fill=_GREY)
    y = 120
    for row in text.stats:
        draw.text((x, y), row.label, font=bold, fill=_WHITE)
        start, end = x + 142, right - 58
        draw.rounded_rectangle((start, y + 7, end, y + 25), 9, fill=(56, 58, 76))
        filled = start + round((end - start) * max(0.0, min(1.0, row.progress)))
        if filled - start >= 18:
            draw.rounded_rectangle((start, y + 7, filled, y + 25), 9, fill=row.color)
        elif filled > start:
            draw.ellipse((start, y + 7, start + 18, y + 25), fill=row.color)
        draw.text((right, y), str(row.level), font=bold, fill=_WHITE, anchor="ra")
        y += 41
    y += 6
    for line in text.lines:
        draw.text((x, y), line, font=small, fill=_GREY)
        y += 29
    if text.alert:
        draw.text((x, y), text.alert, font=small, fill=_GOLD)
    buffer = io.BytesIO()
    card.convert("RGB").save(buffer, format="PNG")
    return buffer.getvalue()


@lru_cache(maxsize=1)
def render_lineup() -> bytes | None:
    """Everybody you can be, next to each other."""
    try:
        from PIL import Image, ImageDraw
    except Exception:  # noqa: BLE001 — any import failure → graceful no-op
        return None
    from utils.card_render import dejavu_fonts

    width, height = 200, 380
    page = Image.new("RGB", (width * len(CHARACTERS), height), (30, 31, 40))
    draw = ImageDraw.Draw(page)
    bold, small = dejavu_fonts(25, 18)
    for n, who in enumerate(CHARACTERS.values()):
        left, middle = n * width, n * width + width // 2
        draw.rounded_rectangle(
            (left + 6, 8, left + width - 6, height - 8),
            16,
            fill=(44, 46, 60),
            outline=who.color,
            width=3,
        )
        doll = paint_doll(build_character_spec({}, character=who.key))
        doll = doll.resize((188, 282), Image.Resampling.LANCZOS)
        page.paste(doll, (middle - 94, 18), doll)
        draw.text((middle, 314), who.label, font=bold, fill=_WHITE, anchor="mm")
        best = ", ".join(STATS[key].label for key in who.ahead) or "a bit of all"
        draw.text((middle, 344), best, font=small, fill=who.color, anchor="mm")
    buffer = io.BytesIO()
    page.save(buffer, format="PNG")
    return buffer.getvalue()


__all__ = ["CardText", "StatRow", "render_card", "render_lineup"]
